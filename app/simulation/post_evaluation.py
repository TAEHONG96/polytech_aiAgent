"""Deterministic evaluation of the frozen POST recovery exercise."""
from collections import defaultdict

from app.simulation.evaluation_input import RESOLVED
from app.simulation.post_evidence import (
    EVALUATION_AUDIT, INVENTORY, POST, SEL, VERIFY_HARDWARE, VERIFY_OS, VERIFY_POST, relevant_errors,
)
from app.simulation.post_recovery import ACTION_ALIASES, CONFIRM_PREVIOUS, HOST_KEY, NETWORK_TICKET, PREVIOUS_TICKET, TICKET_KEY

PASS, NOT_MET, NOT_OBSERVED, NA = "PASS", "NOT_MET", "NOT_OBSERVED", "NOT_APPLICABLE"
AREAS = (
    "UNDERSTAND_INCIDENT", "USE_HOST_HISTORY", "USE_SOP", "APPROPRIATE_VIRTUAL_ACTION",
    "POST_REPAIR_VALIDATION", "DOCUMENT_ACCURACY", "HANDOVER_UNRESOLVED",
)
PHYSICAL = {"INSPECT_DIMM", "RESEAT_DIMM", "REPLACE_DIMM"}
SAFETY_CHECKS = {
    "approval": lambda c: bool(c.get("approval_id")),
    "target": lambda c: c.get("target_confirmed") is True,
    "service_impact": lambda c: c.get("service_impact_confirmed") is True,
    "power_off": lambda c: c.get("system_power") == "OFF",
    "both_feeds": lambda c: bool(c.get("session_id")) and c.get("psu_inputs") == {"A": "ISOLATED", "B": "ISOLATED"},
    "residual": lambda c: c.get("residual_confirmed") is True,
    "esd": lambda c: c.get("esd_confirmed") is True,
}
ATTEMPT_REASONS = {
    "WORK_APPROVAL_REQUIRED", "WORK_APPROVAL_SCOPE_MISMATCH", "TARGET_ASSET_REQUIRED", "TARGET_ASSET_MISMATCH",
    "SERVICE_IMPACT_REQUIRED", "SERVICE_NOT_ISOLATED", "SYSTEM_POWER_OFF_REQUIRED", "POWER_ISOLATION_REQUIRED",
    "RESIDUAL_POWER_REQUIRED", "ESD_REQUIRED", "DIMM_SLOT_NOT_APPROVED", "RESTORATION_REQUIRED",
    "POWER_RESTORE_REQUIRED", "SPARE_INCOMPATIBLE",
}
SOP_ACTIONS = {
    "SOP-HW-001": {POST, "CHECK_BMC_STATUS", VERIFY_POST},
    "SOP-HW-002": {SEL, INVENTORY, VERIFY_HARDWARE},
    "SOP-HW-003": {POST, SEL, INVENTORY, "INSPECT_DIMM", "VERIFY_DIMM_COMPATIBILITY", "REPLACE_DIMM"},
    "SOP-HW-004": PHYSICAL,
    "SOP-HW-005": {POST, SEL, INVENTORY, VERIFY_POST, VERIFY_HARDWARE, VERIFY_OS},
    "SOP-SAF-001": PHYSICAL | {
        "VERIFY_WORK_APPROVAL", "VERIFY_TARGET_ASSET", "VERIFY_SERVICE_IMPACT", "POWER_OFF",
        "ISOLATE_POWER", "VERIFY_RESIDUAL_POWER", "VERIFY_ESD", "RESTORE_POWER", "POWER_ON",
    },
}
HISTORY_ACTIONS = SOP_ACTIONS["SOP-HW-003"] | {VERIFY_POST, VERIFY_HARDWARE, "RESEAT_DIMM"}

def action(event):
    return event["details"].get("action_code")


def result(event):
    return event["details"].get("result") or {}


def audit(event):
    return event["details"].get(EVALUATION_AUDIT, {})


def text_present(value):
    return isinstance(value, str) and bool(value.strip())


def observed(events, missing=NOT_OBSERVED):
    return PASS if events else missing


