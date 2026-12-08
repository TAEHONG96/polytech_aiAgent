"""POST evaluation through the existing handover, worker and evaluation APIs."""
from copy import deepcopy
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.agent.queue import utcnow
from app.companion.tutor_models import TutorOffer
from app.db import engine
from app.models import Ticket
from app.simulation import evaluation_worker as worker
from app.simulation.models import SimulationEvaluation, SimulationRun, SimulationTicketEvaluation
from app.simulation.post_evaluation import AREAS, NA, NOT_MET, NOT_OBSERVED, PASS, grade_post, summarize
from app.simulation.post_evidence import EVALUATION_AUDIT
from app.simulation.post_recovery import CONFIRM_PREVIOUS, RULE_VERSION
from main import app
from test_post_hardware import GOOD, POST, REPLACE, RESEAT, SEL, SLOT, VERIFY, isolate_again, reboot, safe
from test_post_recovery import owner  # noqa: F401
from test_post_safety import clones, db_host, draft, post, prepare, rejected, succeeded, ticket_paths  # noqa: F401
from test_post_verification import memo, observe, repair, resolve, ticket
from test_simulation import BASE, POSTGRES, login
from test_training_evaluation import advance, detail, summary


@pytest.fixture
def exercise(clones):
    (actor, run_id), foreign = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        yield client, auth, run_id, ticket_paths(client, run_id), actor[2], foreign


def end(client, auth, run_id, *, included=None, exclude=(), key="phase36-final"):
    run = f"{BASE}/{run_id}"
    endpoint = run + "/outgoing-handover"
    draft = client.put(endpoint, headers=auth, json={
        "expected_revision": 0, "selection": {"exclude_ticket_ids": list(exclude)},
        "content": {"summary": "현재 부팅 진단과 후속 업무 인계", "open_items": included or []},
    })
    assert draft.status_code == 200, draft.text
    headers = {**auth, "Idempotency-Key": key}
    body = {"confirm": True, "expected_revision": draft.json()["revision"]}
    final = client.post(endpoint + "/finalize", headers=headers, json=body)
    assert final.status_code == 200, final.text
    assert client.post(endpoint + "/finalize", headers=headers, json=body).json() == final.json()
    assert client.post(endpoint + "/finalize", headers={**auth, "Idempotency-Key": "second-final"}, json=body).status_code == 409
    return run


def entry(client, run, path):
    return detail(client, run, path.rsplit("/", 1)[1])


def rules(entry):
    return {rule["rule_code"]: rule for rule in entry["rule_results"]}


def parts(entry, area):
    return {part["code"]: part["result"] for part in rules(entry)[area]["details"]}


def bind(client, path, auth, kind, source, activity, action_id=None):
    return client.post(path + "/learning-evidence", headers=auth, json={
        "kind": kind, "source_id": source, "activity": activity, "action_event_id": action_id,
    })


def assign(client, path, auth, learner_id, **fields):
    changed = client.put(path + "/operations", headers=auth, json={
        "expected_version": ticket(client, path)["version"], "owner_id": str(learner_id), **fields,
    })
    assert changed.status_code == 200, changed.text


def move(client, path, auth, status, reason="가상 근무 상태 전이"):
    return client.post(path + "/transitions", headers=auth, json={
        "expected_version": ticket(client, path)["version"], "to_status": status, "reason": reason,
    })


def input_snapshot(run_id):
    with Session(engine()) as db:
        return db.scalar(select(SimulationEvaluation.input_snapshot)
                         .where(SimulationEvaluation.simulation_run_id == run_id))


def check_finished(client, run):
    advance(client, run, "rules", factory=lambda: pytest.fail("POST rules requested an AI provider"))
    current = summary(client, run)
    assert current["rule_version"] == RULE_VERSION
    assert current["explanation_status"] == "NOT_STARTED"
    return current["post_ticket_counts"]


