import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import Field, StringConstraints
from sqlalchemy import select

from app.agent.schemas import StrictInput
from app.db import Database
from app.handover.ticket_routes import operations
from app.http import ApiError
from app.models import Ticket, TicketEvent
from app.simulation.access import OwnedRun, WritableRun
from app.simulation.bmc_actions import BMC_SCENARIO, BMC_VERSION, bmc_options
from app.simulation.corpus_actions import SCENARIOS as CORPUS_SCENARIOS, change, diagnosis, inspect, options as corpus_options
from app.simulation.guided_actions import GUIDED_SCENARIOS, GUIDED_VERSION, guided_options
from app.simulation.learning import learning_source
from app.simulation.models import LearningEvent, Scenario, ScenarioHost, ScenarioTicketTemplate, SimulationRunHost
from app.simulation.network_actions import NETWORK_SCENARIO, NETWORK_VERSION, network_options
from app.simulation.post_evidence import EVALUATION_AUDIT, public_event_details
from app.simulation import post_recovery
from app.simulation.routes import StartKey
from app.tickets import Note, TicketStatus, Version, ensure_editable, save_training_action, ticket_by_id

router = APIRouter(prefix="/simulation-runs/{run_id}", tags=["training activity"])
ACTION = "virtual_action_performed"
MEMO = "training_note"
REJECTED = "action_rejected"
POST_STATE_CHANGES = frozenset({"POWER_OFF", "POWER_ON", "ISOLATE_POWER", "RESTORE_POWER", "RESEAT_DIMM", "REPLACE_DIMM"})


def post_state_change_block(ticket: Ticket, code: str) -> post_recovery.Denial | None:
    if ticket.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED) and code in POST_STATE_CHANGES:
        return post_recovery.Denial(
            "POST_TICKET_REOPEN_REQUIRED", "장비 상태를 변경하려면 티켓을 진행 중으로 되돌리세요.", educational=False,
        )
    return None


class ActionInput(StrictInput):
    action_code: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z_]{1,63}$")]
    parameters: Annotated[dict[str, str], Field(max_length=8)] = Field(default_factory=dict)
    note: Note | None = None
    expected_version: Version | None = None


def run_host(db: Database, ticket: Ticket) -> SimulationRunHost:
    host = db.get(SimulationRunHost, (ticket.simulation_run_id, ticket.scenario_host_id))
    if host is None:
        raise ApiError(404, "HOST_NOT_FOUND", "실습 호스트를 찾을 수 없습니다.")
    return host


def rules(db: Database, ticket: Ticket, host: SimulationRunHost) -> dict:
    scenario = db.get(Scenario, ticket.scenario_id)
    if post_recovery.is_post_recovery(scenario) and ticket.scenario_ticket_template_id:
        template = db.get(ScenarioTicketTemplate, ticket.scenario_ticket_template_id)
        if template.template_key == post_recovery.NETWORK_TICKET:
            return {
                "COMPARE_PORT_COUNTERS": inspect(
                    "포트 카운터 표본 확인", "티켓의 로컬 CRC 표본은 확보되어 있고 상대편 표본은 아직 없습니다.",
                    outcome="MISSING_DATA", set={"ports_reviewed": True},
                    observations=[{"label": "이전 근무조 관측", "value": template.initial_ticket["description"]},
                                  {"label": "동일 구간 상대편 표본", "value": None}],
                    unconfirmed=["상대편 포트 오류 증분 및 서비스 영향"],
                ),
                "REQUEST_PEER_MEASUREMENT": change(
                    "상대편 표본 요청", "가상 후속 요청을 기록했습니다. 상대편 표본 제공을 기다립니다.",
                    requires={"ports_reviewed": True}, blocked="먼저 포트 카운터 표본의 누락을 확인하세요.",
                    outcome="REQUEST_RECORDED", unconfirmed=["상대편 표본과 서비스 영향"],
                ),
            }
    catalog = scenario.config.get("action_catalog", [])
    asset = host.state.get("asset_kind")
    guided = scenario.scenario_key in GUIDED_SCENARIOS and scenario.version == GUIDED_VERSION
    if guided and (case := scenario.config.get("guided_cases", {}).get(str(host.scenario_host_id))):
        return guided_options(case)
    result = {item["code"]: (item["label"], item["variants"][asset]) for item in catalog if asset in item["variants"]}
    network_pilot = (scenario.scenario_key, scenario.version) == (NETWORK_SCENARIO, NETWORK_VERSION)
    bmc_pilot = (scenario.scenario_key, scenario.version) == (BMC_SCENARIO, BMC_VERSION)
    if scenario.scenario_key in CORPUS_SCENARIOS and (scenario.version == "1.0" or network_pilot or bmc_pilot or guided):
        result = {code: (label, {**rule, "repeatable": code != "REPLACE_MEMORY"}) for code, (label, rule) in result.items()}
        if scenario.scenario_key in {"synthetic-ops-major", "synthetic-ops-recovery"} and asset != "incident":
            result.update(corpus_options({**host.state, "asset_kind": "incident"}))
        readings = scenario.config.get("bmc_readings", {}).get(str(host.scenario_host_id)) if bmc_pilot else None
        bmc_host = db.get(ScenarioHost, host.scenario_host_id) if asset == "bmc" and not readings else None
        result.update(corpus_options(host.state, host_key=bmc_host.host_key if bmc_host else None))
        if network_pilot and "network_observations" in host.state:
            result.update(network_options(host.state))
        if readings:
            result.update(bmc_options(readings))
    return result


