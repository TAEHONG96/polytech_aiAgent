"""POST diagnosis with observed facts and bounded hypothesis ranking."""
import asyncio
import time

from google.genai import types
from pydantic import ValidationError

from app.agent.analysis import Budget, Trace, content_of, user_content
from app.agent.provider import AnalysisFailure
from app.agent.schemas import AnalysisDraft, Statement, StrictInput, validate_draft
from app.agent.skills import select_skill
from app.simulation.post_evidence import POST, SEL
from app.simulation.post_verification import CHECKS, LABELS, PASS

HYPOTHESES = {
    "memory_path": "현재 POST가 메모리 초기화에서 멈췄다면 모듈·접촉·슬롯 경로를 원인 후보로 볼 수 있습니다.",
    "configuration": "펌웨어와 DIMM의 사양 또는 채널 구성 불일치도 같은 단계에 영향을 줄 수 있습니다.",
    "changed_component": "작업 전후 관측이 개선됐다면 최근 변경한 구성 요소와 접촉 상태를 우선 가설로 둘 수 있습니다.",
}


class Ranking(StrictInput):
    first: str


async def prioritize(model, budget, options, evidence):
    if model is None or len(options) < 2:
        return options
    schema = Ranking.model_json_schema()
    schema["properties"]["first"]["enum"] = options
    try:
        response = await budget.invoke(model, [user_content({
            "purpose": "post_hypothesis_ranking", "options": {key: HYPOTHESES[key] for key in options},
            "observed_checks": evidence.verification["checks"],
        })], types.GenerateContentConfig(
            system_instruction="관측 체크 상태를 기준으로 제공된 가설 ID 중 먼저 살펴볼 하나를 고르세요.",
            response_mime_type="application/json", response_json_schema=schema, max_output_tokens=450,
        ))
        content_of(response)
        first = Ranking.model_validate_json(response.text or "").first
        if first in options:
            return [first, *(key for key in options if key != first)]
    except (AnalysisFailure, ValidationError):
        pass
    return options


async def diagnose(*, snapshot, ticket_id, model, toolbox, usage, seconds, trace):
    budget = Budget(time.monotonic() + seconds, usage)
    skill = select_skill(usage, "ticket-analysis", "post_public_evidence")
    ticket_args = {"ticket_id": str(ticket_id)}
    observed = snapshot.current_observations()
    search_query = "POST UEFI DIMM 부팅 단계"
    if observed.get(POST, {}).get("error_code"):
        search_query += " " + observed[POST]["error_code"]
    for name, args in (
        ("get_ticket_details", ticket_args), ("get_ticket_history", ticket_args),
        ("search_similar_tickets", {"query": "동일 호스트 이전 유지보수 작업", "limit": 3}),
        ("search_sop", {"query": search_query, "limit": 3}),
    ):
        if budget.remaining() <= 0:
            break
        started = time.monotonic()
        usage.tool_calls += 1
        try:
            async with asyncio.timeout(min(12, budget.remaining())):
                outcome = await skill.execute(toolbox, usage, name, args)
        except TimeoutError:
            trace(Trace(usage.tool_calls, name, "error", {"error_code": "TOOL_TIMEOUT"}, 0))
        else:
            trace(Trace(usage.tool_calls, name, outcome.status, outcome.details, round((time.monotonic() - started) * 1000)))
    usage.embedding_requests = toolbox.embedding_requests
    sources = toolbox.evidence
    facts = [Statement(text=source.content[:500], citation_keys=[source.key])
             for source in sources.values() if source.kind in {"TICKET_DETAILS", "TICKET_HISTORY"} and source.content][:8]
    for source in sources.values():
        if source.kind == "SOP":
            # The source link opens the full approved procedure. The report cites its general scope.
            source.content = "승인 SOP의 일반 기준 · " + source.title
    sop = [source.key for source in sources.values() if source.kind == "SOP"][:2]
    historical = [source.key for source in sources.values() if source.kind == "HISTORICAL_INCIDENT"][:1]
    receipts = [source.key for source in sources.values() if source.kind == "TICKET_HISTORY"][:2]
    checks = snapshot.verification["checks"]
    missing = [LABELS[code] for code, key in CHECKS.items() if checks[key] in {"UNCONFIRMED", "INCONCLUSIVE"}]
    failed = [LABELS[code] for code, key in CHECKS.items() if checks[key] == "FAIL"]
    options = []
    if checks["post"] == "FAIL" and observed.get(POST, {}).get("error_code"):
        options = ["memory_path", "configuration"]
        summary = "현재 부팅의 콘솔에서 POST 중단을 확인했습니다. 관측만으로 부품 결함을 단정할 수 없습니다."
    elif checks["post"] == PASS:
        summary = "현재 부팅의 POST 통과를 확인했습니다. 기술 정상화는 하드웨어 및 OS의 현 세션 검증과 함께 판단합니다."
        if snapshot.work_revision and any(event.details.get("action_code") == "REPLACE_DIMM" for event in snapshot.events):
            options = ["changed_component"]
    else:
        summary = "티켓에 유지보수 뒤 부팅 실패가 기록돼 있습니다. 현재 부팅의 장애 단계와 원인은 추가 관측이 필요합니다."
    order = await prioritize(model, budget, options, snapshot)
    steps = []
    if missing:
        steps.append(Statement(text="현재 부팅에서 자료가 필요한 항목을 확인하세요. " + ", ".join(missing), citation_keys=sop))
    if failed:
        steps.append(Statement(text="실패가 관측된 항목의 영수증을 비교하세요. " + ", ".join(failed), citation_keys=receipts))
    if historical:
        steps.append(Statement(text="과거 동일 호스트 작업의 시점과 현재 증상 발생 순서를 비교하세요.", citation_keys=historical))
    if not steps:
        steps.append(Statement(text="확인한 작업과 결과를 근거가 담긴 작업 기록에 연결하세요.", citation_keys=receipts))
    draft = AnalysisDraft(
        summary=summary, confirmed_facts=facts, diagnostic_steps=steps,
        hypotheses=[Statement(text=HYPOTHESES[key], citation_keys=(receipts + sop)[:4]) for key in order],
        additional_information=missing,
        limitations=["과거 부팅 로그와 작업 이력은 현재 부팅의 정상화 근거로 집계하지 않습니다.",
                     "승인 SOP의 일반 기준은 현재 호스트의 직접 관측과 별개입니다."],
    )
    return validate_draft(draft.model_dump_json(), sources)
