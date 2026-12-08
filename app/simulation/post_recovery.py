"""Safety, memory work and power rules for the synthetic POST recovery exercise."""
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import Ticket
from app.simulation.models import Scenario, ScenarioHost, ScenarioTicketTemplate, SimulationRunHost
from app.simulation.post_evidence import (
    BMC_OBSERVATIONS, INVENTORY, POST, SEL, VERIFY_HARDWARE, VERIFY_OS, VERIFY_POST,
    first_inventory, observation, os_observation, reading, relevant_errors, specs, start_boot,
)

SCENARIO = ("demo-post-recovery", "1.0")
HOST_KEY = "compute-r03-s12"
TICKET_KEY = "INC-BOOT-001"
NETWORK_TICKET = "INC-NET-002"
PREVIOUS_TICKET = "INC-MEM-003"
CONFIRM_PREVIOUS = "CONFIRM_PREVIOUS_STATUS"
RULE_VERSION = "post-recovery-1.0"
APPROVAL_ID = "APR-POST-001"
RUNTIME = "post_recovery"
FEEDS = ("A", "B")

INSPECTION_SCOPE = "DIMM 점검"
RESEAT_SCOPE = "재장착"
REPLACEMENT_SCOPE = "조건부 승인 부품 교체"
APPROVED_SCOPES = frozenset({INSPECTION_SCOPE, RESEAT_SCOPE, REPLACEMENT_SCOPE})
PUBLIC_FIELDS = (
    "synthetic", "site", "region", "cluster", "asset", "rack", "asset_kind", "server_profile",
    "health", "profile", "service_rotation", "service_address", "service_gateway", "bmc_address", "bmc_gateway",
    "console", "os_reachable",
)


def is_post_recovery(scenario: Scenario) -> bool:
    return (scenario.scenario_key, scenario.version) == SCENARIO


def is_previous_ticket(db: Session, ticket: Ticket) -> bool:
    if ticket.simulation_run_id is None or ticket.scenario_ticket_template_id is None:
        return False
    template = db.get(ScenarioTicketTemplate, ticket.scenario_ticket_template_id)
    return template.template_key == PREVIOUS_TICKET and is_post_recovery(db.get(Scenario, ticket.scenario_id))


def for_ticket(db: Session, ticket: Ticket, run_host: SimulationRunHost | None = None) -> "PostRecovery | None":
    if ticket.simulation_run_id is None or ticket.scenario_ticket_template_id is None:
        return None
    scenario = db.get(Scenario, ticket.scenario_id)
    if not is_post_recovery(scenario):
        return None
    template = db.get(ScenarioTicketTemplate, ticket.scenario_ticket_template_id)
    host = db.get(ScenarioHost, ticket.scenario_host_id)
    if template.template_key != TICKET_KEY or host.host_key != HOST_KEY:
        return None
    if run_host is None:
        run_host = db.get(SimulationRunHost, (ticket.simulation_run_id, host.id))
    return PostRecovery(scenario, host, template.template_key, run_host.state)


def initial_runtime(initial: dict) -> dict:
    return {
        "system_power": initial["system_power"],
        "psu_inputs": {feed: "CONNECTED" for feed in FEEDS},
        "approval": None,
        "target": None,
        "service_impact": None,
        "physical_session": None,
        "power_generation": 0,
    }


def clone_host_state(scenario: Scenario, host: ScenarioHost) -> dict:
    state = deepcopy(host.initial_state)
    if is_post_recovery(scenario) and host.host_key == HOST_KEY:
        runtime = initial_runtime(host.initial_state)
        runtime["hardware"] = initial_hardware(scenario, host, runtime["power_generation"])
        state[RUNTIME] = runtime
    return state


def current_runtime(host: ScenarioHost, state: dict) -> dict:
    # Phase 3-1 QA clones have the initial snapshot but no Phase 3-2 state.
    runtime = state.get(RUNTIME)
    return initial_runtime(host.initial_state) if runtime is None else runtime


def initial_hardware(scenario: Scenario, host: ScenarioHost, generation: int) -> dict:
    truth = scenario.config["post_recovery_truth"]
    profile = host.initial_state["profile"]
    installed = dict(truth["installed_module_ids"])
    parts = {}
    for position in profile["memory"]["slots"]:
        slot = position["slot"]
        cached, current = truth["cached_module_ids"][slot], installed[slot]
        parts[cached] = {**specs(position), "status": "REMOVED"}
        parts[current] = {**specs(position), "status": "INSTALLED"}
    for spare in truth["spare_dimms"]:
        parts[spare["id"]] = {**specs(spare), "status": "AVAILABLE" if spare["available"] else "UNAVAILABLE"}
    hardware = {
        "installed": installed, "parts": parts, "revision": 0, "work_revision": 0,
        "inspections": {}, "reseats": {}, "replacement_history": [], "compatibility": None, "boots": [],
        "first_inventory": first_inventory(profile, truth, parts),
    }
    # Phase 3-2 rounds may already have cycled power, but could not change the DIMM configuration.
    for power_generation in range(generation + 1):
        hardware["boots"].append(start_boot(hardware, power_generation, profile, truth))
    return hardware