def catalog_diagnosis(action_code: str, state: dict) -> dict:
    # These are the diagnostic targets of the original scenario catalog.
    asset = state.get("asset_kind")
    code = state.get("error_code")
    healthy = state.get("health") == "healthy" and code is None
    if action_code == "CHECK_SERVER_STATUS":
        return diagnosis(None)
    if asset == "memory" and action_code in {"CHECK_MEMORY", "RUN_BMC_DIAGNOSTICS", "RERUN_DIAGNOSTICS"}:
        return diagnosis(code, "MEM_ECC_ERROR", normal=healthy)
    if asset == "storage" and action_code in {"CHECK_STORAGE", "RUN_BMC_DIAGNOSTICS", "RERUN_DIAGNOSTICS"}:
        return diagnosis(code, "STORAGE_LATENCY", normal=healthy)
    if action_code in {"RUN_BMC_DIAGNOSTICS", "RERUN_DIAGNOSTICS"}:
        return diagnosis(None)
    return {"diagnostic_status": "NOT_APPLICABLE"}


def blocking_reason(state: dict, rule: dict) -> str | None:
    if any(state.get(field) != value for field, value in rule.get("requires", {}).items()):
        return rule["blocked"]
    return None


def receipt(event: TicketEvent) -> dict:
    kind, status = {ACTION: ("ACTION", "COMPLETED"), MEMO: ("NOTE", "RECORDED"),
                    REJECTED: ("REJECTION", "REJECTED")}[event.event_type]
    return {
        "action_id": event.id, "action_code": event.details["action_code"], "kind": kind, "status": status,
        "actor_id": event.actor_id, "occurred_at": event.created_at, "event_sequence": event.event_sequence,
        "ticket_version": event.ticket_version, "note": event.details["note"], "result": event.details["result"],
    }


@router.get("/tickets/{ticket_id}/actions")
def actions(ticket_id: UUID, db: Database, run: OwnedRun) -> dict:
    ticket = ticket_by_id(db, ticket_id, run_id=run.id)
    host = run_host(db, ticket)
    events = db.scalars(select(TicketEvent).where(
        TicketEvent.simulation_run_id == run.id, TicketEvent.ticket_id == ticket.id,
        TicketEvent.event_type.in_((ACTION, MEMO, REJECTED)),
    ).order_by(TicketEvent.event_sequence)).all()
    editable = run.status == "ACTIVE" and ticket.archived_at is None
    completed = {event.details["action_code"] for event in events if event.event_type == ACTION}
    catalog = []
    post = post_recovery.for_ticket(db, ticket, host)
    if post:
        defaults = {"VERIFY_WORK_APPROVAL": {"approval_id": post_recovery.APPROVAL_ID},
                    "VERIFY_TARGET_ASSET": post.target}
        slots = [entry["slot"] for entry in post.profile["memory"]["slots"]]
        for code, (label, group) in post_recovery.ACTIONS.items():
            reason = post_state_change_block(ticket, code) or post.blocked(code, {})
            catalog.append({"action_code": code, "label": label, "group": group,
                            "parameters": defaults.get(code, {}),
                            "input_fields": post_recovery.FIELDS.get(code, {}),
                            **({"input_options": {"slot": slots}} if "slot" in post_recovery.FIELDS.get(code, {}) else {}),
                            "available": editable and reason is None, "blocked_reason": reason.message if reason else None,
                            "repeatable": True, "requires_note": False})
    previous_ticket = post_recovery.is_previous_ticket(db, ticket)
    if previous_ticket:
        catalog.append({"action_code": post_recovery.CONFIRM_PREVIOUS, "label": "이전 근무조 완료 기록 확인",
                        "parameters": {}, "available": editable and post_recovery.CONFIRM_PREVIOUS not in completed,
                        "blocked_reason": None, "repeatable": False, "requires_note": False})
    for code, (label, rule) in ({} if previous_ticket else rules(db, ticket, host)).items():
        reason = ("이미 수행한 조치입니다." if rule.get("once") and code in completed else blocking_reason(host.state, rule))
        catalog.append({"action_code": code, "label": label, "parameters": rule.get("parameter", {}),
                        "available": editable and reason is None,
                        "blocked_reason": reason, "repeatable": rule.get("repeatable", False),
                        "requires_note": rule.get("requires_note", False)})
    return {"items": operations(db, ticket)["work"], "catalog": catalog, "activity": [receipt(event) for event in events]}


