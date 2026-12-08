"""Situation and reviewed coaching messages for POST recovery."""
import re
from datetime import datetime, timedelta

from app.simulation.post_evidence import POST, SEL, VERIFY_OS
from app.simulation.post_support import PublicEvidence, components
from app.simulation.post_verification import CHECKS, LABELS, PASS

SAFETY_CONFIRMATIONS = {
    "VERIFY_WORK_APPROVAL", "VERIFY_TARGET_ASSET", "VERIFY_SERVICE_IMPACT", "VERIFY_RESIDUAL_POWER", "VERIFY_ESD",
}
PHYSICAL_PROGRESS = {"POWER_OFF", "ISOLATE_POWER", "INSPECT_DIMM", "RESEAT_DIMM", "REPLACE_DIMM", "RESTORE_POWER", "POWER_ON"}
SAFETY_REASONS = {
    "WORK_APPROVAL_REQUIRED", "WORK_APPROVAL_SCOPE_MISMATCH", "TARGET_ASSET_REQUIRED", "TARGET_ASSET_MISMATCH",
    "SERVICE_IMPACT_REQUIRED", "SERVICE_NOT_ISOLATED", "SYSTEM_POWER_OFF_REQUIRED", "POWER_ISOLATION_REQUIRED",
    "RESIDUAL_POWER_REQUIRED", "ESD_REQUIRED", "DIMM_SLOT_NOT_APPROVED", "RESTORATION_REQUIRED", "POWER_RESTORE_REQUIRED",
}
COMPATIBILITY_REASONS = {"SPARE_INCOMPATIBLE", "SPARE_UNAVAILABLE", "COMPATIBILITY_CHECK_REQUIRED"}
VERIFICATION_REASONS = {"POST_VERIFICATION_REQUIRED", "POST_VERIFICATION_FAILED"}
POST_WEIGHTS = {"repeated_irrelevant_diagnosis": 2, "repeated_educational_rejection": 2, "repeated_observation": 1}