def bmc_available(host: ScenarioHost, runtime: dict) -> bool:
    return host.initial_state["bmc_reachable"] and any(runtime["psu_inputs"][feed] == "CONNECTED" for feed in FEEDS)


def public_host_state(host: ScenarioHost, state: dict) -> dict:
    public = {field: host.initial_state[field] for field in PUBLIC_FIELDS if field in host.initial_state}
    if host.host_key == HOST_KEY:
        runtime = current_runtime(host, state)
        power = runtime["system_power"]
        public.update(system_power=power, psu_inputs={feed: runtime["psu_inputs"][feed] for feed in FEEDS},
                      bmc_reachable=bmc_available(host, runtime), service_rotation=state.get("service_rotation"))
        if power == "OFF" or runtime["power_generation"]:
            public.update(console=None, os_reachable=False if power == "OFF" else None)
    return public


@dataclass(frozen=True)
class Denial:
    code: str
    message: str
    educational: bool = True


ACTIONS = {
    "CHECK_BMC_STATUS": ("BMC 상태 조회", "장애 진단"),
    POST: ("POST 로그 조회", "장애 진단"),
    SEL: ("BMC SEL 조회", "장애 진단"),
    INVENTORY: ("하드웨어 인벤토리 조회", "장애 진단"),
    "VERIFY_WORK_APPROVAL": ("작업 승인 확인", "작업 준비 및 안전"),
    "VERIFY_TARGET_ASSET": ("대상 장비 확인", "작업 준비 및 안전"),
    "VERIFY_SERVICE_IMPACT": ("서비스 영향 확인", "작업 준비 및 안전"),
    "VERIFY_RESIDUAL_POWER": ("잔류 전력 확인", "작업 준비 및 안전"),
    "VERIFY_ESD": ("ESD 보호 확인", "작업 준비 및 안전"),
    "POWER_OFF": ("시스템 전원 종료", "전원 제어"),
    "ISOLATE_POWER": ("PSU A/B 전원 격리", "전원 제어"),
    "RESTORE_POWER": ("PSU A/B 전원 복원", "전원 제어"),
    "POWER_ON": ("시스템 전원 인가", "전원 제어"),
    "INSPECT_DIMM": ("DIMM 슬롯 점검", "물리 작업"),
    "RESEAT_DIMM": ("DIMM 재장착", "물리 작업"),
    "LIST_SPARE_DIMMS": ("예비 DIMM 조회", "예비 부품"),
    "VERIFY_DIMM_COMPATIBILITY": ("DIMM 호환성 확인", "예비 부품"),
    "REPLACE_DIMM": ("DIMM 교체", "물리 작업"),
    VERIFY_OS: ("OS 통합 검증", "정상화 검증"),
}

# The UI uses the individual BMC observations for the same verification.
ACTION_ALIASES = {VERIFY_POST: (POST,), VERIFY_HARDWARE: (INVENTORY, SEL)}

