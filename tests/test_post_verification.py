"""Phase 3-4 verification and Resolve API checks in the disposable POST QA database."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import TicketEvent
from app.simulation.models import Scenario, SimulationRun
from app.simulation.routes import clone_seed
from main import app
from test_post_hardware import GOOD, INVENTORY, POST, REPLACE, SEL, perform, ready_to_replace, reboot
from test_post_recovery import assert_no_answer, owner, request  # noqa: F401
from test_post_safety import (  # noqa: F401
    all_action_events, clones, db_host, draft, post, rejected, runtime, succeeded, ticket_paths,
)
from test_simulation import BASE, POSTGRES, login
from app.simulation import post_recovery_data as data

pytestmark = POSTGRES
OS = "VERIFY_OS"
CHECKS = {POST: "post", INVENTORY: "inventory", SEL: "sel", OS: "os"}


@pytest.fixture
def exercise(clones):
    (actor, run_id), _ = clones
    with TestClient(app, raise_server_exceptions=False) as client:
        auth = login(client, actor)
        yield client, ticket_paths(client, run_id)["in_progress"], auth, run_id


def ticket(client, path):
    return request(client, "GET", path).json()


def summary(client, path):
    return ticket(client, path)["post_verification"]


def resolve(client, path, auth, version=None, **fields):
    return client.post(path + "/transitions", headers=auth, json={
        "expected_version": ticket(client, path)["version"] if version is None else version,
        "to_status": "resolved", "reason": "검증 결과 검토", "resolution": "가상 유지보수 결과 정리", **fields,
    })


def denied(client, path, auth, reason):
    before = ticket(client, path)
    response = resolve(client, path, auth, before["version"])
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "POST_RESOLVE_PRECONDITION_FAILED" and error["details"]["reason_code"] == reason
    after = ticket(client, path)
    assert after["version"] == error["details"]["ticket_version"] == before["version"] + 1
    for field in ("status", "resolution", "resolved_at", "post_verification"):
        assert after[field] == before[field]


def repair(client, path, auth):
    ready_to_replace(client, path, auth)
    perform(client, path, auth, REPLACE, GOOD)
    reboot(client, path, auth)


def observe(client, path, auth, codes=CHECKS):
    return {code: succeeded(client, path, auth, code) for code in codes}


def memo(client, path, auth):
    return succeeded(client, path, auth, "CUSTOM_NOTE", note="작업 완료. 서비스 운영 제외 유지, 다음 교대에 상태 전달.")


def test_current_observation_and_work_record_allow_oos_resolution(exercise):
    client, path, auth, run_id = exercise
    initial = summary(client, path)
    assert initial["status"] == "UNCONFIRMED" and not initial["evidence"]
    assert_no_answer(str(initial))
    ready_to_replace(client, path, auth)
    perform(client, path, auth, REPLACE, GOOD)
    after_work = summary(client, path)
    assert after_work["status"] == "VERIFICATION_PENDING" and set(after_work["checks"].values()) == {"UNCONFIRMED"}
    denied(client, path, auth, "POST_VERIFICATION_REQUIRED")
    reboot(client, path, auth)
    assert runtime(run_id)["hardware"]["boots"][-1]["os_status"] == "BOOTLOADER_STARTED"
    assert summary(client, path) == after_work
    assert "EV-12" not in request(client, "GET", path).text and "EV-15" not in request(client, "GET", path + "/actions").text

    observed = observe(client, path, auth, (POST,))
    assert [row["value"] for row in observed[POST]["result"]["observations"][-2:]] == [178, 300]
    assert summary(client, path)["checks"]["post"] == "PASS" and summary(client, path)["status"] == "VERIFICATION_PENDING"
    observed.update(observe(client, path, auth, (INVENTORY, SEL, OS)))
    assert observed[INVENTORY]["result"]["evidence_id"] == "EV-13"
    assert [row["value"] for row in observed[SEL]["result"]["observations"]] == [0, 4]
    assert observed[OS]["result"]["evidence_id"] == "EV-15"
    assert observed[OS]["result"]["os_verification"] == {
        "hostname": "compute-r03-s12", "os_boot": "Completed", "ssh_connectivity": "Reachable",
        "system_state": "Running", "new_relevant_kernel_errors": 0, "status": "PASS",
    }
    assessment = summary(client, path)
    assert assessment["status"] == "HEALTHY" and assessment["service_rotation"] == "OOS"
    assert set(assessment["checks"].values()) == {"PASS"}
    assert not assessment["work_record_complete"]
    for code, event in observed.items():
        assert assessment["evidence"][CHECKS[code]]["event_id"] == event["action_id"]
    denied(client, path, auth, "POST_WORK_RECORD_REQUIRED")
    note = memo(client, path, auth)
    before = runtime(run_id)
    version = ticket(client, path)["version"]
    resolved = resolve(client, path, auth, version)
    assert resolved.status_code == 200 and resolved.json()["status"] == "resolved", resolved.text
    assert runtime(run_id) == before and summary(client, path)["service_rotation"] == "OOS"
    events = request(client, "GET", f"{BASE}/{run_id}/events").json()["items"]
    transition, = [event for event in events if event["event_type"] == "transitioned"]
    record = transition["payload"]["post_recovery"]
    assert record["scope"]["ticket_id"] == ticket(client, path)["id"] and record["scope"]["run_id"] == str(run_id)
    assert len(record["physical_work"]) == 2 and len(record["symptom_evidence"]) == 4
    assert record["work_record"]["event_id"] == note["action_id"]
    assert "boot_context" not in record
    with Session(engine()) as db:
        audit = db.get(TicketEvent, UUID(transition["id"])).details["post_recovery"]
        assert audit["boot_context"] == {"revision": 1, "work_revision": 2, "power_generation": 2}
    assert resolve(client, path, auth, version).json()["error"]["code"] == "VERSION_CONFLICT"
    assert resolve(client, path, auth).json()["error"]["code"] == "INVALID_TRANSITION"
    assert post(client, path, auth, "POWER_OFF").json()["error"]["code"] == "POST_TICKET_REOPEN_REQUIRED"
    assert runtime(run_id) == before
    assert sum(event.details["action_code"] == "RESOLVE_TICKET" for event in all_action_events(run_id)) == 2


@pytest.mark.parametrize("missing", CHECKS)
def test_each_missing_verification_blocks_direct_resolve(exercise, missing):
    client, path, auth, run_id = exercise
    repair(client, path, auth)
    observe(client, path, auth, [code for code in CHECKS if code != missing])
    memo(client, path, auth)
    before = runtime(run_id)
    assessment = summary(client, path)
    assert assessment["status"] == "VERIFICATION_PENDING" and assessment["work_record_complete"]
    assert assessment["checks"][CHECKS[missing]] == "UNCONFIRMED"
    assert all(assessment["checks"][name] == "PASS" for code, name in CHECKS.items() if code != missing)
    denied(client, path, auth, "POST_VERIFICATION_REQUIRED")
    assert runtime(run_id) == before


def test_failed_post_os_and_cached_inventory_then_unresolved_handover(exercise):
    client, main, auth, run_id = exercise
    paths = ticket_paths(client, run_id)
    secondary, carryover = paths["open"], paths["resolved"]
    initial_carryover = ticket(client, carryover)
    failed_os = perform(client, main, auth, OS)
    assert failed_os["os_verification"] == {
        "hostname": "compute-r03-s12", "os_boot": "Not Started", "ssh_connectivity": "Unreachable",
        "system_state": None, "new_relevant_kernel_errors": None, "status": "FAIL",
    }
    assert "0x51" not in str(failed_os) and "Memory/A1" not in str(failed_os)
    inv = perform(client, main, auth, INVENTORY)["inventory"]
    assert inv["current"] is None and inv["last_successful"]["dimm_count"] == 16
    assessment = summary(client, main)
    assert assessment["status"] == "VERIFICATION_FAILED" and assessment["checks"]["inventory"] == "INCONCLUSIVE"
    assert assessment["checks"]["post"] == "UNCONFIRMED"
    denied(client, main, auth, "POST_VERIFICATION_FAILED")

    assert "post_verification" not in ticket(client, secondary)
    assert resolve(client, secondary, auth).status_code == 200
    outgoing = f"{BASE}/{run_id}/outgoing-handover"
    draft = client.put(outgoing, headers=auth, json={
        "expected_revision": 0, "content": {"summary": "미해결 POST 장애를 다음 교대에 인계합니다.", "open_items": [
            {"ticket_id": ticket(client, main)["id"], "next_action": "POST·SEL 확인 및 복구 검증 계속"},
        ]},
    })
    assert draft.status_code == 200, draft.text
    final = client.post(outgoing + "/finalize", headers={**auth, "Idempotency-Key": "phase34-handover"},
                        json={"expected_revision": draft.json()["revision"], "confirm": True})
    assert final.status_code == 200 and final.json()["simulation_status"] == "COMPLETED", final.text
    assert ticket(client, main)["status"] == "in_progress" and ticket(client, carryover) == initial_carryover


@pytest.mark.parametrize("fault", ["sel", "inventory", "installed_part", "post", "os_volume"])
def test_observed_current_mismatches_block_recovery(exercise, fault):
    client, path, auth, run_id = exercise
    repair(client, path, auth)
    with Session(engine()) as db, db.begin():
        host = db_host(db, run_id)
        state = deepcopy(host.state)
        boot = state["post_recovery"]["hardware"]["boots"][-1]
        if fault == "sel":
            boot["sel_logs"].append({**boot["sel_logs"][-1], "entry_id": "00FF", "severity": "ERROR"})
        elif fault == "inventory":
            boot["inventory"]["slots"][1]["configured_mt_s"] = 3600
        elif fault == "installed_part":
            boot["inventory"]["slots"][1]["part_id"] = "MEM-00421"
        elif fault == "os_volume":
            boot["post_logs"] = [entry for entry in boot["post_logs"] if entry["message"] != "Boot volume detected"]
        else:
            boot["post_logs"][4]["severity"] = "ERROR"
        host.state = state
    observed = observe(client, path, auth)
    memo(client, path, auth)
    failed_check = {"installed_part": "inventory", "os_volume": "os"}.get(fault, fault)
    assert summary(client, path)["checks"][failed_check] == "FAIL"
    if fault == "os_volume":
        assert summary(client, path)["checks"]["post"] == "PASS"
        assert observed[OS]["result"]["os_verification"]["os_boot"] == "Incomplete"
    denied(client, path, auth, "POST_VERIFICATION_FAILED")


def test_aliases_ticket_work_and_reboot(exercise):
    client, path, auth, run_id = exercise
    repair(client, path, auth)
    catalog = {action["action_code"] for action in request(client, "GET", path + "/actions").json()["catalog"]}
    assert {POST, INVENTORY, SEL, OS} <= catalog and not {"VERIFY_POST", "VERIFY_HARDWARE"} & catalog
    original = observe(client, path, auth, ["VERIFY_POST", "VERIFY_HARDWARE", OS])
    combined = original["VERIFY_HARDWARE"]
    assert combined["result"]["component_evidence_ids"] == {INVENTORY: "EV-13", SEL: "EV-14"}
    first = summary(client, path)
    assert first["status"] == "HEALTHY" and first["evidence"]["sel"]["event_id"] == combined["action_id"]

    info = {"title": "DIMM 작업 확인", "status": "done"}
    version = ticket(client, path)["version"]
    blank = client.post(path + "/work", headers=auth, json={**info, "expected_version": version})
    assert blank.status_code == 201 and not summary(client, path)["work_record_complete"]
    work_id = blank.json()["work"][0]["id"]
    logged = client.put(f"{path}/work/{work_id}", headers=auth, json={
        **info, "note": "호스트 운영 제외 유지. 추가 위험은 확인한 구간에서 보고되지 않음.",
        "expected_version": blank.json()["version"],
    })
    assert logged.status_code == 200 and summary(client, path)["work_record_complete"], logged.text

    boot_before = deepcopy(runtime(run_id)["hardware"]["boots"])
    saved = succeeded(client, path, auth, POST, key="phase34-repeat")
    replay = post(client, path, auth, POST, key="phase34-repeat")
    assert replay.status_code == 200 and replay.json() == saved
    assert post(client, path, auth, OS, key="phase34-repeat").json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert saved["result"]["logs"] == original["VERIFY_POST"]["result"]["logs"]
    assert runtime(run_id)["hardware"]["boots"] == boot_before
    rejected(client, path, auth, "ISOLATE_POWER", "SYSTEM_POWER_OFF_REQUIRED")
    assert runtime(run_id)["hardware"]["boots"] == boot_before and summary(client, path)["status"] == "HEALTHY"

    perform(client, path, auth, "POWER_OFF")
    assert set(summary(client, path)["checks"].values()) == {"UNCONFIRMED"}
    assert perform(client, path, auth, POST)["freshness"] == "HISTORICAL"
    assert perform(client, path, auth, OS)["os_verification"]["status"] == "FAIL"
    denied(client, path, auth, "POST_VERIFICATION_REQUIRED")
    perform(client, path, auth, "POWER_ON")
    assert not summary(client, path)["evidence"]
    denied(client, path, auth, "POST_VERIFICATION_REQUIRED")
    normal = perform(client, path, auth, POST)
    assert normal["boot_session_id"] != first["boot_session_id"]
    assert [row["value"] for row in normal["observations"][-2:]] == [108, "90~120"]
    assert summary(client, path)["checks"]["os"] == "UNCONFIRMED"
    assert runtime(run_id)["hardware"]["boots"][:-1] == boot_before
    observe(client, path, auth, (INVENTORY, SEL, OS))
    assert resolve(client, path, auth).status_code == 200


@pytest.mark.parametrize("revision", ["revision", "work_revision", "power_generation"])
def test_stale_boot_fails_each_revision_guard(exercise, revision):
    client, path, auth, run_id = exercise
    repair(client, path, auth)
    observe(client, path, auth)
    assert summary(client, path)["status"] == "HEALTHY"
    with Session(engine()) as db, db.begin():
        host = db_host(db, run_id)
        state = deepcopy(host.state)
        runtime_state = state["post_recovery"]
        container = runtime_state if revision == "power_generation" else runtime_state["hardware"]
        container[revision] += 1
        host.state = state
    assert not summary(client, path)["evidence"]
    assert perform(client, path, auth, OS)["os_verification"]["status"] == "FAIL"
    denied(client, path, auth, "POST_VERIFICATION_REQUIRED")


def race(first, second):
    barrier = Barrier(2)

    def start(operation):
        barrier.wait(timeout=10)
        return operation()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(start, first), pool.submit(start, second)
        return a.result(timeout=15), b.result(timeout=15)


def test_resolve_rollback_and_power_race(exercise, monkeypatch):
    client, path, auth, run_id = exercise
    repair(client, path, auth)
    observe(client, path, auth)
    memo(client, path, auth)
    before, before_host = ticket(client, path), runtime(run_id)
    ticket_id, version = UUID(before["id"]), before["version"]
    commit_reached = False

    def fail_commit(db):
        nonlocal commit_reached
        event = db.scalar(select(TicketEvent).where(
            TicketEvent.ticket_id == ticket_id, TicketEvent.ticket_version == version + 1,
        ))
        assert event.event_type == "transitioned" and event.details["post_recovery"]["verification"]["status"] == "HEALTHY"
        commit_reached = True
        raise RuntimeError("synthetic rollback after transition flush")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail_commit)
        assert resolve(client, path, auth, version).status_code == 500
    assert commit_reached and ticket(client, path) == before and runtime(run_id) == before_host
    resolved, powered = race(lambda: resolve(client, path, auth, version),
                             lambda: post(client, path, auth, "POWER_OFF", version=version))
    assert (resolved.status_code, powered.status_code) in ((200, 409), (409, 201))
    loser = powered if resolved.status_code == 200 else resolved
    assert loser.json()["error"]["code"] == "VERSION_CONFLICT"
    if resolved.status_code == 200:
        assert runtime(run_id) == before_host and ticket(client, path)["status"] == "resolved"
    else:
        assert runtime(run_id)["system_power"] == "OFF" and ticket(client, path)["status"] == "in_progress"
        denied(client, path, auth, "POST_VERIFICATION_REQUIRED")


def test_resolve_race_with_physical_replacement(exercise):
    client, path, auth, run_id = exercise
    ready_to_replace(client, path, auth)
    resolved, replaced = race(lambda: resolve(client, path, auth), lambda: post(client, path, auth, REPLACE, GOOD))
    assert (resolved.status_code, replaced.status_code) == (409, 201)
    assert resolved.json()["error"]["code"] in {"POST_RESOLVE_PRECONDITION_FAILED", "VERSION_CONFLICT"}
    assert ticket(client, path)["status"] == "in_progress" and len(runtime(run_id)["hardware"]["replacement_history"]) == 1
    assert not summary(client, path)["evidence"]


def test_client_flags_and_foreign_round_evidence_cannot_resolve(exercise, clones):
    client, path, auth, run_id = exercise
    (actor, _), (other, other_id) = clones
    with TestClient(app) as outsider:
        outsider_auth = login(outsider, other)
        foreign_path = ticket_paths(outsider, other_id)["in_progress"]
        repair(client, path, auth)
        receipts = observe(client, path, auth)
        memo(client, path, auth)
        assert resolve(outsider, foreign_path, outsider_auth, post_verification=summary(client, path)).status_code == 422
        assert post(outsider, foreign_path, outsider_auth, OS, {"event_id": receipts[OS]["action_id"]}).status_code == 422
        assert post(outsider, foreign_path, outsider_auth, OS, status="PASS").status_code == 422
        assert not summary(outsider, foreign_path)["evidence"] and resolve(outsider, path, outsider_auth, 1).status_code == 404
        operating = f"/api/v1/tickets/{ticket(client, path)['id']}/transitions"
        assert outsider.post(operating, headers=outsider_auth, json={
            "expected_version": 1, "to_status": "resolved", "reason": "직접 요청", "resolution": "정상",
        }).status_code in (403, 404)
        denied(outsider, foreign_path, outsider_auth, "POST_VERIFICATION_REQUIRED")

    with Session(engine()) as db, db.begin():
        previous = db.get(SimulationRun, run_id, with_for_update=True)
        previous.status = "PAUSED"
        db.flush()
        scenario = db.get(Scenario, data.SCENARIO_ID)
        next_run = SimulationRun(id=uuid4(), scenario_id=scenario.id, user_id=actor[2], status="ACTIVE",
                                 started_at=previous.started_at, start_request_key="phase34-second-run",
                                 incoming_report_snapshot={})
        clone_seed(db, next_run, scenario)
        new_id = next_run.id
    new_path = ticket_paths(client, new_id)["in_progress"]
    assert not summary(client, new_path)["evidence"]
    denied(client, new_path, auth, "POST_VERIFICATION_REQUIRED")