def rejected_error(event: TicketEvent) -> ApiError:
    return ApiError(409, "ACTION_PRECONDITION_FAILED", event.details["result"]["message"], {
        "reason_code": event.details["reason_code"], "action_id": str(event.id),
        "ticket_version": event.ticket_version,
    })


@router.post("/tickets/{ticket_id}/actions", status_code=201)
def perform(ticket_id: UUID, body: ActionInput, key: StartKey, response: Response,
            db: Database, run: WritableRun) -> dict:
    ticket = ticket_by_id(db, ticket_id, lock=True, run_id=run.id)
    payload = json.dumps([str(ticket.id), body.model_dump()], sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    previous = db.scalar(select(TicketEvent).where(
        TicketEvent.simulation_run_id == run.id, TicketEvent.action_request_key == key,
    ))
    if previous is not None:
        if previous.action_request_digest != digest:
            raise ApiError(409, "IDEMPOTENCY_KEY_REUSED", "같은 키에 다른 조치 요청을 사용할 수 없습니다.")
        if previous.event_type == REJECTED:
            raise rejected_error(previous)
        response.status_code = 200
        return receipt(previous)

    ensure_editable(ticket, body.expected_version if body.expected_version is not None else ticket.version)
    parameters = body.parameters
    if post_recovery.is_previous_ticket(db, ticket):
        if body.action_code != post_recovery.CONFIRM_PREVIOUS or parameters or body.note:
            raise ApiError(422, "ACTION_NOT_AVAILABLE", "이전 근무조 티켓은 완료 기록 확인만 지원합니다.")
        already_seen = db.scalar(select(TicketEvent.id).where(
            TicketEvent.ticket_id == ticket.id, TicketEvent.event_type == ACTION,
            TicketEvent.details["action_code"].astext == post_recovery.CONFIRM_PREVIOUS,
        ))
        if already_seen:
            raise ApiError(409, "ACTION_ALREADY_PERFORMED", "이전 근무조 완료 기록을 이미 확인했습니다.")
        event_type = ACTION
        result = {"outcome": "PREVIOUS_STATUS_CONFIRMED", "status": ticket.status,
                  "message": "이전 근무조의 완료 및 검증 기록을 확인했습니다."}
    elif body.action_code == "CUSTOM_NOTE":
        if not body.note or parameters:
            raise ApiError(422, "INVALID_ACTION_PARAMETERS", "자유 메모 내용만 입력하세요.")
        event_type, result = MEMO, None
    else:
        host = run_host(db, ticket)
        post = post_recovery.for_ticket(db, ticket, host)
        if post and (body.action_code in post_recovery.ACTIONS or body.action_code in post_recovery.ACTION_ALIASES):
            if not post_recovery.valid_parameters(body.action_code, parameters):
                raise ApiError(422, "INVALID_ACTION_PARAMETERS", "조치 입력 항목과 형식을 확인하세요.")
            if denial := post_state_change_block(ticket, body.action_code):
                raise ApiError(409, denial.code, denial.message)
            plan = post.apply(body.action_code, parameters)
            if isinstance(plan, post_recovery.Denial):
                if not plan.educational:
                    raise ApiError(409, plan.code, plan.message)
                event = save_training_action(db, ticket, run.user_id, REJECTED, {
                    "action_code": body.action_code, "reason_code": plan.code, "state_changed": False,
                    "scope": {"host_key": post.host.host_key, "ticket_key": post.ticket_key},
                    EVALUATION_AUDIT: {"parameters": parameters,
                                       "physical_session_id": (post.state["physical_session"] or {}).get("id")},
                    "note": None, "result": {"message": plan.message},
                }, key, digest)
                # The rejection is durable before the HTTP error is raised.
                raise rejected_error(event)
            changes, result = plan
            if changes:
                host.state = {**host.state, post_recovery.RUNTIME: {**post.state, **changes}}
            audit = {field: result.pop(field) for field in (
                "physical_session_id", "physical_context", "compatibility_context", "boot_context",
            ) if field in result}
            return receipt(save_training_action(db, ticket, run.user_id, ACTION, {
                "action_code": body.action_code, "parameters": parameters, "note": body.note, "result": result,
                **({EVALUATION_AUDIT: audit} if audit else {}),
            }, key, digest))

        entry = rules(db, ticket, host).get(body.action_code)
        if entry is None:
            raise ApiError(422, "ACTION_NOT_AVAILABLE", "이 호스트의 시나리오 조치를 선택하세요.")
        _, rule = entry
        if parameters != rule.get("parameter", {}):
            raise ApiError(422, "INVALID_ACTION_PARAMETERS", "카탈로그의 조치 매개변수를 확인하세요.")
        if rule.get("requires_note") and not body.note:
            raise ApiError(422, "ACTION_NOTE_REQUIRED", "확인한 사실이나 인계할 위험을 입력하세요.")
        if rule.get("once") and db.scalar(select(TicketEvent.id).where(
            TicketEvent.ticket_id == ticket.id, TicketEvent.event_type == ACTION,
            TicketEvent.details["action_code"].astext == body.action_code,
        ).limit(1)) is not None:
            raise ApiError(409, "ACTION_ALREADY_PERFORMED", "이미 수행한 조치입니다.")
        if reason := blocking_reason(host.state, rule):
            raise ApiError(409, "ACTION_PRECONDITION_FAILED", reason)
        if changes := rule.get("set"):
            host.state = {**host.state, **changes}
        event_type = ACTION
        result = {"error_code": None, "health": host.state.get("health"), "message": rule["message"]}
        if "diagnostic_status" not in rule:
            result.update(catalog_diagnosis(body.action_code, host.state))
        result.update({field: rule[field] for field in ("diagnostic_status", "error_code", "outcome", "observations", "unconfirmed")
                       if field in rule})

    return receipt(save_training_action(db, ticket, run.user_id, event_type, {
        "action_code": body.action_code, "parameters": parameters, "note": body.note, "result": result,
    }, key, digest))


@router.get("/events")
def timeline(db: Database, run: OwnedRun, after_sequence: Annotated[int, Query(ge=0)] = 0,
             limit: Annotated[int, Query(ge=1, le=100)] = 50) -> dict:
    events = list(db.scalars(select(TicketEvent).where(
        TicketEvent.simulation_run_id == run.id, TicketEvent.event_sequence > after_sequence,
    ).order_by(TicketEvent.event_sequence).limit(limit + 1)))
    page = [{"id": event.id, "ticket_id": event.ticket_id, "event_type": event.event_type,
             "event_sequence": event.event_sequence, "occurred_at": event.created_at, "actor_id": event.actor_id,
             "payload": public_event_details(event.details)} for event in events]
    learning = db.execute(select(LearningEvent, Ticket).join(Ticket, Ticket.id == LearningEvent.ticket_id).where(
        LearningEvent.simulation_run_id == run.id, Ticket.simulation_run_id == run.id,
        LearningEvent.event_sequence > after_sequence,
    ).order_by(LearningEvent.event_sequence).limit(limit + 1)).all()
    page += [{"id": item.id, "ticket_id": item.ticket_id, "event_type": "learning_evidence",
              "event_sequence": item.event_sequence, "occurred_at": item.occurred_at, "actor_id": item.actor_id,
              "payload": {"kind": item.kind, "activity": item.activity, "source_id": item.source_id}
              if learning_source(db, ticket, item.kind, item.source_id) else None}
             for item, ticket in learning]
    page.sort(key=lambda item: item["event_sequence"])
    return {"items": [item for item in page[:limit] if item["payload"] is not None],
            "next_after_sequence": page[limit - 1]["event_sequence"] if len(page) > limit else None}
