"""Observed evidence and Resolve requirements for the main POST training ticket."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.handover.models import TicketWork
from app.models import Ticket, TicketEvent
from app.simulation.post_evidence import (
    INVENTORY, POST, SEL, VERIFICATION_OBSERVATIONS, VERIFY_HARDWARE, VERIFY_OS, VERIFY_POST,
    inventory, post_timing, relevant_errors,
)
from app.simulation.post_recovery import ACTION_ALIASES, PostRecovery

UNCONFIRMED = "UNCONFIRMED"
INCONCLUSIVE = "INCONCLUSIVE"
PASS = "PASS"
FAIL = "FAIL"
CHECKS = {POST: "post", INVENTORY: "inventory", SEL: "sel", VERIFY_OS: "os"}
LABELS = {POST: "POST 로그", INVENTORY: "하드웨어 인벤토리", SEL: "BMC SEL", VERIFY_OS: "OS 통합 검증"}
WORK_CODES = frozenset({"RESEAT_DIMM", "REPLACE_DIMM"})


@dataclass
class Verification:
    summary: dict
    record: dict

    def resolve_block(self) -> tuple[str, str] | None:
        if self.summary["status"] != "HEALTHY":
            confirmed = self.summary["checks"]
            outstanding = ", ".join(
                f"{LABELS[code]} ({'실패' if confirmed[name] == FAIL else '자료 부족' if confirmed[name] == INCONCLUSIVE else '미확인'})"
                for code, name in CHECKS.items() if confirmed[name] != PASS
            )
            if self.summary["status"] == "VERIFICATION_FAILED":
                return "POST_VERIFICATION_FAILED", f"현재 부팅의 검증 결과를 확인하세요. {outstanding}"
            return "POST_VERIFICATION_REQUIRED", f"현재 전원과 부팅을 확인하고 필요한 검증을 수행하세요. {outstanding}"
        if not self.summary["work_record_complete"]:
            return ("POST_WORK_RECORD_REQUIRED",
                    "물리 작업 이후의 완료 작업 메모 또는 자유 메모에 작업 결과와 잔여 위험·후속 업무를 기록하세요.")
        return None


def event_ref(event: TicketEvent) -> dict:
    return {"event_id": event.id, "sequence": event.event_sequence}


def inventory_status(post: PostRecovery, boot: dict, result: dict) -> str:
    current = result["inventory"]["current"]
    if not current or current.get("boot_session_id") != boot["id"]:
        return INCONCLUSIVE
    if current != {"boot_session_id": boot["id"], **(boot["inventory"] or {})}:
        return INCONCLUSIVE
    hardware = post.hardware
    expected = inventory(post.profile, hardware["installed"], hardware["parts"])
    actual_slots = {module["slot"]: module for module in current["slots"]}
    latest_replacements = {work["slot"]: work for work in hardware["replacement_history"]}
    return PASS if (
        (current["cpu_sockets"], current["physical_cores"], current["dimm_count"], current["capacity_gib"])
        == (2, 48, 16, 256)
        and current["capacity_by_cpu"] == [128, 128]
        and len(current["slots"]) == len(actual_slots) == 16
        and {slot: module["part_id"] for slot, module in actual_slots.items()} == hardware["installed"]
        and actual_slots == {module["slot"]: module for module in expected["slots"]}
        and all(module["configured_mt_s"] == 4000 and module["spd"] == module["training"] == PASS
                for module in actual_slots.values())
        and all(slot in actual_slots and actual_slots[slot]["part_id"] == work["installed"]["part_id"]
                and hardware["parts"][work["removed_part_id"]]["status"] == "REMOVED"
                for slot, work in latest_replacements.items())
    ) else FAIL


def check_observation(code: str, post: PostRecovery, boot: dict, result: dict) -> str:
    if code == INVENTORY:
        return inventory_status(post, boot, result)
    if code == VERIFY_OS:
        return PASS if result["os_verification"] == {
            "hostname": post.host.host_key, "os_boot": "Completed", "ssh_connectivity": "Reachable",
            "system_state": "Running", "new_relevant_kernel_errors": 0, "status": PASS,
        } and boot["post_status"] == PASS and boot["os_status"] == "BOOTLOADER_STARTED" else FAIL

    current_logs = [entry for entry in result.get("logs", ()) if entry["boot_session_id"] == boot["id"]]
    if not current_logs:
        return INCONCLUSIVE
    if code == SEL:
        # Only the relevant events of the observed session count. The older rows remain visible in the receipt.
        if relevant_errors(current_logs):
            return FAIL
        return PASS if current_logs == boot["sel_logs"] else INCONCLUSIVE

    changed, limit = post_timing(post.hardware, post.profile)
    return PASS if (
        boot["post_status"] == PASS and boot["os_status"] == "BOOTLOADER_STARTED"
        and boot["post_seconds"] is not None and (not changed or boot["post_seconds"] <= limit)
        and current_logs == boot["post_logs"]
        and any(entry["code"] == "0x90" for entry in current_logs)
        and not any(entry["severity"] in {"ERROR", "CRITICAL"} for entry in current_logs)
    ) else FAIL


def work_record(db: Session, ticket: Ticket, events: list[TicketEvent], physical: list[TicketEvent]) -> dict | None:
    if not physical:
        return None
    last_work = physical[-1].event_sequence
    completed = {
        str(task.id) for task in db.scalars(select(TicketWork).where(
            TicketWork.ticket_id == ticket.id, TicketWork.status == "done",
        )) if task.note and task.note.strip()
    }
    for event in reversed(events):
        if event.event_sequence <= last_work:
            break
        if event.event_type == "training_note" and (event.details.get("note") or "").strip():
            return {**event_ref(event), "kind": "training_note"}
        if event.event_type in ("work_created", "work_updated"):
            recorded = event.details["after"]
            if recorded["id"] in completed and recorded["status"] == "done" and (recorded.get("note") or "").strip():
                return {**event_ref(event), "kind": "ticket_work", "work_id": recorded["id"]}
    return None


def assess(db: Session, ticket: Ticket, post: PostRecovery) -> Verification:
    events = list(db.scalars(select(TicketEvent).where(
        TicketEvent.simulation_run_id == ticket.simulation_run_id, TicketEvent.ticket_id == ticket.id,
        TicketEvent.event_type.in_(("virtual_action_performed", "training_note", "work_created", "work_updated")),
    ).order_by(TicketEvent.event_sequence)))
    physical = []
    symptoms = []
    observations = {}
    boot = post.online_boot()
    context = {field: boot[field] for field in ("revision", "work_revision", "power_generation")} if boot else None
    for event in events:
        if event.event_type != "virtual_action_performed":
            continue
        code, result = event.details["action_code"], event.details["result"]
        if code in WORK_CODES and result.get("work_receipt", {}).get("execution") == "SUCCESS":
            physical.append(event)
        if code in (POST, SEL, VERIFY_POST, VERIFY_HARDWARE) and result.get("diagnostic_status") == "ISSUE_FOUND":
            symptoms.append(event)
        if (boot is not None and code in VERIFICATION_OBSERVATIONS and result.get("freshness") == "CURRENT"
                and result.get("boot_session_id") == boot["id"]):
            # The boot ID identifies the immutable revision, work revision and power generation in this run host.
            for check in ACTION_ALIASES.get(code, (code,)):
                observations[check] = (event, result)

    checks = {check: check_observation(check, post, boot, observations[check][1])
              if check in observations else UNCONFIRMED for check in CHECKS}
    hardware = [checks[INVENTORY], checks[SEL]]
    hardware_status = (FAIL if FAIL in hardware else PASS if all(value == PASS for value in hardware)
                       else INCONCLUSIVE if INCONCLUSIVE in hardware else UNCONFIRMED)
    if FAIL in checks.values():
        status = "VERIFICATION_FAILED"
    elif all(value == PASS for value in checks.values()):
        status = "HEALTHY"
    elif physical or observations:
        status = "VERIFICATION_PENDING"
    else:
        status = UNCONFIRMED

    evidence = {CHECKS[check]: {**event_ref(event), "evidence_id":
                               result.get("component_evidence_ids", {}).get(check, result["evidence_id"])}
                for check, (event, result) in observations.items()}
    recorded = work_record(db, ticket, events, physical)
    summary = {
        "evidence_id": "EV-16", "status": status,
        "checks": {**{name: checks[code] for code, name in CHECKS.items()}, "hardware": hardware_status},
        "boot_session_id": boot["id"] if observations else None,
        "evidence": evidence, "work_record_complete": recorded is not None,
        "service_rotation": post.service_rotation,
    }
    return Verification(summary, {
        "verification": summary,
        "boot_context": context,
        "scope": {"run_id": ticket.simulation_run_id, "ticket_id": ticket.id, "host_key": post.host.host_key},
        "symptom_evidence": [event_ref(event) for event in symptoms],
        "physical_work": [event_ref(event) for event in physical],
        "work_record": recorded,
    })