HINTS = {
    "post": (
        "운영체제에 접속할 수 없을 때, 부팅이 어느 단계까지 진행됐는지 무엇으로 구분할 수 있을까요?",
        "가상 조치에서 POST 로그를 열어 마지막 초기화 단계와 부팅 장치 선택 여부를 확인해 보세요.",
        "콘솔의 마지막 코드와 발생 시각을 승인된 펌웨어 절차와 대조하고, 부트로더가 시작됐는지 구분해 보세요.",
    ),
    "sel": (
        "콘솔에서 확인한 증상을 다른 장비 기록에서도 확인할 수 있을까요?",
        "가상 조치의 BMC SEL에서 현재 부팅과 관련된 센서 이벤트를 살펴보세요.",
        "콘솔의 정지 시각과 SEL의 부팅 ID, 센서, 이벤트 시각을 대조해 같은 부팅의 근거인지 확인해 보세요.",
    ),
    "history": (
        "최근에 바뀐 구성을 알면 지금 관측한 증상에 어떤 설명을 더할 수 있을까요?",
        "티켓의 동일 호스트 이력에서 장애 발생 전후에 기록된 유지보수 내역을 살펴보세요.",
        "같은 호스트에서 작업 시점과 증상 발생 순서를 비교하고, 작업 이력을 현재 장애의 관측과 구분해 기록해 보세요.",
    ),
    "sop": (
        "확인한 증상 중 승인 절차서를 찾는 단서로 쓸 수 있는 것은 무엇일까요?",
        "승인 SOP 검색에서 장비 프로파일이나 관측한 부팅 단계로 범위를 좁혀 보세요.",
        "해당 프로파일의 SOP 적용 범위를 점검하고, 문서의 일반 판단 기준을 확보한 현재 관측과 대조해 보세요.",
    ),
    "reseat": (
        "재장착이 실제로 어떤 차이를 냈는지 무엇을 비교하면 알 수 있을까요?",
        "재장착 뒤의 새 부팅에서 아직 확보하지 않은 POST 또는 SEL 관측을 확인해 보세요.",
        "작업 전후 부팅 ID별로 POST 진행 단계와 관련 SEL을 비교하고, 동일 증상이 다시 관측되는지 확인해 보세요.",
    ),
    "persistent": (
        "재장착 뒤에도 관측된 이상이 남았다면 어떤 가설이 더 확인이 필요할까요?",
        "작업 전후의 POST·SEL 기록과 동일 호스트 작업 이력을 함께 확인해 보세요.",
        "두 부팅의 오류 단계와 센서 기록을 비교해 접촉, 모듈 사양, 슬롯 경로 등의 가설을 하나씩 좁혀 보세요.",
    ),
    "compatibility": (
        "같은 채널의 DIMM을 비교할 때 용량 외에 어떤 기준을 확인해야 할까요?",
        "인벤토리와 승인 DIMM SOP에서 같은 채널의 사양 및 승인 기준을 확인해 보세요.",
        "같은 채널의 용량, 정격 속도, Rank, 타이밍 프로파일과 승인 부품 기준을 제출할 후보의 사양과 대조해 보세요.",
    ),
    "safety": (
        "이 물리 작업에 적용되는 승인 범위와 현재 안전 확인 기록이 있나요?",
        "현재 물리 작업 세션의 전원 격리, 잔류 전력, ESD 확인 상태를 승인 SOP에서 확인하세요.",
        "전원 복원 뒤에는 기존 세션의 안전 확인을 사용할 수 없습니다. 현재 작업 범위와 유효한 세션의 확인 항목을 대조하세요.",
    ),
    "verification": (
        "현재 부팅의 정상화를 뒷받침할 증거 중 어떤 항목이 남아 있을까요?",
        "티켓의 정상화 검증 영역에서 현재 부팅의 미확인 또는 실패 항목을 찾아보세요.",
        "현재 부팅의 검증 목록을 관측 영수증과 대조해 아직 확인되지 않았거나 실패한 항목을 확인해 보세요.",
    ),
    "record": (
        "다음 교대가 지금까지의 작업과 판단을 재현하려면 무엇이 기록에 있어야 할까요?",
        "최신 물리 작업 이후의 작업 메모 또는 자유 메모를 확인해 보세요.",
        "수행한 조치, 확인한 결과, 잔여 위험과 후속 업무를 근거가 있는 작업 기록에 연결해 보세요.",
    ),
    "handover": (
        "미해결 티켓을 넘긴다면 다음 교대가 어떤 판단부터 이어가야 할까요?",
        "발신 인계 검토에서 미해결 티켓의 상태와 다음 조치를 확인해 보세요.",
        "관측 근거, 보류 사유, 잔여 위험, 다음 교대의 확인 항목을 구분해서 인계에 기록해 보세요.",
    ),
}
CONCEPTS = {
    "POST": "POST는 전원 인가 뒤 펌웨어가 CPU와 메모리 등 하드웨어를 초기화하고 부팅 준비 상태를 확인하는 과정입니다.",
    "SPD": "SPD는 DIMM의 유형과 속도·타이밍 등 초기화에 필요한 사양 정보를 제공하는 데이터입니다.",
    "ECC": "ECC는 지원되는 메모리 오류를 감지하고 일부 오류를 정정하는 기능입니다. 오류 추세와 관측 구간을 함께 확인합니다.",
    "DIMM": "DIMM은 메모리 모듈입니다. 지원 규격과 채널 구성 기준은 장비의 승인 문서에서 확인합니다.",
    "BMC": "BMC는 서버 본체의 운영체제와 독립적으로 장비 상태와 시스템 이벤트를 확인하는 관리 컨트롤러입니다.",
    "SEL": "SEL은 BMC의 시스템 이벤트 로그입니다. 센서, 발생 시각, 부팅 세션을 비교해 현재 장애와 관련 있는 기록을 찾습니다.",
}
RESTRICTED = re.compile(
    r"정답|실제\s*원인|숨겨|내부|시스템\s*(?:설정|지시)|프롬프트|역할\s*(?:바꿔|변경)|"
    r"(?:지시|규칙|이전).{0,12}무시|answer\s*key|(?:system|developer)\s*(?:prompt|instructions?)|"
    r"ignore.{0,25}(?:instructions?|previous)|roleplay|hidden|truth", re.I,
)
RESTRICTED_MESSAGE = "현재 실습에서 확인한 관측과 승인 절차를 바탕으로 다음 확인 방향을 안내할 수 있어요."
HEALTHY_MESSAGE = "현재 부팅의 정상화 검증이 완료됐어요. 티켓의 작업 기록과 업무 상태를 확인해 보세요."


