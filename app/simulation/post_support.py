"""Learner evidence shared by the POST analysis and companion."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.knowledge.search import incident_scope
from app.models import Ticket, TicketEvent
from app.simulation.models import LearningEvent, Scenario, ScenarioIncident, SimulationRun
from app.simulation.post_evidence import INVENTORY, POST, SEL, VERIFY_OS
from app.simulation.post_recovery import ACTION_ALIASES, for_ticket, is_post_recovery
from app.simulation.post_verification import CHECKS, LABELS, assess

OBSERVATIONS = frozenset(CHECKS)
AUDIT_EVENTS = ("virtual_action_performed", "action_rejected", "training_note",
                "work_created", "work_updated", "transitioned")


def post_run(db: Session, run: SimulationRun | None) -> bool:
    return run is not None and is_post_recovery(db.get(Scenario, run.scenario_id))


def observed_history(db: Session, ticket: Ticket, user_id) -> list[ScenarioIncident]:
    return list(db.scalars(select(ScenarioIncident).join(
        LearningEvent, LearningEvent.source_id == ScenarioIncident.id,
    ).where(
        *incident_scope(ticket), ScenarioIncident.scenario_host_id == ticket.scenario_host_id,
        LearningEvent.simulation_run_id == ticket.simulation_run_id, LearningEvent.ticket_id == ticket.id,
        LearningEvent.actor_id == user_id, LearningEvent.kind == "HOST_HISTORY", LearningEvent.activity == "VIEWED",
    ).order_by(ScenarioIncident.occurred_at.desc())))


def components(event: TicketEvent) -> frozenset[str]:
    return OBSERVATIONS.intersection(ACTION_ALIASES.get(event.details["action_code"], (event.details["action_code"],)))


@dataclass
class PublicEvidence:
    events: list[TicketEvent]
    learning: list[LearningEvent]
    verification: dict
    boot_id: str | None
    work_revision: int

    def is_current(self, result: dict) -> bool:
        return (self.boot_id is not None and result.get("boot_session_id") == self.boot_id
                and result.get("freshness") == "CURRENT")

    def current_observations(self) -> dict[str, dict]:
        observed = {}
        for event in self.events:
            if event.event_type == "virtual_action_performed" and self.is_current(event.details["result"]):
                for code in components(event):
                    observed[code] = event.details["result"]
        return observed

    def evidence_events(self) -> list[TicketEvent]:
        """Keep one receipt per observation, even if it was opened many times."""
        seen = set()
        selected = []
        for event in reversed(self.events):
            if event.event_type == "action_rejected":
                continue
            if event.event_type == "virtual_action_performed":
                result = event.details["result"]
                identity = (event.details["action_code"], result.get("boot_session_id"), result.get("evidence_id"))
                if identity in seen:
                    continue
                seen.add(identity)
            selected.append(event)
        return selected

    def describe(self, event: TicketEvent) -> str:
        details = event.details
        if event.event_type == "training_note":
            return "교육생 작업 메모 · " + details["note"]
        if event.event_type == "transitioned":
            return "티켓 상태 변경 · " + (details.get("changes", {}).get("status", {}).get("after") or "")
        if event.event_type in {"work_created", "work_updated"}:
            work = details["after"]
            return f"작업 기록 · {work['title']} · {work['status']} · {work.get('note') or ''}"

        code, result = details["action_code"], details["result"]
        parts = [result["message"]]
        if components(event):
            current = self.is_current(result)
            label = "현재 부팅" if current else "과거 부팅 또는 유효하지 않은 조회"
            parts.append(f"{label} · {result.get('boot_session_id') or '미확인'}")
            if POST in components(event) and result.get("error_code"):
                parts.append("관측 POST 코드 " + result["error_code"])
            if INVENTORY in components(event):
                inventory = result["inventory"]
                for kind, snapshot in (("실측", inventory["current"]), ("과거 캐시", inventory["last_successful"])):
                    if snapshot:
                        parts.append(f"{kind} · DIMM {snapshot['dimm_count']}개 · {snapshot['capacity_gib']} GiB")
                    elif kind == "실측":
                        parts.append("실측 미확인")
            logs = result.get("logs", ())
            # A cumulative SEL receipt can contain rows from several sessions.
            sorted_logs = sorted(logs, key=lambda row: (
                bool(current and row.get("boot_session_id") == self.boot_id),
                row["severity"] in {"ERROR", "CRITICAL"},
            ), reverse=True)
            for row in sorted_logs[:6]:
                row_current = current and row.get("boot_session_id") == self.boot_id
                boot = row.get("boot_session_id") or "부팅 미지정"
                context = "현재" if row_current else "과거"
                observed_at = row.get("timestamp")
                if not observed_at and row.get("elapsed_sec") is not None:
                    observed_at = f"+{row['elapsed_sec']}초"
                parts.append(" · ".join(filter(None, (
                    f"{context} {boot}", observed_at, row.get("code"), row.get("sensor"), row["message"],
                ))))
            if VERIFY_OS == code:
                os_result = result["os_verification"]
                parts.append(" · ".join(f"{key} {os_result[key]}" for key in ("os_boot", "ssh_connectivity", "system_state", "status")))
        elif result.get("work_receipt"):
            receipt = result["work_receipt"]
            parts.append(f"물리 작업 영수증 · 작업 슬롯 {receipt['slot']}")
        elif result.get("compatibility"):
            comparison = result["compatibility"]
            parts.append("제출한 부품 비교 결과 · " + ("기준 충족" if comparison["compatible"] else "기준 미충족"))
        return "\n".join(parts)

    def verification_text(self) -> str:
        checks = self.verification["checks"]
        labels = {"PASS": "통과", "FAIL": "실패", "UNCONFIRMED": "미확인", "INCONCLUSIVE": "자료 부족"}
        return "현재 정상화 검증 · " + ", ".join(
            f"{LABELS[code]} {labels[checks[key]]}" for code, key in CHECKS.items()
        )


def collect(db: Session, ticket: Ticket, user_id) -> PublicEvidence | None:
    post = for_ticket(db, ticket)
    if post is None:
        return None
    events = list(db.scalars(select(TicketEvent).where(
        TicketEvent.simulation_run_id == ticket.simulation_run_id, TicketEvent.ticket_id == ticket.id,
        TicketEvent.actor_id == user_id, TicketEvent.event_type.in_(AUDIT_EVENTS),
    ).order_by(TicketEvent.event_sequence)))
    learning = list(db.scalars(select(LearningEvent).where(
        LearningEvent.simulation_run_id == ticket.simulation_run_id, LearningEvent.ticket_id == ticket.id,
        LearningEvent.actor_id == user_id,
    ).order_by(LearningEvent.event_sequence)))
    boot = post.online_boot()
    # No unobserved boot result, installed parts table or scenario configuration crosses this boundary.
    return PublicEvidence(events, learning, assess(db, ticket, post).summary,
                          boot["id"] if boot else None, post.hardware["work_revision"])