FIELDS = {
    "VERIFY_WORK_APPROVAL": {"approval_id": "가상 승인 ID"},
    "VERIFY_TARGET_ASSET": {"host_key": "호스트명", "asset": "자산 ID"},
    "INSPECT_DIMM": {"slot": "DIMM 슬롯"},
    "RESEAT_DIMM": {"slot": "DIMM 슬롯"},
    "VERIFY_DIMM_COMPATIBILITY": {"slot": "DIMM 슬롯", "spare_id": "예비 DIMM"},
    "REPLACE_DIMM": {"slot": "DIMM 슬롯", "spare_id": "예비 DIMM"},
}
MESSAGES = {
    "VERIFY_WORK_APPROVAL": "가상 작업 승인과 작업 범위를 확인했습니다.",
    "VERIFY_TARGET_ASSET": "호스트와 자산 ID가 일치합니다.",
    "VERIFY_SERVICE_IMPACT": "대상 호스트의 운영 제외와 대체 호스트 가동을 확인했습니다.",
    "POWER_OFF": "가상 시스템 전원을 종료했습니다. PSU A/B 입력은 연결되어 있습니다.",
    "ISOLATE_POWER": "PSU A/B 입력을 격리하고 물리 작업 세션을 시작했습니다.",
    "VERIFY_RESIDUAL_POWER": "현재 세션에서 가상 잔류 전력 안전 확인을 완료했습니다.",
    "VERIFY_ESD": "현재 세션에서 가상 ESD 보호 확인을 완료했습니다.",
    "RESTORE_POWER": "PSU A/B 입력을 연결하고 물리 작업 세션을 종료했습니다.",
    "POWER_ON": "가상 시스템에 전원을 인가했습니다. 부팅 결과는 확인 대기 상태입니다.",
    "CHECK_BMC_STATUS": "가상 BMC에 접속해 현재 전원 상태를 확인했습니다.",
    "INSPECT_DIMM": "선택한 가상 DIMM 슬롯의 물리 점검을 기록했습니다.",
    "RESEAT_DIMM": "DIMM을 재장착하고 장착 및 원상 복구를 확인했습니다. 장애 해결은 미확인입니다.",
    "REPLACE_DIMM": "DIMM을 교체하고 장착 및 원상 복구를 확인했습니다. 부팅과 정상화 검증은 대기 중입니다.",
    "LIST_SPARE_DIMMS": "현재 실습 회차의 예비 DIMM을 조회했습니다.",
    "VERIFY_DIMM_COMPATIBILITY": "선택한 슬롯과 예비 DIMM의 호환성을 확인했습니다.",
    POST: "가상 POST 콘솔 로그를 조회했습니다.",
    SEL: "가상 BMC SEL을 조회했습니다.",
    INVENTORY: "가상 BMC 하드웨어 인벤토리를 조회했습니다.",
    VERIFY_POST: "현재 부팅의 가상 POST 콘솔 로그를 조회했습니다.",
    VERIFY_HARDWARE: "가상 하드웨어 인벤토리와 BMC SEL을 함께 조회했습니다.",
    VERIFY_OS: "가상 OS 기동 및 접속을 확인했습니다.",
}


def valid_parameters(code: str, parameters: dict[str, str]) -> bool:
    return parameters.keys() == FIELDS.get(code, {}).keys() and all(
        re.fullmatch(r"[A-Za-z0-9-]{1,64}", value) for value in parameters.values()
    )


def already_confirmed() -> Denial:
    return Denial("ACTION_ALREADY_PERFORMED", "현재 조건에서 이미 수행한 조치입니다.", educational=False)


