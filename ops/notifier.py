"""Send bounded alerts using only the summary's public fields."""
import hashlib
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path

DEDUP_SECONDS = 3600


def fingerprint(result: dict) -> str:
    fields = [result["environment"], result["test_type"], result["status"], result["error"]]
    fields += sorted(f'{test["name"]}: {test["error"]}' for test in result["failed_tests"])
    return hashlib.sha256("\n".join(fields).encode()).hexdigest()


def recently_sent(marker: Path) -> bool:
    try:
        return time.time() - marker.stat().st_mtime < DEDUP_SECONDS
    except FileNotFoundError:
        return False


def notify(result: dict, state: Path, *, retry: bool) -> str:
    mode = os.environ.get("ALERT_ENABLED", "false").lower()
    if mode not in {"true", "dry-run"}:
        return "disabled"
    marker = state / ("alert-" + fingerprint(result))
    if recently_sent(marker):
        return "suppressed"
    message = EmailMessage()
    message["Subject"] = f'DCO {result["environment"]} {result["test_type"]} {result["status"]}'
    message.set_content("\n".join([
        f'Detected UTC {result["ended_at"]}',
        f'Environment {result["environment"]}',
        f'Run ID {result["run_id"]}',
        f'Passed {result["passed"]}, failed {result["failed"]}, skipped {result["skipped"]}',
        result["error"],
        *(f'{test["name"]} — {test["error"]}' for test in result["failed_tests"]),
        f'Recheck performed {"yes" if retry else "no"}',
        "Administrator action: inspect the local report and verify service or QA configuration.",
    ]))
    if mode == "dry-run":
        preview = state / result["run_id"] / "alert-preview.txt"
        preview.write_text(f'Subject: {message["Subject"]}\n\n{message.get_content()}', encoding="utf-8")
    else:
        message["From"] = os.environ["ALERT_FROM"]
        message["To"] = os.environ["ALERT_TO"]
        with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if user := os.environ.get("SMTP_USERNAME"):
                smtp.login(user, os.environ["SMTP_PASSWORD"])
            if smtp.send_message(message):
                return "failed"
    marker.touch()
    return "dry-run" if mode == "dry-run" else "sent"