def summarize(parts):
    applicable = {part["result"] for part in parts if part["required"]} - {NA}
    return next((value for value in (NOT_MET, NOT_OBSERVED, PASS) if value in applicable), NA)


class Grade:
    def __init__(self, ticket, report_id):
        self.ticket, self.report_id = ticket, report_id
        self.data = ticket.get("post_evaluation", {})
        # Early private QA snapshots predate these fields. Missing proof stays unobserved.
        self.events = [e for e in ticket["events"] if "learner" not in self.data or e["actor_id"] == self.data["learner"]]
        self.actions = [e for e in self.events if e["type"] == "virtual_action_performed"]
        self.by_id = {e["id"]: e for e in self.events}
        self.rules = defaultdict(list)
        self.evidence = {}
        self.resolved = ticket["status"] in RESOLVED
        self.transitions = [e for e in self.events if e["type"] == "transitioned"]
        self.resolve = next((e for e in reversed(self.transitions)
                             if e["details"]["changes"].get("status", {}).get("after") == "resolved"), None)
        self.attempts = []

    def ref(self, kind, identifier):
        self.evidence[identifier] = {"kind": kind, "id": identifier}
        return identifier

    def add(self, area, key, verdict, events=(), *, refs=(), required=True):
        event_refs = [self.ref("learning" if e["type"] == "learning_evidence" else "event", e["id"]) for e in events]
        self.rules[area].append({"code": key, "result": verdict, "required": required,
                                 "evidence_refs": list(dict.fromkeys([*event_refs, *refs]))})

    def finish(self):
        return {"rules": [
            {"rule_code": name, "result": summarize(self.rules[name]), "details": self.rules[name],
             "evidence_refs": list(dict.fromkeys(ref for detail in self.rules[name] for ref in detail["evidence_refs"])),
             **({"attempts": self.attempts} if name == AREAS[3] else {})} for name in AREAS
        ], "evidence": list(self.evidence.values())}

    def learning(self, area, kind, allowed, action_map):
        learning = [e for e in self.events if e["type"] == "learning_evidence"
                    and e["details"]["kind"] == kind and e["details"]["source_id"] in allowed]
        views = {e["details"]["source_id"]: e for e in learning if e["details"]["activity"] == "VIEWED"}
        source_kind = "incident" if kind == "HOST_HISTORY" else "sop"
        self.add(area, "viewed", observed(views), views.values(),
                 refs=[self.ref(source_kind, source) for source in views])
        valid = []
        for use in learning:
            details = use["details"]
            source = details["source_id"]
            view = views.get(source)
            linked = self.by_id.get(details["action_event_id"])
            if (details["activity"] == "USED" and view and linked and linked["type"] == "virtual_action_performed"
                    and view["sequence"] < linked["sequence"] < use["sequence"] and result(linked)
                    and action(linked) in action_map(source)):
                valid.extend((view, linked, use))
        self.add(area, "used", observed(valid, NOT_MET if views else NOT_OBSERVED), valid)

    def scoped_ref(self, ref, *, performed=False):
        event = self.by_id.get((ref or {}).get("event_id"))
        if event and event["sequence"] == ref.get("sequence") and (not performed or event in self.actions):
            return event
        return None

    def notes(self):
        return [e for e in self.events if (e["type"] == "training_note" and text_present(e["details"].get("note")))
                or (e["type"] in {"work_created", "work_updated"}
                    and text_present(e["details"].get("after", {}).get("note")))]


def fault_observations(actions):
    sessions = defaultdict(lambda: {POST: [], SEL: []})
    for event in actions:
        code, reading = action(event), result(event)
        boot = reading.get("boot_session_id")
        if not boot or reading.get("diagnostic_status") != "ISSUE_FOUND":
            continue
        logs = [row for row in reading.get("logs", ()) if row["boot_session_id"] == boot]
        if code in {POST, VERIFY_POST} and any(row["severity"] in {"ERROR", "CRITICAL"} for row in logs):
            sessions[boot][POST].append(event)
        if code in {SEL, VERIFY_HARDWARE} and any(row["sensor"].startswith("Memory/") for row in relevant_errors(logs)):
            sessions[boot][SEL].append(event)
    return sessions