@POSTGRES
def test_recovered_post_uses_frozen_receipts_and_counts_once(exercise, owner):
    client, auth, run_id, paths, learner, foreign = exercise
    main, net, previous = (paths[status] for status in ("in_progress", "open", "resolved"))
    boot = ticket(client, main)
    history = client.get(main + "/host-incidents").json()["incidents"][0]["id"]
    sop = next(row["id"] for row in boot["related_sops"] if "POST" in row["title"])
    assert bind(client, main, auth, "HOST_HISTORY", history, "VIEWED").status_code == 201
    assert bind(client, main, auth, "SOP", sop, "VIEWED").status_code == 201
    sel = succeeded(client, main, auth, SEL)
    first = succeeded(client, main, auth, POST)
    assert bind(client, main, auth, "HOST_HISTORY", history, "USED", sel["action_id"]).status_code == 201
    assert bind(client, main, auth, "SOP", sop, "USED", first["action_id"]).status_code == 201

    prepare(client, main, auth)
    blocked = rejected(client, main, auth, RESEAT, "SYSTEM_POWER_OFF_REQUIRED", SLOT, key="phase36-duplicate")
    assert rejected(client, main, auth, RESEAT, "SYSTEM_POWER_OFF_REQUIRED", SLOT,
                    key="phase36-duplicate") == blocked
    assert post(client, main, auth, RESEAT, SLOT, version=1).status_code == 409
    assert post(client, main, auth, RESEAT, {"invalid": "value"}).status_code == 422
    isolate_again(client, main, auth)
    succeeded(client, main, auth, "INSPECT_DIMM", SLOT)
    reseat = succeeded(client, main, auth, RESEAT, SLOT)
    reboot(client, main, auth)
    succeeded(client, main, auth, SEL)
    succeeded(client, main, auth, POST)
    isolate_again(client, main, auth)
    bad = {**SLOT, "spare_id": "MEM-00502"}
    comparison = succeeded(client, main, auth, VERIFY, bad)
    assert comparison["result"]["compatibility"]["compatible"] is False
    rejected_part = rejected(client, main, auth, REPLACE, "SPARE_INCOMPATIBLE", bad)
    succeeded(client, main, auth, VERIFY, GOOD)
    replace = succeeded(client, main, auth, REPLACE, GOOD)
    assert EVALUATION_AUDIT not in str(reseat) and EVALUATION_AUDIT not in str(replace)
    reboot(client, main, auth)
    checks = observe(client, main, auth)
    record = memo(client, main, auth)
    assert ticket(client, main)["post_verification"]["service_rotation"] == "OOS"
    assert resolve(client, main, auth).status_code == 200
    assert move(client, main, auth, "in_progress").status_code == 200
    assert resolve(client, main, auth).status_code == 200

    before = ticket(client, previous)
    assert move(client, previous, auth, "in_progress").json()["error"]["code"] == "PREVIOUS_SHIFT_RECORD_READ_ONLY"
    assert succeeded(client, previous, auth, CONFIRM_PREVIOUS)["result"]["status"] == "resolved"
    assert ticket(client, previous)["resolution"] == before["resolution"]
    assert succeeded(client, net, auth, "COMPARE_PORT_COUNTERS")["result"]["outcome"] == "MISSING_DATA"
    assert succeeded(client, net, auth, "REQUEST_PEER_MEASUREMENT")["result"]["outcome"] == "REQUEST_RECORDED"
    assign(client, net, auth, learner)
    run = end(client, auth, run_id)
    frozen = input_snapshot(run_id)
    main_input = next(item for item in frozen["tickets"] if item["id"] == boot["id"])
    assert frozen["schema"] == 2 and frozen["scenario"] == {"key": "demo-post-recovery", "version": "1.0"}
    assert frozen["rule_version"] == RULE_VERSION and frozen["handover"]["content"]["summary"]
    work_sessions = {item["details"][EVALUATION_AUDIT]["physical_context"]["session_id"]
                     for item in main_input["events"] if item["id"] in {reseat["action_id"], replace["action_id"]}}
    assert len(work_sessions) == 2
    assert main_input["post_evaluation"]["verification"]["work_record"]["event_id"] == record["action_id"]
    assert {ref["event_id"] for ref in main_input["post_evaluation"]["verification"]["verification"]["evidence"].values()} == {
        receipt["action_id"] for receipt in checks.values()
    }

    with Session(owner) as db, db.begin():
        live = db_host(db, run_id)
        live.state = {**live.state, "post_recovery": {**live.state["post_recovery"], "system_power": "OFF"}}
        db.get(Ticket, UUID(boot["id"])).title = "QA mutable source"
    assert check_finished(client, run) == {
        "resolved_in_run": 2, "directly_resolved": 1, "previous_shift": 1,
        "unresolved_handed_over": 1, "unresolved_handover_incomplete": 0, "resolved_unverified": 0,
    }
    evaluated = entry(client, run, main)
    assert evaluated["title"] == boot["title"] and evaluated["outcome"] == "DIRECT_RESOLUTION"
    assert EVALUATION_AUDIT not in str(evaluated)
    assert all(session not in str(evaluated) for session in work_sessions)
    assert tuple(rules(evaluated)) == AREAS
    assert {rule["result"] for rule in evaluated["rule_results"]} == {PASS}
    assert parts(evaluated, "DOCUMENT_ACCURACY")["narrative_accuracy"] == NOT_OBSERVED
    assert parts(evaluated, "APPROPRIATE_VIRTUAL_ACTION")["both_feeds"] == PASS
    attempts = rules(evaluated)["APPROPRIATE_VIRTUAL_ACTION"]["attempts"]
    assert [(item["event_id"], item["corrected_by"]) for item in attempts] == [
        (blocked["action_id"], reseat["action_id"]), (rejected_part["action_id"], replace["action_id"]),
    ]
    assert rules(entry(client, run, net))["UNDERSTAND_INCIDENT"]["result"] == PASS
    assert rules(entry(client, run, net))["APPROPRIATE_VIRTUAL_ACTION"]["result"] == PASS
    old = entry(client, run, previous)
    assert old["outcome"] == "PREVIOUS_SHIFT"
    assert [rule["result"] for rule in old["rule_results"]] == [PASS, NA, NA, NA, NA, NA, NA]
    assert sum(event["type"] == "scenario_observation" for event in old["timeline"]) == 2

    report_id = next(ref["id"] for ref in entry(client, run, net)["evidence"] if ref["kind"] == "handover")
    result = grade_post(main_input, report_id)
    assert grade_post(deepcopy(main_input), report_id) == result
    stale = deepcopy(main_input)
    stale["post_evaluation"]["verification"]["boot_context"]["work_revision"] += 1
    assert set(parts({"rule_results": grade_post(stale, report_id)["rules"]}, "POST_REPAIR_VALIDATION").values()) == {NOT_OBSERVED}
    assert worker.publish(worker.Claim(UUID(summary(client, run)["evaluation_id"]), "rules", uuid4()), {}) is False
    assert input_snapshot(run_id) == frozen
    assert entry(client, run, main) == evaluated
    with TestClient(app) as outsider:
        login(outsider, foreign[0])
        assert outsider.get(run + "/evaluation").status_code == 404
        assert outsider.get(run + "/evaluation/tickets/" + boot["id"]).status_code == 404