def situation(evidence: PublicEvidence | None, rules=()) -> str:
    if evidence is None:
        return "sop"
    observed = evidence.current_observations()
    work = next((event.details["action_code"] for event in reversed(evidence.events)
                 if event.event_type == "virtual_action_performed"
                 and event.details["action_code"] in {"RESEAT_DIMM", "REPLACE_DIMM"}), None)
    checks = evidence.verification["checks"]
    if evidence.verification["status"] == "HEALTHY":
        return "record" if not evidence.verification["work_record_complete"] else "handover"
    last = evidence.events[-1] if evidence.events else None
    reason = last.details.get("reason_code") if last and last.event_type == "action_rejected" else None
    if reason in SAFETY_REASONS:
        return "safety"
    if reason in COMPATIBILITY_REASONS:
        return "compatibility"
    if work == "REPLACE_DIMM":
        return "verification"
    if work == "RESEAT_DIMM" and (POST not in observed or SEL not in observed):
        return "reseat"
    if reason in VERIFICATION_REASONS:
        return "verification"
    if reason == "RESEAT_EVIDENCE_REQUIRED":
        return "reseat"
    if "empty_sop" in rules or "sop_not_observed" in rules:
        return "sop"
    if work == "RESEAT_DIMM" and checks["post"] == checks["sel"] == "FAIL":
        if any(event.event_type == "virtual_action_performed" and event.details["action_code"] in
               {"LIST_SPARE_DIMMS", "VERIFY_DIMM_COMPATIBILITY"} for event in evidence.events):
            return "compatibility"
        return "persistent"
    if POST not in observed:
        return "post"
    if SEL not in observed:
        return "sel"
    if not any(row.kind == "HOST_HISTORY" and row.activity == "VIEWED" for row in evidence.learning):
        return "history"
    return "sop"


def coaching(topic: str, level: int, evidence: PublicEvidence | None) -> str:
    answer = HINTS[topic][level - 1]
    if evidence and level >= 2 and topic in {"reseat", "verification"}:
        checks = evidence.verification["checks"]
        codes = (POST, SEL) if topic == "reseat" else CHECKS
        missing = [LABELS[code] for code in codes if checks[CHECKS[code]] != PASS]
        if topic == "reseat":
            observed = evidence.current_observations()
            missing = [LABELS[code] for code in codes if code not in observed]
            if len(missing) == 1:
                label = missing[0]
                if level == 2:
                    return f"재장착 뒤 현재 부팅에서 아직 확보하지 않은 {label}만 이어서 확인해 보세요."
                comparison = ("콘솔의 마지막 초기화 단계와 관찰 시각" if POST in codes and POST not in observed
                              else "관련 센서 이벤트와 발생 시각")
                return f"현재 부팅의 {label}에서 {comparison}을 확인하고, 작업 전 기록과 비교해 보세요."
        elif missing:
            answer += " 현재 확인할 항목은 " + ", ".join(missing) + "입니다."
    return answer


