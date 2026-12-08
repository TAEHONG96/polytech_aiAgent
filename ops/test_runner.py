"""Shared MCP and scheduler runner. Requires a Linux Docker host."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from uuid import uuid4

from ops.config import PROFILES, ROOT, browser_env, state_dir
from ops.notifier import notify
from ops.discord_reports import FAILURES, publish
from ops.qa_fault import INVALID_ROUND, locked, marker_id

RUN_ID = re.compile(r"run-[0-9a-f]{32}")
ANSI_COLOR = re.compile(r"\x1b\[[0-9;]*m")
ASSERTION = re.compile(r"\bexpect\(locator\)\.(to[A-Z][A-Za-z]+) failed\b")
SMOKE_ERROR = re.compile(
    r"(?:health|로그인|티켓 목록|티켓 상세|승인 SOP|브라우저 오류와 쓰기 차단)"
    r" 실패 · JS 오류 \d+ · 차단된 쓰기 \d+(?: · ERR_[A-Z_]+)?"
)


class BusyError(ValueError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save(folder: Path, result: dict) -> None:
    pending = folder / "result.tmp"
    pending.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(folder / "result.json")


def record_discord(result: dict) -> None:
    if outbox := os.environ.get("DCO_DISCORD_OUTBOX"):
        try:
            publish(result, Path(outbox))
            result["discord_notification"] = "available" if result["status"] in FAILURES else "not_required"
        except (OSError, ValueError, KeyError, TypeError):
            result["discord_notification"] = "failed_to_publish"


def get_result(run_id: str) -> dict:
    if not RUN_ID.fullmatch(run_id):
        raise ValueError("Invalid run ID.")
    folder = state_dir() / run_id
    try:
        result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError("Unknown run ID.") from None
    if result["status"] == "running" or result["notification"] == "pending":
        with (folder / "active.lock").open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return result
            result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
            if result["status"] == "running":
                ended = utc_now()
                elapsed = datetime.fromisoformat(ended) - datetime.fromisoformat(result["started_at"])
                result.update(status="interrupted", ended_at=ended, duration_seconds=elapsed.total_seconds(),
                              error="Runner exited before saving a result. Inspect the private QA logs.",
                              notification="interrupted")
                record_discord(result)
                save(folder, result)
            elif result["notification"] == "pending":
                result["notification"] = "interrupted"
                save(folder, result)
    return result


def start(test_type: str, environment: str, *, recheck_of: str | None = None, defer_alert: bool = False) -> tuple[dict, subprocess.Popen]:
    if (test_type, environment) not in PROFILES:
        raise ValueError("Smoke allows qa or production. Regression requires qa.")
    state = state_dir()
    with (state / "automation.lock").open("ab") as global_lock:
        try:
            fcntl.flock(global_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BusyError("Another automation run is active.") from None
        run_id = "run-" + uuid4().hex
        folder = state / run_id
        folder.mkdir(mode=0o700)
        with (folder / "active.lock").open("ab") as active_lock:
            fcntl.flock(active_lock, fcntl.LOCK_EX)
            result = dict(run_id=run_id, test_type=test_type, environment=environment, status="running",
                          started_at=utc_now(), ended_at=None, duration_seconds=None, total=0, passed=0,
                          failed=0, skipped=0, flaky=0, failed_tests=[], error="", artifacts=[],
                          report_path=f"{run_id}/result.json", recheck=recheck_of is not None, recheck_of=recheck_of,
                          notification="deferred" if defer_alert else "pending")
            save(folder, result)
            try:
                child = subprocess.Popen(
                    [sys.executable, "-m", "ops.test_runner", "_worker", run_id],
                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True, pass_fds=(global_lock.fileno(), active_lock.fileno()),
                    umask=0o077,
                )
            except OSError:
                result.update(status="error", ended_at=utc_now(), duration_seconds=0,
                              error="Could not start the local test worker.", notification="unavailable")
                save(folder, result)
                raise ValueError(result["error"]) from None
    return result, child


def failed_specs(suites, parents=()):
    for suite in suites:
        names = (*parents, suite["title"])
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                if test["status"] not in {"unexpected", "flaky"}:
                    continue
                errors = [attempt.get("error", {}).get("message", "") for attempt in test["results"]]
                diagnostic = next((match[0] for message in errors if (match := SMOKE_ERROR.search(message))), None)
                if not diagnostic and any(attempt.get("status") == "timedOut" for attempt in test["results"]):
                    diagnostic = "Playwright test exceeded its configured timeout."
                if not diagnostic:
                    diagnostic = next((
                        f"Playwright assertion {match[1]} failed."
                        for message in errors if (match := ASSERTION.search(ANSI_COLOR.sub("", message)))
                    ), None)
                yield {"name": " / ".join(name for name in (*names, spec["title"]) if name),
                       "error": diagnostic or "Playwright assertion or test execution failed."}
        yield from failed_specs(suite.get("suites", []), names)


def collect(folder: Path, result: dict) -> bool:
    suite_timeout = False
    for report in sorted(folder.glob("*/results.json")):
        data = json.loads(report.read_text(encoding="utf-8"))
        suite_timeout |= any("for the entire test run" in error.get("message", "") and
                             "Timed out" in error["message"] for error in data.get("errors", []))
        stats = data["stats"]
        for field, key in (("passed", "expected"), ("failed", "unexpected"), ("skipped", "skipped"), ("flaky", "flaky")):
            result[field] += stats[key]
        result["failed_tests"].extend(failed_specs(data["suites"]))
    result["total"] = sum(result[key] for key in ("passed", "failed", "skipped", "flaky"))
    files = (path for path in folder.rglob("*") if path.is_file() and (
        path.name in {"run.log", "results.json", "trace.zip", "failure.png"} or path.name.endswith("-services.log")
        or path.name.startswith("test-failed-") and path.suffix == ".png"
    ))
    result["artifacts"] = sorted(str(path.relative_to(folder.parent)) for path in files)
    return suite_timeout


def run_worker(run_id: str) -> None:
    state = state_dir()
    folder = state / run_id
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    mode, limit = PROFILES[result["test_type"], result["environment"]]
    began = time.monotonic()
    try:
        env = browser_env() | {"DCO_TEST_STATE_DIR": str(state)}
        if mode == "qa-smoke" and (directory := os.environ.get("DCO_QA_DEMO_DIR")):
            with locked(Path(directory)) as marker:
                if fault := marker_id(marker):
                    result["qa_fault"] = fault
                    env["DCO_QA_SMOKE_OVERRIDE"] = INVALID_ROUND
        with (folder / "run.log").open("ab") as log:
            child = subprocess.Popen(
                ["bash", str(ROOT / "infra/playwright/run.sh"), mode, str(folder)],
                cwd=ROOT, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
            )
            try:
                code = child.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
                code = 124
        suite_timeout = collect(folder, result)
        if code in (124, 137) or suite_timeout:
            result.update(status="timed_out", error="Test execution exceeded its time limit.")
        elif code == 75:
            result.update(status="busy", error="The existing Playwright or deployment runner holds the lock.")
        elif code == 0 and result["passed"] and not (result["failed"] or result["flaky"]):
            result["status"] = "passed"
        else:
            error = "Playwright tests failed." if result["failed"] else "Test setup, cleanup, or test execution failed."
            if result["flaky"] and code == 0:
                error = "Playwright passed on retry after an initial failure."
            result.update(status="failed", error=error)
    except (OSError, ValueError, KeyError, TypeError):
        result.update(status="error", error="Could not launch the test runner or read its results.")
    result.update(ended_at=utc_now(), duration_seconds=round(time.monotonic() - began, 2))
    save(folder, result)
    record_discord(result)
    if "discord_notification" in result:
        save(folder, result)
    if result["notification"] == "deferred" and result["status"] in {"failed", "timed_out", "error"}:
        return
    try:
        result["notification"] = (notify(result, state, retry=result["recheck"])
                                  if result["status"] not in {"passed", "busy"} else "not_required")
    except (OSError, ValueError, KeyError, RuntimeError):
        result["notification"] = "failed"
    save(folder, result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("test_type", choices=["smoke", "regression"])
    run.add_argument("environment", choices=["qa", "production"])
    run.add_argument("--retry-once", action="store_true", help="Recheck a failed run once before notifying.")
    get = sub.add_parser("get")
    get.add_argument("run_id")
    worker = sub.add_parser("_worker", help=argparse.SUPPRESS)
    worker.add_argument("run_id")
    args = parser.parse_args()
    try:
        if args.command == "_worker":
            # Internal processes inherit both locked descriptors until exit.
            if not RUN_ID.fullmatch(args.run_id):
                return 2
            run_worker(args.run_id)
            return 0
        if args.command == "get":
            print(json.dumps(get_result(args.run_id), ensure_ascii=False, indent=2))
            return 0
        result, child = start(args.test_type, args.environment, defer_alert=args.retry_once)
        child.wait()
        result = get_result(result["run_id"])
        if args.retry_once and result["status"] in {"failed", "timed_out", "error"}:
            first_id = result["run_id"]
            result, child = start(args.test_type, args.environment, recheck_of=first_id)
            child.wait()
            result = get_result(result["run_id"])
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "passed" else 1
    except BusyError as exc:
        print(str(exc), file=sys.stderr)
        return 75
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