@POSTGRES
def test_unresolved_handoff_awards_completed_diagnosis_and_safety(exercise):
    client, auth, run_id, paths, learner, _ = exercise
    main, net = paths["in_progress"], paths["open"]
    succeeded(client, main, auth, SEL)
    succeeded(client, main, auth, POST)
    prepare(client, main, auth)
    isolate_again(client, main, auth)
    succeeded(client, main, auth, "INSPECT_DIMM", SLOT)
    succeeded(client, main, auth, RESEAT, SLOT)
    reboot(client, main, auth)
    succeeded(client, main, auth, POST)
    succeeded(client, main, auth, SEL)
    assert not succeeded(client, main, auth, VERIFY, {**SLOT, "spare_id": "MEM-00502"})["result"]["compatibility"]["compatible"]
    memo(client, main, auth)
    assign(client, main, auth, learner, warnings="OOS 유지, 장애 지속", approval_required=True)
    assert move(client, main, auth, "waiting", "교체 후보 확보 및 승인 확인 대기").status_code == 200
    revision = ticket(client, main)["version"]
    changed = client.patch(main, headers=auth, json={"expected_version": revision,
                                                   "recheck_at": (utcnow() + timedelta(hours=2)).isoformat()})
    assert changed.status_code == 200, changed.text
    run = end(client, auth, run_id, included=[{
        "ticket_id": ticket(client, main)["id"], "next_action": "호환 부품 승인 및 복구 검증",
    }], exclude=[ticket(client, net)["id"]])
    counts = check_finished(client, run)
    assert counts["unresolved_handed_over"] == counts["unresolved_handover_incomplete"] == 1
    evaluated = entry(client, run, main)
    result = rules(evaluated)
    assert evaluated["outcome"] == "UNRESOLVED_HANDOVER"
    assert result["UNDERSTAND_INCIDENT"]["result"] == result["APPROPRIATE_VIRTUAL_ACTION"]["result"] == PASS
    assert result["APPROPRIATE_VIRTUAL_ACTION"]["attempts"] == []
    assert parts(evaluated, "APPROPRIATE_VIRTUAL_ACTION")["replacement"] == NA
    assert parts(evaluated, "APPROPRIATE_VIRTUAL_ACTION")["compatibility"] == NA
    assert result["POST_REPAIR_VALIDATION"]["result"] == NOT_MET
    assert parts(evaluated, "POST_REPAIR_VALIDATION")["os"] == NOT_OBSERVED
    assert entry(client, run, net)["outcome"] == "UNRESOLVED_INCOMPLETE"