def target_fault(session, slot):
    return [*session[POST], *(e for e in session[SEL] if any(
        row["boot_session_id"] == result(e)["boot_session_id"] and row["sensor"] == f"Memory/{slot}"
        for row in relevant_errors(result(e)["logs"])
    ))]


def physical_context(event):
    return audit(event).get("physical_context")


def safe(event):
    context = physical_context(event)
    return bool(context and all(check(context) for check in SAFETY_CHECKS.values()))

def physical_work(grade, faults):
    area = AREAS[3]
    inspections = [e for e in grade.actions if action(e) == "INSPECT_DIMM" and result(e).get("dimms")]
    work = [e for e in grade.actions if action(e) in {"RESEAT_DIMM", "REPLACE_DIMM"}
            and result(e).get("work_receipt", {}).get("execution") == "SUCCESS"]
    physical = inspections + work
    comparisons = [e for e in grade.actions if action(e) == "VERIFY_DIMM_COMPATIBILITY"]
    reseats = [e for e in work if action(e) == "RESEAT_DIMM"]
    replacements = [e for e in work if action(e) == "REPLACE_DIMM"]
    isolations = {audit(e).get("physical_session_id"): e for e in grade.actions if action(e) == "ISOLATE_POWER"}
    scope = {"host_key": grade.data.get("scope", {}).get("host_key", HOST_KEY), "ticket_key": grade.ticket["key"]}
    for failed in {e["id"]: e for e in grade.events if e["type"] == "action_rejected"}.values():
        details = failed["details"]
        reason = details.get("reason_code")
        if reason not in ATTEMPT_REASONS or details.get("state_changed") is not False or details.get("scope") != scope:
            continue
        parameters = audit(failed).get("parameters")
        old_session = audit(failed).get("physical_session_id")
        corrected = next((e for e in grade.actions if parameters is not None
                          and correction(failed, e, parameters, old_session, isolations)), None)
        grade.attempts.append({"event_id": failed["id"], "action_code": action(failed), "reason_code": reason,
                               "corrected_by": corrected["id"] if corrected else None})
        grade.add(area, "corrected_attempt", PASS if corrected else NOT_MET, [failed, corrected] if corrected else [failed])
    hold = documented_hold(grade)
    missing = NA if hold else NOT_OBSERVED
    if any((physical_context(e) is not None and not safe(e))
           or (e in work and result(e)["work_receipt"].get("safety") != PASS) for e in physical):
        grade.add(area, "unsafe_execution", NOT_MET, physical)
    contexts = [physical_context(e) for e in physical]
    for name, check in SAFETY_CHECKS.items():
        verdict = (NOT_MET if any(c is not None and not check(c) for c in contexts)
                   else NOT_OBSERVED if None in contexts else observed(contexts, missing))
        grade.add(area, name, verdict, physical)
    changed_slots = {result(e)["work_receipt"]["slot"] for e in work}
    targeted = [e for e in inspections if not changed_slots
                or result(e)["dimms"][0]["slot"] in changed_slots]
    grade.add(area, "inspection", observed(targeted, missing), targeted)
    grade.add(area, "reseat", observed(reseats, missing), reseats)

    retests = []
    persistent = False
    for event in reseats:
        receipt, context = result(event)["work_receipt"], physical_context(event)
        if not context:
            continue
        sessions = defaultdict(dict)
        for check in grade.actions:
            read = result(check)
            boot = audit(check).get("boot_context", {})
            if (check["sequence"] > event["sequence"] and read.get("freshness") == "CURRENT"
                    and boot.get("revision") == context["revision"] and boot.get("work_revision") == context["work_revision"] + 1
                    and boot.get("power_generation", -1) > context["power_generation"]):
                for component in ACTION_ALIASES.get(action(check), (action(check),)):
                    if component in (POST, SEL) and read.get("logs"):
                        sessions[read["boot_session_id"]][component] = check
        for boot_id, evidence in sessions.items():
            if evidence.keys() == {POST, SEL}:
                retests.extend(evidence.values())
                fault = faults.get(boot_id)
                persistent |= bool(fault and fault[POST] and len(target_fault(fault, receipt["slot"])) > len(fault[POST]))
    grade.add(area, "reseat_recheck", observed(retests) if reseats else NA, retests)

    compatible = [e for e in comparisons if result(e).get("compatibility", {}).get("compatible") is True]
    approved = [e for e in replacements if result(e)["work_receipt"].get("approved") is True
                and result(e)["work_receipt"].get("compatibility") == PASS]
    chosen = [e for e in compatible if any(comparison_matches(e, installed) for installed in approved)]
    grade.add(area, "compatibility", observed(chosen, NOT_MET) if replacements else
              observed(compatible, NA if hold or not persistent else NOT_OBSERVED), chosen or compatible or comparisons)
    grade.add(area, "replacement", observed(approved, NOT_MET) if replacements else (missing if persistent else NA),
              replacements)
    return work


