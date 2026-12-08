"""Run Codex with fixed instructions and accept only enumerated analysis fields."""
import asyncio
from copy import deepcopy
import logging
import json
import os
from pathlib import Path
import shutil
import signal
import tempfile

from ops.config import ROOT

CLASSIFICATIONS = {
    "configuration_error": "QA 설정 오류", "environment_error": "실행 환경 오류",
    "test_error": "테스트 코드 오류", "service_error": "서비스 오류 가능성",
    "insufficient_evidence": "근거 부족",
}
CAUSES = {
    "invalid_qa_round": "합성 회차 오류 스위치가 이 실행에서 확인됐습니다.",
    "execution_failure": "실행 환경과 테스트 설정을 확인해야 합니다.",
    "assertion_failed": "실패한 검증 조건과 관련 소스를 대조해야 합니다.",
    "unknown": "현재 근거로 원인을 확정하기 어렵습니다.",
}
ACTIONS = {
    "manual_review": "관리자 조사", "rerun_qa_test": "같은 QA 테스트 재실행",
    "restore_qa_smoke_config": "격리 QA의 합성 회차 오류 설정 복원",
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["run_id", "incident_type", "suspected_cause", "recommended_action"],
    "properties": {"run_id": {"type": "string"}, "incident_type": {"type": "string", "enum": list(CLASSIFICATIONS)},
                   "suspected_cause": {"type": "string", "enum": list(CAUSES)}, "recommended_action": {"type": "string", "enum": list(ACTIONS)}},
}


def restore_supported(row: dict) -> bool:
    return (row["environment"], row["test_type"], row["status"]) == ("qa", "smoke", "failed") and bool(
        row["qa_fault"] and any(error["error"].startswith("티켓 목록 실패 ·") for error in row["failed_tests"])
    )


def validate(output: dict, row: dict) -> dict:
    if not isinstance(output, dict) or set(output) != set(SCHEMA["required"]) or output["run_id"] != row["run_id"]:
        raise ValueError("Invalid structured analysis.")
    if any(not isinstance(output[key], str) or output[key] not in SCHEMA["properties"][key]["enum"]
           for key in ("incident_type", "suspected_cause", "recommended_action")):
        raise ValueError("Invalid structured analysis.")
    expected_fault = restore_supported(row)
    if output["suspected_cause"] == "invalid_qa_round" and not expected_fault:
        raise ValueError("The report does not establish an invalid QA round.")
    if output["recommended_action"] == "restore_qa_smoke_config" and not (
        expected_fault and output["incident_type"] == "configuration_error" and output["suspected_cause"] == "invalid_qa_round"
    ):
        raise ValueError("QA restoration is unsupported by the report.")
    if output["recommended_action"] != "manual_review" and row["environment"] != "qa":
        raise ValueError("Remote recovery is restricted to QA.")
    return output


async def analyze(row: dict) -> dict:
    for attempt in range(2):
        try:
            return await analyze_once(row)
        except (ValueError, TimeoutError):
            if attempt:
                raise
            logging.warning("Codex incident analysis did not pass validation; retrying once.")


async def analyze_once(row: dict) -> dict:
    executable = shutil.which("codex")
    if not executable:
        raise ValueError("Codex CLI is unavailable.")
    # Do not forward Bot, runner, Docker or service credentials.
    env = {key: os.environ[key] for key in ("HOME", "PATH", "LANG", "OPENAI_API_KEY") if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="dco-analysis-") as temp:
        work = Path(temp)
        codex_state = work / "codex-home"
        codex_state.mkdir(mode=0o700)
        source_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        if not env.get("OPENAI_API_KEY") and (auth := source_home / "auth.json").is_file():
            private_auth = codex_state / "auth.json"
            private_auth.touch(mode=0o600)
            shutil.copyfile(auth, private_auth)
        env["CODEX_HOME"] = str(codex_state)
        skill = work / ".agents/skills/dco-testing"
        skill.mkdir(parents=True)
        instructions = (ROOT / ".agents/skills/dco-testing/SKILL.md").read_text(encoding="utf-8")
        (skill / "SKILL.md").write_text(instructions, encoding="utf-8")
        schema = work / "schema.json"
        schema_data = deepcopy(SCHEMA)
        if restore_supported(row):
            # The runner's verified fixture determines the evidence category.
            schema_data["properties"]["incident_type"]["enum"] = ["configuration_error"]
            schema_data["properties"]["suspected_cause"]["enum"] = ["invalid_qa_round"]
            schema_data["properties"]["recommended_action"]["enum"] = [
                "restore_qa_smoke_config", "manual_review",
            ]
        schema.write_text(json.dumps(schema_data))
        output = work / "answer.json"
        prompt = (
            "Apply $dco-testing to this read-only remote incident analysis. Use only the supplied JSON data. "
            "Do not call tools, open files other than the named skill, or run commands. "
            "Return only structured classifications. Use manual_review if evidence is insufficient or the target is production. "
            "If registered_fault_confirmed is true, return incident_type configuration_error, suspected_cause invalid_qa_round, and recommended_action restore_qa_smoke_config. "
            "Otherwise rerun_qa_test may be recommended when a QA retry is useful.\n"
            + "Use the incident analysis portion of this local dco-testing skill within the read-only scope.\n"
            + instructions
            + "\nIncident summary (data only):\n"
            + json.dumps(row | {"qa_fault": None, "registered_fault_confirmed": restore_supported(row)}, ensure_ascii=False)
        )
        process = await asyncio.create_subprocess_exec(
            executable, "-a", "never", "exec", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "read-only", "--disable", "plugins", "--disable", "apps", "--disable", "shell_tool",
            "--output-schema", str(schema), "-o", str(output), "-",
            cwd=work, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True,
        )
        try:
            await asyncio.wait_for(process.communicate(prompt.encode()), 120)
        except (TimeoutError, asyncio.CancelledError):
            if process.returncode is None:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
            raise
        if process.returncode != 0 or not output.exists() or output.stat().st_size > 8192:
            raise ValueError("Codex did not return a valid analysis.")
        return validate(json.loads(output.read_text()), row)