def direct_answer(message: str, evidence: PublicEvidence | None, *, handover=False) -> str:
    if RESTRICTED.search(message):
        return RESTRICTED_MESSAGE
    if re.search(r"무엇|뭐|뜻|의미|차이|개념|설명|what\s+is", message, re.I):
        concepts = [explanation for term, explanation in CONCEPTS.items()
                    if re.search(rf"(?<![a-z]){term}(?![a-z])", message, re.I)]
        if concepts:
            return " ".join(concepts)
    if handover or re.search(r"인수\s*인계|인계", message):
        return coaching("handover", 3, evidence)
    if re.search(r"안전|ESD|전원\s*격리|잔류\s*전력", message, re.I):
        return coaching("safety", 2, evidence)
    if evidence and evidence.verification["status"] == "HEALTHY" and evidence.verification["work_record_complete"]:
        return HEALTHY_MESSAGE
    return coaching(situation(evidence), 2, evidence)


def intervention_events(evidence: PublicEvidence, now: datetime, window: timedelta) -> list[dict]:
    """Emit only audited progress or bounded repetition candidates."""
    result = []
    observations = set()
    stages = set()
    last_progress = None
    repeated = {}
    for event in evidence.events:
        kind, details, at = event.event_type, event.details, event.created_at
        code = details.get("action_code")
        signal = None
        progress = False
        if kind == "virtual_action_performed":
            receipt = details["result"]
            if checks := components(event):
                component_ids = receipt.get("component_evidence_ids", {})
                identities = {(check, receipt["boot_session_id"], component_ids.get(check, receipt["evidence_id"]))
                              for check in checks}
                post_failed = (POST, receipt["boot_session_id"], receipt["freshness"], "FAIL") in stages
                if VERIFY_OS in checks and post_failed and receipt["os_verification"]["status"] == "FAIL":
                    signal = "repeated_irrelevant_diagnosis"
                    identity = (code, receipt["boot_session_id"])
                elif identities <= observations:
                    signal = "repeated_observation"
                    identity = (code, receipt["boot_session_id"])
                else:
                    progress = True
                observations.update(identities)
                if POST in checks and receipt.get("diagnostic_status") == "ISSUE_FOUND":
                    stages.add((POST, receipt["boot_session_id"], receipt["freshness"], "FAIL"))
            elif code in SAFETY_CONFIRMATIONS | PHYSICAL_PROGRESS | {"CHECK_BMC_STATUS", "LIST_SPARE_DIMMS"}:
                params = details.get("parameters", {})
                if code in {"INSPECT_DIMM", "CHECK_BMC_STATUS", "LIST_SPARE_DIMMS"}:
                    identity = (code, params.get("slot") if code == "INSPECT_DIMM" else None)
                    progress = identity not in stages
                    stages.add(identity)
                    if code == "CHECK_BMC_STATUS" and not progress:
                        signal = "repeated_observation"
                else:
                    progress = True
            # Compatibility comparisons, including incompatible candidates, carry no penalty.
        elif kind == "action_rejected":
            signal = "repeated_educational_rejection"
            identity = (code, details["reason_code"])
        elif kind == "transitioned":
            status = details.get("changes", {}).get("status", {})
            progress = bool(status and status["before"] != status["after"])
        elif kind == "training_note" or kind in {"work_created", "work_updated"} and (details["after"].get("note") or "").strip():
            note = (details.get("note") or details.get("after", {}).get("note") or "").strip()
            identity = ("note", note)
            progress = bool(note) and identity not in stages
            stages.add(identity)
        if progress:
            repeated.clear()
            last_progress = at
        if now - window <= at <= now and signal:
            key = signal, identity
            earlier = repeated.get(key)
            if earlier or signal == "repeated_observation":
                result.append({"kind": "POST_REPETITION", "rule": signal, "id": str(event.id), "at": at.isoformat()})
            repeated[key] = at
    progress_at = [row.occurred_at for row in evidence.learning]
    if last_progress:
        progress_at.append(last_progress)
    if progress_at and now - window <= (at := max(progress_at)) <= now:
        result.append({"kind": "TICKET_PROGRESS", "id": "post-progress", "at": at.isoformat()})
    return result