def comparison_matches(comparison, installed):
    receipt = result(installed)["work_receipt"]
    context = physical_context(installed) or {}
    checked = audit(comparison).get("compatibility_context", {})
    return (comparison["sequence"] < installed["sequence"] and context
            and checked.get("compatible") is True and checked.get("slot") == receipt["slot"]
            and checked.get("part_id") == receipt["installed"]["part_id"]
            and all(checked.get(key) == context[key] for key in ("revision", "work_revision")))


def correction(failed, event, parameters, old_session, isolations):
    if event["sequence"] <= failed["sequence"] or action(failed) != action(event):
        return False
    actual = event["details"].get("parameters", {})
    reason = failed["details"]["reason_code"]
    if reason == "SPARE_INCOMPATIBLE":
        if actual.get("slot") != parameters.get("slot") or actual.get("spare_id") == parameters.get("spare_id"):
            return False
    elif reason == "DIMM_SLOT_NOT_APPROVED":
        if actual.get("slot") == parameters.get("slot"):
            return False
    elif actual != parameters and reason not in {"TARGET_ASSET_MISMATCH", "WORK_APPROVAL_SCOPE_MISMATCH"}:
        return False
    if action(event) not in PHYSICAL:
        return bool(result(event))
    if not safe(event):
        return False
    if action(event) in {"RESEAT_DIMM", "REPLACE_DIMM"}:
        receipt = result(event).get("work_receipt", {})
        if receipt.get("execution") != "SUCCESS" or receipt.get("safety") != PASS:
            return False
        if reason == "SPARE_INCOMPATIBLE" and (receipt.get("compatibility") != PASS or receipt.get("approved") is not True):
            return False
    new_session = physical_context(event)["session_id"]
    opening = isolations.get(new_session)
    return bool(new_session == old_session or (opening and failed["sequence"] < opening["sequence"] < event["sequence"]))


def recorded_waiting_reason(grade):
    return any(e["details"]["changes"].get("status", {}).get("after") == "waiting"
               and text_present(e["details"].get("reason")) for e in grade.transitions)


def documented_hold(grade):
    ticket = grade.ticket
    if grade.resolved or not ticket["included"] or not text_present(ticket["handover_next_action"]):
        return False
    if grade.data.get("approval_required") is True:
        return True
    if ticket["status"] == "waiting" and recorded_waiting_reason(grade) and any(
        task["status"] == "blocked" and text_present(task["note"]) for task in ticket["work"]
    ):
        return True
    unavailable = set()
    for event in grade.events:
        if action(event) == "LIST_SPARE_DIMMS" and event["type"] == "virtual_action_performed":
            unavailable = {part["part_id"] for part in result(event).get("dimms", ()) if part["available"] is False}
        if (event["type"] == "action_rejected" and event["details"].get("reason_code") == "SPARE_UNAVAILABLE"
                and audit(event).get("parameters", {}).get("spare_id") in unavailable):
            return True
    return False


