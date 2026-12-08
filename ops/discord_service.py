"""Authorize Discord operations and approve one immutable recovery plan."""
import asyncio
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from ops.discord_analysis import analyze, restore_supported, validate
from ops.discord_reports import FAILURES, project
from ops.qa_fault import locked, marker_id, restore
from ops.notifier import fingerprint, recently_sent


@dataclass(frozen=True)
class Access:
    guild: int
    channel: int
    users: frozenset[int]

    def allows(self, guild, channel, user) -> bool:
        return guild == self.guild and channel == self.channel and user in self.users


@dataclass(frozen=True)
class Plan:
    id: str
    run_id: str
    requester: int
    kind: str
    action: str
    fault: str | None
    cause: str
    evidence: str
    report_fingerprint: str
    deadline: float


def report_hash(row: dict) -> str:
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


class Operations:
    def __init__(self, access, mcp, state: Path, *, recovery=False, demo_dir=None, analyzer=analyze):
        self.access, self.mcp, self.state = access, mcp, state
        self.recovery, self.demo_dir, self.analyzer = recovery, demo_dir, analyzer
        self.plans = {}
        self.analyses = {}
        self.analysis_lock = asyncio.Lock()
        self.recovery_lock = asyncio.Lock()
        self.audit_file = state / "recovery.jsonl"
        self.claimed = set()
        if self.audit_file.exists():
            self.claimed = {row["run_id"] for line in self.audit_file.read_text().splitlines()
                            if (row := json.loads(line))["event"] == "approved"}

    def authorize(self, actor):
        if not self.access.allows(*actor):
            raise PermissionError("이 서버·채널·사용자 조합에는 권한이 없습니다.")

    def audit(self, event: str, plan: Plan, **fields):
        with self.audit_file.open("a", encoding="utf-8") as log:
            log.write(json.dumps(dict(event=event, ts=time.time(), plan_id=plan.id, run_id=plan.run_id,
                                      requester=plan.requester, action=plan.action, **fields)) + "\n")
            log.flush()
            os.fsync(log.fileno())

    async def inspect(self, actor, run_id):
        self.authorize(actor)
        return project(await self.mcp.result(run_id))

    async def analyze_failure(self, actor, run_id):
        row = await self.inspect(actor, run_id)
        if row["status"] not in FAILURES:
            raise ValueError("종료한 실패 실행만 분석할 수 있습니다.")
        key = (actor[2], run_id)
        if self.analysis_lock.locked():
            raise ValueError("다른 분석이 진행 중입니다.")
        async with self.analysis_lock:
            output = validate(await self.analyzer(row), row)
            if len(self.analyses) >= 64:
                self.analyses.pop(next(iter(self.analyses)))
            self.analyses[key] = (output, row)
        return output, row

    async def plan(self, actor, run_id):
        self.authorize(actor)
        if not self.recovery:
            raise ValueError("원격 복구가 비활성화되어 있습니다.")
        previous = self.analyses.get((actor[2], run_id))
        if not previous:
            raise ValueError("먼저 해당 실패를 분석해 주세요.")
        output, row = previous
        current = await self.inspect(actor, run_id)
        if current != row or run_id in self.claimed:
            raise ValueError("실행 결과가 바뀌었거나 이미 복구를 승인했습니다.")
        action = validate(output, row)["recommended_action"]
        if action == "manual_review" or (action == "restore_qa_smoke_config" and self.demo_dir is None):
            raise ValueError("관리자의 로컬 확인이 필요한 장애입니다.")
        self.plans = {key: plan for key, plan in self.plans.items() if plan.deadline > time.monotonic()}
        if len(self.plans) >= 32 or any(plan.run_id == run_id for plan in self.plans.values()):
            raise ValueError("이미 해당 실행에 대한 승인 요청이 있습니다.")
        evidence = row["failed_tests"][0]["error"] if row["failed_tests"] else row["error"]
        plan = Plan(uuid4().hex, run_id, actor[2], row["test_type"], action, row["qa_fault"], output["suspected_cause"],
                    evidence, report_hash(row), time.monotonic() + 300)
        self.audit("created", plan)
        self.plans[plan.id] = plan
        return plan

    async def decide(self, actor, plan_id, approve, acknowledge=None):
        self.authorize(actor)
        if not self.recovery:
            raise ValueError("원격 복구가 비활성화되어 있습니다.")
        plan = self.plans.get(plan_id)
        if not plan or time.monotonic() >= plan.deadline or actor[2] != plan.requester:
            raise ValueError("현재 사용자가 사용할 수 있는 유효한 승인이 없습니다.")
        if approve and self.recovery_lock.locked():
            raise ValueError("다른 복구가 진행 중입니다.")
        del self.plans[plan_id]
        if not approve:
            self.audit("rejected", plan)
            return None
        async with self.recovery_lock:
            began = time.monotonic()
            try:
                row = await self.inspect(actor, plan.run_id)
                if (row["environment"] != "qa" or row["status"] not in FAILURES or
                        report_hash(row) != plan.report_fingerprint or row["qa_fault"] != plan.fault or
                        plan.run_id in self.claimed):
                    raise ValueError("복구 대상이 변경되었습니다.")
                if time.monotonic() >= plan.deadline:
                    raise ValueError("복구 승인이 만료되었습니다.")
                if plan.action == "restore_qa_smoke_config":
                    if not restore_supported(row) or self.demo_dir is None:
                        raise ValueError("복구 정책이 이 실행을 허용하지 않습니다.")
                    with locked(self.demo_dir) as marker:
                        if marker_id(marker) != plan.fault:
                            raise ValueError("QA 설정이 변경되었습니다.")
                self.audit("approved", plan)
                self.claimed.add(plan.run_id)
                if plan.action == "restore_qa_smoke_config":
                    restore(self.demo_dir, plan.fault)
                self.audit("executed", plan)
                started = await self.mcp.start(plan.kind, "qa")
                self.audit("verification_started", plan, verification=started["run_id"])
                if acknowledge:
                    await acknowledge(started["run_id"])
                result = project(await self.mcp.wait(started["run_id"]))
                self.audit("verified", plan, verification=started["run_id"], status=result["status"])
                return result, round(time.monotonic() - began)
            except (OSError, ValueError, TimeoutError):
                self.audit("failed", plan)
                raise ValueError("복구 또는 재검증을 완료하지 못했습니다. 관리자 확인이 필요합니다.") from None


async def dispatch_alerts(rows, state: Path, send) -> None:
    """Keep a Discord-specific receipt and dedup marker even if SMTP is enabled."""
    for row in reversed(rows):
        if row["status"] not in FAILURES:
            continue
        receipt = state / (row["run_id"] + ".alert")
        if receipt.exists():
            continue
        marker = state / ("alert-" + fingerprint(row))
        if recently_sent(marker):
            receipt.write_text("suppressed")
            continue
        failure = state / (row["run_id"] + ".alert-error")
        if failure.exists() and time.time() - failure.stat().st_mtime < 60:
            continue
        try:
            await asyncio.wait_for(send(row), 20)
        except (OSError, RuntimeError, TimeoutError):
            failure.touch()
            continue
        marker.touch()
        receipt.write_text("sent")
        (state / (row["run_id"] + ".alert-error")).unlink(missing_ok=True)