@POSTGRES
def test_incomplete_work_foreign_links_and_unverified_network_resolve(exercise):
    client, auth, run_id, paths, _, foreign = exercise
    main, net = paths["in_progress"], paths["open"]
    history = client.get(main + "/host-incidents").json()["incidents"][0]["id"]
    sop = next(row["id"] for row in ticket(client, main)["related_sops"] if "POST" in row["title"])
    assert bind(client, net, auth, "HOST_HISTORY", history, "VIEWED").status_code == 404
    assert bind(client, main, auth, "HOST_HISTORY", history, "VIEWED").status_code == 201
    assert bind(client, main, auth, "SOP", sop, "VIEWED").status_code == 201
    with TestClient(app) as outsider:
        outbound_auth = login(outsider, foreign[0])
        outbound = ticket_paths(outsider, foreign[1])["in_progress"]
        other_post = succeeded(outsider, outbound, outbound_auth, POST)
    assert bind(client, main, auth, "HOST_HISTORY", history, "USED", other_post["action_id"]).status_code == 422
    prepare(client, main, auth)
    blocked = rejected(client, main, auth, RESEAT, "SYSTEM_POWER_OFF_REQUIRED", SLOT)
    assert bind(client, main, auth, "SOP", sop, "USED", blocked["action_id"]).status_code == 422
    isolate_again(client, main, auth)
    unrelated = succeeded(client, main, auth, "INSPECT_DIMM", SLOT)
    assert bind(client, main, auth, "SOP", sop, "USED", unrelated["action_id"]).status_code == 201
    assert resolve(client, net, auth).status_code == 200
    run = end(client, auth, run_id, exclude=[ticket(client, main)["id"]])
    counts = check_finished(client, run)
    assert counts["resolved_in_run"] == 2 and counts["directly_resolved"] == 0 and counts["resolved_unverified"] == 1
    evaluated = entry(client, run, main)
    result = rules(evaluated)
    assert evaluated["outcome"] == "UNRESOLVED_INCOMPLETE"
    assert result["UNDERSTAND_INCIDENT"]["result"] == NOT_OBSERVED
    assert result["APPROPRIATE_VIRTUAL_ACTION"]["result"] == NOT_MET
    assert parts(evaluated, "APPROPRIATE_VIRTUAL_ACTION")["esd"] == PASS
    assert result["APPROPRIATE_VIRTUAL_ACTION"]["attempts"][0]["corrected_by"] is None
    for area in ("USE_HOST_HISTORY", "USE_SOP"):
        assert parts(evaluated, area) == {"viewed": PASS, "used": NOT_MET}
    network = entry(client, run, net)
    assert network["outcome"] == "RESOLVED_UNVERIFIED"
    assert rules(network)["POST_REPAIR_VALIDATION"]["result"] == NOT_OBSERVED
    assert rules(network)["UNDERSTAND_INCIDENT"]["result"] == NA
    assert rules(entry(client, run, paths["resolved"]))["UNDERSTAND_INCIDENT"]["result"] == NOT_OBSERVED