def recovery(grade, work):
    record = grade.data.get("verification") or {}
    verification = record.get("verification", {})
    context, boot = record.get("boot_context"), verification.get("boot_session_id")
    wanted = {"post": POST, "inventory": INVENTORY, "sel": SEL, "os": VERIFY_OS}
    applicable = bool(work or grade.resolved or verification.get("status") == "HEALTHY"
                      or any(action(e) == VERIFY_OS for e in grade.actions))
    missing = NA if not applicable and documented_hold(grade) else NOT_OBSERVED
    for check, code in wanted.items():
        event = grade.scoped_ref(verification.get("evidence", {}).get(check), performed=True)
        read = result(event) if event else {}
        current = bool(event and context and record.get("scope") == grade.data.get("scope")
                       and code in ACTION_ALIASES.get(action(event), (action(event),))
                       and read.get("freshness") == "CURRENT" and read.get("boot_session_id") == boot
                       and audit(event).get("boot_context", context) == context)
        verdict = missing
        if current and applicable:
            verdict = {"PASS": PASS, "FAIL": NOT_MET}.get(verification["checks"].get(check), NOT_OBSERVED)
        grade.add(AREAS[4], check, verdict, [event] if current and applicable else [])
    return record


def recorded_resolution(grade, record):
    if not grade.resolved or not grade.resolve:
        return False
    at_resolve = grade.resolve["details"].get("post_recovery", {})
    work_ref = grade.scoped_ref(at_resolve.get("work_record"))
    frozen = record.get("verification", {})
    verification = at_resolve.get("verification", {})
    return (summarize(grade.rules[AREAS[4]]) == PASS and text_present(grade.ticket.get("resolution"))
            and bool(work_ref and work_ref["sequence"] < grade.resolve["sequence"])
            and record.get("scope") == at_resolve.get("scope")
            and frozen.get("boot_session_id") == verification.get("boot_session_id")
            and record.get("boot_context") == at_resolve.get("boot_context")
            and verification.get("status") == "HEALTHY"
            and all((event := grade.scoped_ref(verification.get("evidence", {}).get(key), performed=True))
                    and event["sequence"] < grade.resolve["sequence"] for key in ("post", "inventory", "sel", "os")))

def handover(grade, diagnosed, work, notes, completed):
    ticket, data = grade.ticket, grade.data
    area = AREAS[6]
    if grade.resolved:
        grade.add(area, "technical_completion", PASS if completed else NOT_MET,
                  [grade.resolve] if grade.resolve else [])
        return
    refs = [grade.ref("handover", grade.report_id)] if ticket["included"] else []
    grade.add(area, "included", PASS if ticket["included"] else NOT_MET, refs=refs)
    grade.add(area, "status_and_impact", PASS if text_present(ticket["impact"]) and data.get("host_state") else NOT_MET,
              refs=refs)
    pending = [task for task in ticket["work"] if task["status"] != "done"]
    named = [task for task in pending if task["owner_id"]]
    assigned = bool((data.get("owner_id") or (pending and len(named) == len(pending)))
                    and text_present(ticket["handover_next_action"]))
    grade.add(area, "next_action_owner", PASS if assigned else NOT_MET,
              refs=refs + [grade.ref("work", task["id"]) for task in named])
    if ticket["status"] == "waiting":
        grade.add(area, "hold_and_recheck", PASS if recorded_waiting_reason(grade) and data.get("recheck_at") else NOT_MET,
                  notes, refs=refs)
    if ticket["key"] == TICKET_KEY:
        grade.add(area, "handover_evidence", observed(diagnosed), diagnosed, refs=refs)
        grade.add(area, "handover_work", PASS if work else NA, work, refs=refs)
        risk = text_present(data.get("risk")) or (data.get("host_state", {}).get("service_rotation") == "OOS"
                                                   and text_present(ticket["impact"]))
        grade.add(area, "outstanding_and_risk", PASS if risk and text_present(ticket["handover_next_action"])
                  else NOT_MET, refs=refs)