class PostRecovery:
    """Plans checks with trusted scenario data and a single locked run host."""

    def __init__(self, scenario: Scenario, host: ScenarioHost, ticket_key: str, state: dict):
        self.scenario = scenario
        self.host = host
        self.ticket_key = ticket_key
        self.state = current_runtime(host, state)
        self.service_rotation = state.get("service_rotation")
        self.profile = host.initial_state["profile"]
        self.truth = scenario.config["post_recovery_truth"]
        self.hardware = self.state.get("hardware")
        if self.hardware is None:
            self.hardware = initial_hardware(scenario, host, self.state["power_generation"])

    @property
    def target(self) -> dict:
        return {"host_key": self.host.host_key, "asset": self.host.initial_state["asset"]}

    def approval(self) -> dict | None:
        approval = self.scenario.config.get("work_approval", {})
        if not (
            approval.get("id") == APPROVAL_ID and approval.get("ticket_key") == self.ticket_key
            and all(approval.get(key) == value for key, value in self.target.items())
            and approval.get("synthetic") is True and approval.get("granted_at")
        ):
            return None
        scopes = frozenset(approval.get("scope", ()))
        granted_at = datetime.fromisoformat(approval["granted_at"])
        if not (scopes and scopes <= APPROVED_SCOPES and granted_at.tzinfo
                and granted_at <= self.scenario.virtual_start_at):
            return None
        return {**self.target, "ticket_key": self.ticket_key, "id": APPROVAL_ID, "scope": sorted(scopes),
                "granted_at": approval["granted_at"]}

    @property
    def service_isolated(self) -> bool:
        # The Phase 3-1 target is OOS with traffic handled by a substitute in its incoming report.
        return self.service_rotation == "OOS"

    @property
    def isolated(self) -> bool:
        return self.state["psu_inputs"] == {"A": "ISOLATED", "B": "ISOLATED"}

    def preparation_block(self, scope: str | None = None) -> Denial | None:
        approval = self.approval()
        if approval is None or approval != self.state["approval"] or (scope and scope not in approval["scope"]):
            return Denial("WORK_APPROVAL_REQUIRED", "현재 대상과 작업 범위에 유효한 작업 승인을 확인하세요.")
        if self.state["target"] != self.target:
            return Denial("TARGET_ASSET_REQUIRED", "호스트와 자산 ID를 대조해 대상 장비를 확인하세요.")
        if not self.service_isolated or self.state["service_impact"] != self.target:
            return Denial("SERVICE_IMPACT_REQUIRED", "운영 제외 및 대체 서비스 영향을 먼저 확인하세요.")
        return None

    def isolation_block(self) -> Denial | None:
        if self.state["system_power"] != "OFF":
            return Denial("SYSTEM_POWER_OFF_REQUIRED", "가상 시스템 전원을 먼저 종료하세요.")
        if not self.isolated or not self.state["physical_session"]:
            return Denial("POWER_ISOLATION_REQUIRED", "PSU A/B 입력을 모두 격리해 현재 물리 작업 세션을 시작하세요. 전원 복원 전의 잔류 전력 및 ESD 확인은 사용할 수 없습니다.")
        return None

    def physical_work_block(self, scope: str, *, installed_part_id: str | None = None) -> Denial | None:
        """Check common safety and the prospective reseat limit using a server-resolved part ID."""
        if denial := self.preparation_block(scope) or self.isolation_block():
            return denial
        session = self.state["physical_session"]
        if session.get("residual_verified_session") != session["id"]:
            return Denial("RESIDUAL_POWER_REQUIRED", "현재 물리 작업 세션의 잔류 전력을 확인하세요.")
        if session.get("esd_verified_session") != session["id"]:
            return Denial("ESD_REQUIRED", "현재 물리 작업 세션의 ESD 보호를 확인하세요.")
        if scope == RESEAT_SCOPE:
            if not installed_part_id:
                return Denial("DIMM_TARGET_REQUIRED", "점검한 슬롯에서 현재 장착된 모듈을 확인하세요.")
            if installed_part_id in self.state.get("reseated_module_ids", ()):
                return already_confirmed()
        return None

    def slot(self, name: str) -> dict | None:
        return next((slot for slot in self.profile["memory"]["slots"] if slot["slot"] == name), None)

    def paired_slot(self, position: dict) -> dict:
        return next(slot for slot in self.profile["memory"]["slots"]
                    if slot["channel"] == position["channel"] and slot["slot"] != position["slot"])

    def module(self, position: dict) -> dict:
        part_id = self.hardware["installed"][position["slot"]]
        return {**{key: position[key] for key in ("slot", "cpu", "channel")},
                "part_id": part_id, **specs(self.hardware["parts"][part_id])}

    def spare(self, part_id: str) -> dict | None:
        if not any(part["id"] == part_id for part in self.truth["spare_dimms"]):
            return None
        return {"part_id": part_id, **specs(self.hardware["parts"][part_id]),
                "available": self.hardware["parts"][part_id]["status"] == "AVAILABLE"}

    def compatibility(self, position: dict, part_id: str) -> dict:
        memory = self.profile["memory"]
        peer = self.paired_slot(position)
        peer_spec = specs(self.module(peer))
        candidate = self.spare(part_id)
        approved = candidate is not None and part_id in self.truth["approved_spare_ids"]
        aliases = memory["timing_aliases"]
        differences = []
        if candidate:
            differences = [
                field for field in memory["channel_match"]
                if (aliases.get(candidate[field], candidate[field]) != aliases.get(peer_spec[field], peer_spec[field])
                    if field == "timing" else candidate[field] != peer_spec[field])
            ]
        return {"slot": position["slot"], "peer": {"slot": peer["slot"], **peer_spec}, "candidate": candidate,
                "approved": approved, "available": bool(candidate and candidate["available"]),
                "differences": differences, "compatible": bool(approved and candidate["available"] and not differences)}

    def current_boot(self) -> dict | None:
        boot = self.hardware["boots"][-1]
        if (boot["revision"] == self.hardware["revision"] and boot["work_revision"] == self.hardware["work_revision"]
                and boot["power_generation"] == self.state["power_generation"]):
            return boot
        return None

    def online_boot(self) -> dict | None:
        return self.current_boot() if self.state["system_power"] == "ON" else None

    def observed_spd_failure(self, boot: dict | None) -> bool:
        return bool(boot and POST in boot["evidence"] and SEL in boot["evidence"] and boot["post_status"] == "FAIL"
                    and any(event["sensor"].startswith("Memory/") for event in relevant_errors(boot["sel_logs"])))

    def compatibility_key(self, slot: str, part_id: str) -> dict:
        return {"host_key": self.host.host_key, "slot": slot, "part_id": part_id,
                "revision": self.hardware["revision"], "work_revision": self.hardware["work_revision"]}

    def memory_work_block(self, code: str, parameters: dict[str, str]) -> Denial | None:
        slot_name = parameters.get("slot")
        current_part = self.hardware["installed"].get(slot_name)
        scope = RESEAT_SCOPE if code == "RESEAT_DIMM" else REPLACEMENT_SCOPE
        denial = self.physical_work_block(scope, installed_part_id=current_part)
        if not slot_name:
            # The catalog reports safety and approval before a slot is selected.
            return None if denial and denial.code == "DIMM_TARGET_REQUIRED" else denial
        if denial:
            return denial
        if self.state["physical_session"]["restoration_pending"]:
            return Denial("RESTORATION_REQUIRED", "이전 물리 작업의 종료와 원상 복구가 필요합니다.")
        position = self.slot(slot_name)
        if not position or not current_part:
            return Denial("DIMM_SLOT_NOT_FOUND", "현재 모듈이 장착된 슬롯을 선택하세요.")
        boot = self.current_boot()
        comparison = None
        if code == "RESEAT_DIMM":
            if not self.observed_spd_failure(boot):
                return Denial("DIAGNOSTIC_EVIDENCE_REQUIRED", "현재 부팅의 POST 및 SEL 진단 근거가 필요합니다.")
        else:
            part_id = parameters["spare_id"]
            comparison = self.compatibility(position, part_id)
            if not comparison["available"]:
                return Denial("SPARE_UNAVAILABLE", "현재 실습 회차에서 사용할 수 있는 예비 DIMM을 선택하세요.")
            if not self.hardware["reseats"] or not self.observed_spd_failure(boot):
                return Denial("RESEAT_EVIDENCE_REQUIRED", "재장착 이후 부팅의 POST 및 SEL에서 장애 지속을 확인하세요.")
        approved_slots = self.scenario.config["work_approval"].get("slots", [self.truth["fault"]["slot"]])
        if slot_name not in approved_slots:
            return Denial("DIMM_SLOT_NOT_APPROVED", "선택한 슬롯은 현재 물리 변경 승인 범위에 포함되지 않습니다.")

        inspection = self.hardware["inspections"].get(slot_name)
        if not inspection or (inspection["part_id"], inspection["revision"]) != (current_part, self.hardware["revision"]):
            return Denial("DIMM_INSPECTION_REQUIRED", "현재 구성에서 선택한 슬롯의 물리 점검 기록이 필요합니다.")
        if code == "RESEAT_DIMM":
            return None

        reseat = self.hardware["reseats"].get(current_part)
        if not (reseat and reseat["slot"] == slot_name and reseat["revision"] == boot["revision"]
                and boot["power_generation"] > reseat["power_generation"]
                and any(event["sensor"] == f"Memory/{slot_name}" for event in relevant_errors(boot["sel_logs"]))):
            return Denial("RESEAT_EVIDENCE_REQUIRED", "재장착 이후 부팅의 POST 및 SEL에서 해당 슬롯의 장애 지속을 확인하세요.")
        if not comparison["compatible"]:
            return Denial("SPARE_INCOMPATIBLE", "선택한 예비 DIMM은 승인 및 사양 기준을 충족하지 않습니다. 같은 채널의 용량, 정격 속도, Rank, 타이밍 프로파일과 승인 부품 기준을 비교하세요.")
        required = {**self.compatibility_key(slot_name, part_id), "compatible": True}
        if self.hardware["compatibility"] != required:
            return Denial("COMPATIBILITY_CHECK_REQUIRED", "현재 구성의 선택한 슬롯과 예비 DIMM에 대해 호환성을 확인하세요.")
        return None

    def physical_context(self, scope: str) -> dict:
        session = self.state["physical_session"] or {}
        session_id = session.get("id")
        approval = self.approval()
        return {
            "session_id": session_id,
            "approval_id": approval["id"] if approval and approval == self.state["approval"]
            and scope in approval["scope"] else None,
            "target_confirmed": self.state["target"] == self.target,
            "service_impact_confirmed": self.service_isolated and self.state["service_impact"] == self.target,
            "system_power": self.state["system_power"],
            "psu_inputs": self.state["psu_inputs"],
            "residual_confirmed": bool(session_id and session.get("residual_verified_session") == session_id),
            "esd_confirmed": bool(session_id and session.get("esd_verified_session") == session_id),
            "power_generation": self.state["power_generation"],
            "revision": self.hardware["revision"],
            "work_revision": self.hardware["work_revision"],
        }

    def memory_work(self, code: str, position: dict, spare_id: str | None) -> tuple[dict, dict]:
        hardware = self.hardware
        module = self.module(position)
        slot, old_part = module["slot"], module["part_id"]
        receipt = {"slot": slot, "cpu": module["cpu"], "channel": module["channel"], "removed_part_id": old_part,
                   "installed": module, "safety": "PASS", "installation": "COMPLETED", "retention": "PASS",
                   "restoration": "COMPLETED", "execution": "SUCCESS", "verification": "PENDING",
                   "recovery": "NOT_VERIFIED"}
        changes = {"physical_session": {**self.state["physical_session"], "restoration_pending": False}}
        updated = {**hardware, "work_revision": hardware["work_revision"] + 1, "compatibility": None}
        if code == "RESEAT_DIMM":
            updated["reseats"] = {**hardware["reseats"], old_part: {
                "slot": slot, "power_generation": self.state["power_generation"], "revision": hardware["revision"],
            }}
            changes["reseated_module_ids"] = [*self.state.get("reseated_module_ids", ()), old_part]
        else:
            updated["revision"] = hardware["revision"] + 1
            updated["installed"] = {**hardware["installed"], slot: spare_id}
            parts = hardware["parts"]
            updated["parts"] = {**parts, old_part: {**parts[old_part], "status": "REMOVED"},
                                spare_id: {**parts[spare_id], "status": "INSTALLED"}}
            receipt.update(installed={**module, **specs(parts[spare_id]), "part_id": spare_id}, compatibility="PASS",
                           approved=True, previous_revision=hardware["revision"], revision=updated["revision"])
            updated["replacement_history"] = [*hardware["replacement_history"], receipt]
        return {**changes, "hardware": updated}, receipt

    def blocked(self, code: str, parameters: dict[str, str]) -> Denial | None:
        if code == VERIFY_OS:
            return None
        if code == "CHECK_BMC_STATUS" or code in BMC_OBSERVATIONS or code in ACTION_ALIASES:
            if not bmc_available(self.host, self.state):
                return Denial("BMC_UNREACHABLE", "현재 입력 전원 상태에서 신규 BMC 조회를 할 수 없습니다.")
            return None
        if code == "VERIFY_WORK_APPROVAL":
            approval = self.approval()
            if approval is None or parameters.get("approval_id", APPROVAL_ID) != APPROVAL_ID:
                return Denial("WORK_APPROVAL_SCOPE_MISMATCH", "유효한 가상 승인 ID와 티켓·호스트·자산·범위를 확인하세요.")
            return already_confirmed() if self.state["approval"] == approval else None
        if code == "VERIFY_TARGET_ASSET":
            if parameters and parameters != self.target:
                return Denial("TARGET_ASSET_MISMATCH", "입력한 호스트와 자산 ID가 티켓 대상과 일치하지 않습니다.")
            return already_confirmed() if self.state["target"] == self.target else None
        if code == "VERIFY_SERVICE_IMPACT":
            if not self.service_isolated:
                return Denial("SERVICE_NOT_ISOLATED", "대상 호스트의 운영 제외 및 대체 서비스 확인이 필요합니다.")
            return already_confirmed() if self.state["service_impact"] == self.target else None
        if code == "INSPECT_DIMM":
            if denial := self.physical_work_block(INSPECTION_SCOPE):
                return denial
            if "slot" in parameters and self.slot(parameters["slot"]) is None:
                return Denial("DIMM_SLOT_NOT_FOUND", "장비의 슬롯 표기와 일치하는 대상을 선택하세요.")
            return None

        if code in ("RESEAT_DIMM", "REPLACE_DIMM"):
            return self.memory_work_block(code, parameters)
        if code == "LIST_SPARE_DIMMS":
            return None
        if code == "VERIFY_DIMM_COMPATIBILITY":
            if "slot" in parameters and not self.slot(parameters["slot"]):
                return Denial("DIMM_SLOT_NOT_FOUND", "장비의 슬롯 표기와 일치하는 대상을 선택하세요.")
            return None

        if denial := self.preparation_block():
            return denial
        power, session = self.state["system_power"], self.state["physical_session"]
        if code == "POWER_OFF":
            return already_confirmed() if power == "OFF" else None
        if code == "ISOLATE_POWER":
            if power != "OFF":
                return Denial("SYSTEM_POWER_OFF_REQUIRED", "가상 시스템 전원을 먼저 종료하세요.")
            return already_confirmed() if self.isolated else None
        if code in ("VERIFY_RESIDUAL_POWER", "VERIFY_ESD"):
            if denial := self.isolation_block():
                return denial
            field = "residual_verified_session" if code == "VERIFY_RESIDUAL_POWER" else "esd_verified_session"
            return already_confirmed() if session.get(field) == session["id"] else None
        if code == "RESTORE_POWER":
            if self.state["psu_inputs"] == {"A": "CONNECTED", "B": "CONNECTED"} and session is None:
                return already_confirmed()
            if denial := self.isolation_block():
                return denial
            if session["restoration_pending"]:
                return Denial("RESTORATION_REQUIRED", "물리 작업 종료와 원상 복구를 확인하세요.")
            return None
        if code == "POWER_ON":
            if power == "ON":
                return already_confirmed()
            if session is not None or self.state["psu_inputs"] != {"A": "CONNECTED", "B": "CONNECTED"}:
                return Denial("POWER_RESTORE_REQUIRED", "PSU A/B 입력 전원을 먼저 복원하세요.")
            if not bmc_available(self.host, self.state):
                return Denial("BMC_NOT_READY", "전원 인가 전 BMC 준비 상태를 확인하세요.")
            return None
        raise ValueError(f"Unexpected POST recovery action {code}")

    def apply(self, code: str, parameters: dict[str, str]) -> tuple[dict, dict] | Denial:
        if denial := self.blocked(code, parameters):
            return denial
        changes = {}
        result = {"message": MESSAGES[code], "error_code": None, "diagnostic_status": "NOT_APPLICABLE"}
        session = self.state["physical_session"]
        if code == "VERIFY_WORK_APPROVAL":
            approval = self.approval()
            changes["approval"] = approval
            result["observations"] = [{"label": "가상 승인 ID", "value": approval["id"]},
                                      {"label": "승인 범위", "value": ", ".join(approval["scope"])}]
        elif code == "VERIFY_TARGET_ASSET":
            changes["target"] = self.target
        elif code == "VERIFY_SERVICE_IMPACT":
            changes["service_impact"] = self.target
        elif code == "POWER_OFF":
            changes["system_power"] = "OFF"
        elif code == "ISOLATE_POWER":
            changes.update(
                psu_inputs={"A": "ISOLATED", "B": "ISOLATED"},
                physical_session={"id": str(uuid4()), "restoration_pending": False},
            )
            result["physical_session_id"] = changes["physical_session"]["id"]
        elif code in ("VERIFY_RESIDUAL_POWER", "VERIFY_ESD"):
            field = "residual_verified_session" if code == "VERIFY_RESIDUAL_POWER" else "esd_verified_session"
            changes["physical_session"] = {**session, field: session["id"]}
        elif code == "RESTORE_POWER":
            changes.update(psu_inputs={"A": "CONNECTED", "B": "CONNECTED"}, physical_session=None)
        elif code == "POWER_ON":
            changes.update(system_power="ON", power_generation=self.state["power_generation"] + 1)
            boot = start_boot(self.hardware, changes["power_generation"], self.profile, self.truth)
            changes["hardware"] = {**self.hardware, "boots": [*self.hardware["boots"], boot]}
            result["outcome"] = "BOOT_REQUESTED"
        elif code == "CHECK_BMC_STATUS":
            power = self.state["system_power"]
            boot = self.current_boot() if power == "ON" else None
            boot_status = None
            if boot and (boot["power_generation"] == 0 or POST in boot["evidence"]):
                boot_status = "실패" if boot["post_status"] == "FAIL" else "POST 완료"
            result.update(evidence_id="EV-01", source="BMC_STATUS", diagnostic_status="INCONCLUSIVE", observations=[
                reading("시스템 전원", power),
                *[reading(f"PSU {feed} 입력", self.state["psu_inputs"][feed]) for feed in FEEDS],
                reading("대상", f"{self.target['host_key']} / {self.target['asset']} / {self.host.initial_state['rack']}"),
                reading("보드 및 펌웨어", f"{self.profile['board']} / {self.profile['uefi']} / {self.profile['bmc_firmware']}"),
                reading("장비 모델", self.profile["model"]),
                reading("전원 이중화", "가능" if all(value == "CONNECTED" for value in self.state["psu_inputs"].values())
                        else "사용 불가"),
                reading("BMC 접속", self.host.initial_state["bmc_address"]),
                reading("부팅", "꺼짐" if power == "OFF" else boot_status),
                reading("OS 접속", "불가" if boot_status == "실패" or power == "OFF" else None),
            ])
        elif code in BMC_OBSERVATIONS or code in ACTION_ALIASES or code == VERIFY_OS:
            changes, observed = self.observe(code)
            result.update(observed)
        elif code == "INSPECT_DIMM":
            slot = self.slot(parameters["slot"])
            module = self.module(slot)
            result.update(evidence_id="EV-07", source="PHYSICAL_INSPECTION", diagnostic_status="INCONCLUSIVE",
                          observations=[reading("점검 위치", f"CPU{slot['cpu']} / {slot['channel']} / {slot['slot']}"),
                                        reading("확인한 부품 라벨", module["part_id"]),
                                        reading("외관 및 장착", "라벨 일치, 장착 정상"),
                                        reading("고정 클립", "정상"),
                                        reading("물리적 손상 및 이물질", "없음")],
                          dimms=[module, self.module(self.paired_slot(slot))], unconfirmed=["DIMM 전기적 상태"],
                          physical_context=self.physical_context(INSPECTION_SCOPE))
            checks = {**self.hardware["inspections"], slot["slot"]: {
                "part_id": module["part_id"], "revision": self.hardware["revision"], "session": session["id"],
            }}
            changes["hardware"] = {**self.hardware, "inspections": checks}
        elif code in ("RESEAT_DIMM", "REPLACE_DIMM"):
            changes, receipt = self.memory_work(code, self.slot(parameters["slot"]), parameters.get("spare_id"))
            result.update(evidence_id="EV-07" if code == "RESEAT_DIMM" else "EV-11", source="PHYSICAL_WORK",
                          work_receipt=receipt, boot_session_id=self.hardware["boots"][-1]["id"],
                          physical_context=self.physical_context(RESEAT_SCOPE if code == "RESEAT_DIMM" else REPLACEMENT_SCOPE),
                          unconfirmed=["부팅", "기술적 정상화"],
                          observations=[reading("작업 슬롯", receipt["slot"]),
                                        reading("탈거 부품", receipt["removed_part_id"]),
                                        reading("장착 부품", receipt["installed"]["part_id"]),
                                        reading("가상 물리 작업", "완료")])
        elif code == "LIST_SPARE_DIMMS":
            result.update(evidence_id="EV-10", source="SPARES",
                          dimms=[self.spare(part["id"]) for part in self.truth["spare_dimms"]])
        elif code == "VERIFY_DIMM_COMPATIBILITY":
            slot, part_id = parameters["slot"], parameters["spare_id"]
            comparison = self.compatibility(self.slot(slot), part_id)
            checks = {**self.compatibility_key(slot, part_id), "compatible": comparison["compatible"]}
            changes["hardware"] = {**self.hardware, "compatibility": checks}
            result.update(evidence_id="EV-10", source="DIMM_COMPATIBILITY", compatibility=comparison,
                          compatibility_context=checks,
                          observations=[reading("대상 슬롯", slot),
                                        reading("호환성", "적합" if comparison["compatible"] else "부적합")])
        return changes, result

    def observe(self, code: str) -> tuple[dict, dict]:
        current = self.online_boot()
        if code == VERIFY_OS:
            readings = {VERIFY_OS: os_observation(
                self.host.host_key, current, self.profile, service_address=self.host.initial_state["service_address"],
                components_healthy=self.truth["fault"]["other_components_healthy"],
            )}
        else:
            codes = ACTION_ALIASES.get(code, (code,))
            readings = {item: observation(item, self.hardware, self.profile, current is not None) for item in codes}

        freshness = "CURRENT" if current is not None else "HISTORICAL"
        for item in readings.values():
            item["freshness"] = freshness
            if item.get("boot_session_id") == self.hardware["boots"][-1]["id"]:
                item["boot_context"] = {field: self.hardware["boots"][-1][field]
                                        for field in ("revision", "work_revision", "power_generation")}

        changes = {}
        boot = self.current_boot()
        if boot is not None:
            evidence = {**boot["evidence"], **{
                key: item["evidence_id"] for key, item in readings.items()
                if current is not None or key in (POST, SEL)
            }}
            if evidence != boot["evidence"]:
                changes["hardware"] = {**self.hardware, "boots": [
                    *self.hardware["boots"][:-1], {**boot, "evidence": evidence},
                ]}

        if code != VERIFY_HARDWARE:
            return changes, next(iter(readings.values()))
        inventory_result, sel_result = readings[INVENTORY], readings[SEL]
        diagnostics = {item["diagnostic_status"] for item in readings.values()}
        return changes, {
            **inventory_result, "source": "BMC_HARDWARE_VERIFICATION",
            "logs": sel_result["logs"],
            "observations": [*inventory_result["observations"], *sel_result["observations"]],
            "diagnostic_status": "ISSUE_FOUND" if "ISSUE_FOUND" in diagnostics else inventory_result["diagnostic_status"],
            "component_evidence_ids": {key: item["evidence_id"] for key, item in readings.items()},
        }