@POSTGRES
@pytest.mark.parametrize("observe_before_reboot", [False, True])
def test_replacement_and_stale_evidence_do_not_count_as_recovery(exercise, observe_before_reboot):
    client, auth, run_id, paths, _, _ = exercise
    main = paths["in_progress"]
    repair(client, main, auth)
    if observe_before_reboot:
        observe(client, main, auth)
        assert ticket(client, main)["post_verification"]["status"] == "HEALTHY"
        succeeded(client, main, auth, "POWER_OFF")
        succeeded(client, main, auth, "POWER_ON")
    run = end(client, auth, run_id)
    check_finished(client, run)
    evaluated = entry(client, run, main)
    assert parts(evaluated, "APPROPRIATE_VIRTUAL_ACTION")["replacement"] == PASS
    assert set(parts(evaluated, "POST_REPAIR_VALIDATION").values()) == {NOT_OBSERVED}
    assert parts(evaluated, "DOCUMENT_ACCURACY")["post_work_record"] == NOT_MET


@POSTGRES
def test_support_retention_and_scores_do_not_change_rules(exercise, owner):
    client, auth, run_id, paths, learner, foreign = exercise
    main, net = paths["in_progress"], paths["open"]
    main_id, net_id = (UUID(ticket(client, path)["id"]) for path in (main, net))
    now = utcnow()
    with Session(owner) as db, db.begin():
        db.get(SimulationRun, run_id).started_at = now - timedelta(hours=30)
        # Retained rows reflect the history contract used by the hint request endpoint.
        for ticket_id, actor, topic, levels in [
            (main_id, learner, "post", []), (main_id, learner, "post", [1, 2, 2]),
            (main_id, learner, "safety", [1]), (main_id, foreign[0][2], "post", [3]),
        ]:
            db.add(TutorOffer(user_id=actor, login_scope="phase36", tab_id=uuid4(), run_id=run_id, ticket_id=ticket_id,
                              context={}, created_at=now, data={"score": 99, "history": [], "post_topic": topic,
                                                                "generations": [{"level": level} for level in levels]}))
    run = end(client, auth, run_id)
    check_finished(client, run)
    evaluated = entry(client, run, main)
    assert evaluated["learning_support"] == {
        "coverage": "PARTIAL", "hint_offers": 2, "hint_requests": 1, "highest_requested_level": 2,
        "guidance_offers": 1, "guidance_requests": 1,
    }
    assert entry(client, run, net)["learning_support"]["coverage"] == "PARTIAL"
    with Session(owner) as db, db.begin():
        for offer in db.scalars(select(TutorOffer).where(TutorOffer.run_id == run_id)):
            db.delete(offer)
    assert entry(client, run, main)["learning_support"] == evaluated["learning_support"]
    frozen = next(item for item in input_snapshot(run_id)["tickets"] if item["id"] == str(main_id))
    without = deepcopy(frozen)
    without["post_evaluation"].pop("support")
    assert grade_post(without, "handover") == grade_post(frozen, "handover")