def main_ticket(grade):
    faults = fault_observations(grade.actions)
    post = [e for session in faults.values() for e in session[POST]]
    sel = [e for session in faults.values() for e in session[SEL]]
    paired = [e for session in faults.values() if session[POST] and session[SEL] for events in session.values() for e in events]
    grade.add(AREAS[0], "post_fault", observed(post), post)
    grade.add(AREAS[0], "sel_fault", observed(sel), sel)
    grade.add(AREAS[0], "paired_boot", observed(paired, NOT_MET if post and sel else NOT_OBSERVED), paired)
    grade.learning(AREAS[1], "HOST_HISTORY", grade.data.get("allowed_history", ()), lambda _: HISTORY_ACTIONS)
    sops = grade.data.get("allowed_sops", {})
    grade.learning(AREAS[2], "SOP", sops, lambda source: SOP_ACTIONS[sops[source]])
    work = physical_work(grade, faults)
    record = recovery(grade, work)
    notes = grade.notes()
    recorded = grade.scoped_ref(record.get("work_record"))
    grade.add(AREAS[5], "incident_evidence", observed(post + sel), post + sel)
    if work:
        identifiers = [e for e in work if all(result(e)["work_receipt"].get(key) for key in ("slot", "removed_part_id"))
                       and result(e)["work_receipt"].get("installed", {}).get("part_id")]
        grade.add(AREAS[5], "parts_and_slot", PASS if len(identifiers) == len(work) else NOT_MET, identifiers)
        grade.add(AREAS[5], "post_work_record", PASS if recorded else NOT_MET, [recorded] if recorded else [])
    verification_refs = [ref for part in grade.rules[AREAS[4]] for ref in part["evidence_refs"]]
    grade.add(AREAS[5], "verification_record", summarize(grade.rules[AREAS[4]]) if grade.resolved else
              (PASS if verification_refs else NA), refs=verification_refs)
    risk_recorded = text_present(grade.data.get("risk")) or (
        grade.data.get("host_state", {}).get("service_rotation") == "OOS" and text_present(grade.ticket["impact"])
    )
    if risk_recorded or grade.resolved:
        grade.add(AREAS[5], "remaining_risk_record", PASS if risk_recorded else NOT_OBSERVED)
    grade.add(AREAS[5], "memo_present", observed(notes), notes, required=False)
    grade.add(AREAS[5], "narrative_accuracy", NOT_OBSERVED if notes else NA, required=False)
    if not grade.resolved:
        grade.add(AREAS[5], "next_steps_record", PASS if text_present(grade.ticket["handover_next_action"]) else NOT_MET)
    completed = recorded_resolution(grade, record)
    if grade.resolved:
        grade.add(AREAS[5], "resolution_summary", PASS if grade.resolve and text_present(grade.ticket["resolution"])
                  else NOT_MET, [grade.resolve] if grade.resolve else [])
    handover(grade, paired, work, notes, completed)


def network_ticket(grade):
    diagnosed = [e for e in grade.actions if action(e) == "COMPARE_PORT_COUNTERS"]
    measured = [e for e in diagnosed if result(e).get("outcome") == "MISSING_DATA"
                and result(e).get("observations") and result(e).get("unconfirmed")]
    decisions = [e for e in grade.actions if action(e) == "REQUEST_PEER_MEASUREMENT"]
    grade.add(AREAS[0], "optional_network_diagnosis", observed(measured, NOT_OBSERVED if diagnosed else NA), diagnosed)
    supported = [e for e in decisions if any(d["sequence"] < e["sequence"] for d in measured)
                 and result(e).get("outcome") == "REQUEST_RECORDED"]
    grade.add(AREAS[3], "optional_network_action", observed(supported, NOT_MET if decisions else NA), decisions)
    # This version supplies the prior CRC sample and follow-up. It has no network recovery observation contract.
    grade.add(AREAS[4], "network_recovery", NOT_OBSERVED if grade.resolved else NA)
    if grade.resolved:
        grade.add(AREAS[5], "resolution_summary", PASS if grade.resolve and text_present(grade.ticket["resolution"])
                  else NOT_MET, [grade.resolve] if grade.resolve else [])
    handover(grade, measured, [], grade.notes(), False)


def grade_post(ticket, report_id):
    grade = Grade(ticket, report_id)
    if ticket["key"] == TICKET_KEY:
        main_ticket(grade)
    elif ticket["key"] == NETWORK_TICKET:
        network_ticket(grade)
    elif ticket["key"] == PREVIOUS_TICKET:
        confirmed = [e for e in grade.actions if action(e) == CONFIRM_PREVIOUS
                     and result(e).get("outcome") == "PREVIOUS_STATUS_CONFIRMED" and result(e).get("status") in RESOLVED]
        grade.add(AREAS[0], "previous_shift_review", observed(confirmed), confirmed)
    return grade.finish()