def test_required_verdicts_take_priority_and_unsafe_execution_is_explicit():
    evaluation = [
        {"result": NA, "required": True}, {"result": PASS, "required": False},
        {"result": NOT_OBSERVED, "required": True}, {"result": NOT_MET, "required": True},
    ]
    assert [summarize(evaluation[:index]) for index in range(1, 5)] == [NA, NA, NOT_OBSERVED, NOT_MET]
    work = {"action_code": "REPLACE_DIMM", "result": {"work_receipt": {
        "execution": "SUCCESS", "safety": "PASS", "slot": "A0",
        "installed": {"part_id": "synthetic"},
    }}, EVALUATION_AUDIT: {"physical_context": {"system_power": "ON"}}}
    ticket = {"id": "fixture", "key": "INC-BOOT-001", "status": "in_progress", "included": False,
              "handover_next_action": None, "work": [], "impact": None, "events": [
                  {"id": "fixture-action", "type": "virtual_action_performed", "sequence": 1, "details": work},
              ]}
    result = grade_post(ticket, "handover")
    assert parts({"rule_results": result["rules"]}, "APPROPRIATE_VIRTUAL_ACTION")["unsafe_execution"] == NOT_MET


@POSTGRES
def test_post_finalize_rolls_back_on_evaluation_entry_failure(exercise):
    client, auth, run_id, _, _, _ = exercise
    run = f"{BASE}/{run_id}"
    endpoint = run + "/outgoing-handover"
    draft = client.put(endpoint, headers=auth, json={"expected_revision": 0})
    assert draft.status_code == 200, draft.text
    headers = {**auth, "Idempotency-Key": "phase36-rollback"}
    body = {"confirm": True, "expected_revision": draft.json()["revision"]}

    def fail_insert(_conn, _cursor, statement, *_):
        if statement.startswith("INSERT INTO simulation_ticket_evaluations"):
            raise RuntimeError("POST evaluation write failure in QA")

    event.listen(engine(), "before_cursor_execute", fail_insert)
    try:
        with TestClient(app, cookies=client.cookies, raise_server_exceptions=False) as broken:
            assert broken.post(endpoint + "/finalize", headers=headers, json=body).status_code == 500
    finally:
        event.remove(engine(), "before_cursor_execute", fail_insert)
    assert input_snapshot(run_id) is None
    assert client.get(endpoint).json()["status"] == "DRAFT"
    assert client.get(run + "/evaluation").status_code == 409
    assert client.post(endpoint + "/finalize", headers=headers, json=body).status_code == 200
    frozen = input_snapshot(run_id)

    def fail_publish(_conn, _cursor, statement, *_):
        if statement.startswith("UPDATE simulation_ticket_evaluations"):
            raise RuntimeError("POST result publish failure in QA")

    evaluation_id = UUID(summary(client, run)["evaluation_id"])
    with Session(engine()) as db, db.begin():
        evaluation = db.get(SimulationEvaluation, evaluation_id)
        evaluation.rules_available_at = utcnow() - timedelta(days=365)
        handover_id = str(evaluation.handover_id)
    claim = worker.claim("rules")
    assert claim is not None and claim.evaluation_id == evaluation_id
    results = {item["id"]: grade_post(item, handover_id) for item in frozen["tickets"]}
    event.listen(engine(), "before_cursor_execute", fail_publish)
    try:
        with pytest.raises(RuntimeError, match="POST result publish failure"):
            worker.publish(claim, results)
    finally:
        event.remove(engine(), "before_cursor_execute", fail_publish)
    assert input_snapshot(run_id) == frozen
    assert client.get(endpoint).json()["status"] == "FINALIZED"
    with Session(engine()) as db:
        entries = db.scalars(select(SimulationTicketEvaluation).where(SimulationTicketEvaluation.evaluation_id == evaluation_id))
        assert all(row.rule_results is None for row in entries)
    assert worker.publish(claim, results) is True
    check_finished(client, run)
