"""Phase 3-2 checks against unpublished clones in the disposable POST QA DB."""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tools import Toolbox
from app.auth import password_hasher
from app.companion.schemas import PageContext
from app.companion.service import scoped_context
from app.db import engine
from app.models import TicketEvent, User
from app.simulation import actions, post_recovery
from app.simulation.models import Scenario, ScenarioHost, SimulationRun, SimulationRunHost
from app.simulation.routes import clone_seed
from main import app
from test_post_recovery import assert_no_answer, owner, qa_clone, request
from test_simulation import BASE, POSTGRES, login
from app.simulation import post_recovery_data as data
from tests.qa_seed_post_recovery import seed

pytestmark = POSTGRES
TARGET = {"host_key": data.PRIMARY_HOST, "asset": "SIM-SRV-00312"}
APPROVAL = {"approval_id": "APR-POST-001"}
SLOT = {"slot": "B0"}


@pytest.fixture(scope="module")
def draft(owner, tmp_path_factory):
    with Session(owner) as db:
        existing = db.get(Scenario, data.SCENARIO_ID)
        if existing:
            assert existing.is_published is False
            return
    operator = os.environ.get("APP_AUTH_USERNAME", "demo")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOP_STORAGE_DIR", str(tmp_path_factory.mktemp("phase32-originals")))
        seed(owner, operator)


@pytest.fixture
def clones(owner, draft):
    password = "synthetic-phase32-password"
    hashed = password_hasher.hash(password)
    actors = [(f"phase32-{uuid4().hex}", password, uuid4()) for _ in range(2)]
    with Session(owner) as db, db.begin():
        db.add_all(User(id=uid, username=name, password_hash=hashed, display_name=name,
                        is_active=True, role="trainee", created_at=data.START)
                   for name, _, uid in actors)
    return [(actor, qa_clone(actor[2])) for actor in actors]


def ticket_paths(client, run_id):
    base = f"{BASE}/{run_id}"
    return {row["status"]: f"{base}/tickets/{row['id']}" for row in request(client, "GET", base + "/tickets").json()["items"]}


def post(client, path, auth, code, parameters=None, *, key=None, version=None, **extra):
    body = {"action_code": code, "parameters": parameters or {}, **extra}
    if version is not None:
        body["expected_version"] = version
    headers = {**auth, "Idempotency-Key": key or uuid4().hex}
    return client.post(path + "/actions", headers=headers, json=body)


def succeeded(client, path, auth, code, parameters=None, **kwargs):
    response = post(client, path, auth, code, parameters, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def rejected(client, path, auth, code, reason, parameters=None, **kwargs):
    response = post(client, path, auth, code, parameters, **kwargs)
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "ACTION_PRECONDITION_FAILED"
    assert error["details"]["reason_code"] == reason
    return error["details"]


def db_host(db, run_id, host_key=data.PRIMARY_HOST):
    return db.get(SimulationRunHost, (run_id, data.identifier(host_key)))


def host_state(run_id, host_key=data.PRIMARY_HOST):
    with Session(engine()) as db:
        return db_host(db, run_id, host_key).state


def runtime(run_id):
    return host_state(run_id)[post_recovery.RUNTIME]


def all_action_events(run_id):
    with Session(engine()) as db:
        return db.scalars(select(TicketEvent).where(
            TicketEvent.simulation_run_id == run_id,
            TicketEvent.event_type.in_((actions.ACTION, actions.REJECTED)),
        ).order_by(TicketEvent.event_sequence)).all()


def prepare(client, path, auth):
    for code, parameters in [("VERIFY_WORK_APPROVAL", APPROVAL), ("VERIFY_TARGET_ASSET", TARGET),
                             ("VERIFY_SERVICE_IMPACT", None)]:
        succeeded(client, path, auth, code, parameters)


def isolate(client, path, auth):
    prepare(client, path, auth)
    succeeded(client, path, auth, "POWER_OFF")
    succeeded(client, path, auth, "ISOLATE_POWER")


def test_new_runs_and_original_seed_are_independent(clones):
    (alice, first), (bob, second) = clones
    initial = runtime(first)
    assert initial == runtime(second)
    assert {field: value for field, value in initial.items() if field != "hardware"} == {
        "system_power": "ON", "psu_inputs": {"A": "CONNECTED", "B": "CONNECTED"}, "power_generation": 0,
        "approval": None, "target": None, "service_impact": None, "physical_session": None,
    }
    with TestClient(app) as client, TestClient(app) as other:
        auth = login(client, alice)
        login(other, bob)
        paths = ticket_paths(client, first)
        path = paths["in_progress"]
        assert {action["action_code"] for action in request(client, "GET", paths["open"] + "/actions").json()["catalog"]} == {
            "COMPARE_PORT_COUNTERS", "REQUEST_PEER_MEASUREMENT",
        }
        assert [action["action_code"] for action in request(client, "GET", paths["resolved"] + "/actions").json()["catalog"]] == [
            post_recovery.CONFIRM_PREVIOUS,
        ]
        assert post(client, paths["open"], auth, "VERIFY_WORK_APPROVAL", APPROVAL).status_code == 422
        assert not all_action_events(first)
        assert other.get(path + "/actions").status_code == 404
        untouched = host_state(first, data.NETWORK_HOST)
        isolate(client, path, auth)
        assert runtime(first)["physical_session"] and runtime(second) == initial
        assert host_state(first, data.NETWORK_HOST) == untouched
        assert post_recovery.RUNTIME not in host_state(first, data.MEMORY_HOST)
        with Session(engine()) as db, db.begin():
            previous = db.get(SimulationRun, first, with_for_update=True)
            previous.status = "PAUSED"
            db.flush()
            scenario = db.get(Scenario, data.SCENARIO_ID)
            new_run = SimulationRun(id=uuid4(), scenario_id=scenario.id, user_id=alice[2], status="ACTIVE",
                                    started_at=previous.started_at, start_request_key="phase32-second",
                                    incoming_report_snapshot={})
            clone_seed(db, new_run, scenario)
            next_id = new_run.id
        assert runtime(next_id) == initial
        assert runtime(first)["physical_session"] is not None
    with Session(engine()) as db:
        assert db.get(Scenario, data.SCENARIO_ID).is_published is False
        for host in data.hosts():
            assert db.get(ScenarioHost, host["id"]).initial_state == host["initial_state"]


def test_approval_target_and_service_are_scoped(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        rejected(client, path, auth, "VERIFY_WORK_APPROVAL", "WORK_APPROVAL_SCOPE_MISMATCH", {"approval_id": "APR-OTHER"})
        rejected(client, path, auth, "POWER_OFF", "WORK_APPROVAL_REQUIRED")
        succeeded(client, path, auth, "VERIFY_WORK_APPROVAL", APPROVAL)
        rejected(client, path, auth, "VERIFY_TARGET_ASSET", "TARGET_ASSET_MISMATCH", {**TARGET, "host_key": data.NETWORK_HOST})
        rejected(client, path, auth, "VERIFY_TARGET_ASSET", "TARGET_ASSET_MISMATCH", {**TARGET, "asset": "SIM-SRV-00205"})
        rejected(client, path, auth, "POWER_OFF", "TARGET_ASSET_REQUIRED")
        succeeded(client, path, auth, "VERIFY_TARGET_ASSET", TARGET)
        rejected(client, path, auth, "POWER_OFF", "SERVICE_IMPACT_REQUIRED")
        succeeded(client, path, auth, "VERIFY_SERVICE_IMPACT")
        before = runtime(run_id)
        with Session(engine()) as db, db.begin():
            host = db_host(db, run_id)
            host.state = {**host.state, "service_rotation": "IN_SERVICE"}
        rejected(client, path, auth, "POWER_OFF", "SERVICE_IMPACT_REQUIRED")
        assert runtime(run_id) == before


@pytest.mark.parametrize("field,value", [
    ("ticket_key", "INC-NET-002"), ("host_key", "compute-r02-s05"), ("asset", "SIM-SRV-00205"),
    ("scope", ["승인되지 않은 작업"]), ("granted_at", "2026-11-21T10:00:00+09:00"),
])
def test_invalid_server_approval_record_cannot_confirm(field, value):
    scenario = Scenario(config=deepcopy(data.configuration()), virtual_start_at=data.START)
    approval = scenario.config["work_approval"]
    approval[field] = value
    host = ScenarioHost(**next(data.hosts()))
    rules = post_recovery.PostRecovery(scenario, host, data.BOOT_TICKET, host.initial_state)
    assert rules.apply("VERIFY_WORK_APPROVAL", APPROVAL).code == "WORK_APPROVAL_SCOPE_MISMATCH"


def test_physical_work_requires_off_isolation_and_both_safety_checks(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        prepare(client, path, auth)
        rejected(client, path, auth, "INSPECT_DIMM", "SYSTEM_POWER_OFF_REQUIRED", SLOT)
        rejected(client, path, auth, "ISOLATE_POWER", "SYSTEM_POWER_OFF_REQUIRED")
        succeeded(client, path, auth, "POWER_OFF")
        rejected(client, path, auth, "INSPECT_DIMM", "POWER_ISOLATION_REQUIRED", SLOT)
        succeeded(client, path, auth, "CHECK_BMC_STATUS")
        succeeded(client, path, auth, "ISOLATE_POWER")
        assert runtime(run_id)["psu_inputs"] == {"A": "ISOLATED", "B": "ISOLATED"}
        assert UUID(runtime(run_id)["physical_session"]["id"])
        rejected(client, path, auth, "INSPECT_DIMM", "RESIDUAL_POWER_REQUIRED", SLOT)
        succeeded(client, path, auth, "VERIFY_ESD")
        rejected(client, path, auth, "INSPECT_DIMM", "RESIDUAL_POWER_REQUIRED", SLOT)

        with Session(engine()) as db, db.begin():
            host = db_host(db, run_id)
            snapshot = deepcopy(host.state)
            snapshot[post_recovery.RUNTIME]["physical_session"].pop("esd_verified_session")
            host.state = snapshot
        succeeded(client, path, auth, "VERIFY_RESIDUAL_POWER")
        rejected(client, path, auth, "INSPECT_DIMM", "ESD_REQUIRED", SLOT)
        succeeded(client, path, auth, "VERIFY_ESD")
        receipt = succeeded(client, path, auth, "INSPECT_DIMM", SLOT)
        assert receipt["result"]["observations"][0] == {"label": "점검 위치", "value": "CPU0 / B / B0"}
        assert [entry["slot"] for entry in receipt["result"]["dimms"]] == ["B0", "B1"]
        assert_no_answer(str(receipt))

        with Session(engine()) as db:
            host = db_host(db, run_id)
            scenario = db.get(Scenario, data.SCENARIO_ID)
            rules = post_recovery.PostRecovery(scenario, db.get(ScenarioHost, host.scenario_host_id),
                                              data.BOOT_TICKET, host.state)
            assert rules.physical_work_block(post_recovery.INSPECTION_SCOPE) is None
            assert rules.physical_work_block(post_recovery.RESEAT_SCOPE).code == "DIMM_TARGET_REQUIRED"
            assert rules.physical_work_block(post_recovery.RESEAT_SCOPE, installed_part_id="server-part-1") is None
            rules.state = {**rules.state, "reseated_module_ids": ["server-part-1"]}
            repeat = rules.physical_work_block(post_recovery.RESEAT_SCOPE, installed_part_id="server-part-1")
            assert repeat.code == "ACTION_ALREADY_PERFORMED" and not repeat.educational
            assert rules.physical_work_block(post_recovery.RESEAT_SCOPE, installed_part_id="server-part-2") is None
            assert rules.physical_work_block(post_recovery.REPLACEMENT_SCOPE) is None
            assert rules.physical_work_block("미승인 물리 작업").code == "WORK_APPROVAL_REQUIRED"


def test_bmc_access_and_observations_survive_power_cycle(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        initial = succeeded(client, path, auth, "CHECK_BMC_STATUS", key="original-bmc")
        isolate(client, path, auth)
        rejected(client, path, auth, "CHECK_BMC_STATUS", "BMC_UNREACHABLE")
        old = post(client, path, auth, "CHECK_BMC_STATUS", key="original-bmc")
        assert old.status_code == 200 and old.json() == initial
        activity = request(client, "GET", path + "/actions").json()["activity"]
        assert initial in activity
        succeeded(client, path, auth, "RESTORE_POWER")
        standby = succeeded(client, path, auth, "CHECK_BMC_STATUS")
        assert standby["result"]["observations"][0]["value"] == "OFF"
        turn_on = succeeded(client, path, auth, "POWER_ON")
        assert turn_on["result"]["outcome"] == "BOOT_REQUESTED"
        assert runtime(run_id)["system_power"] == "ON" and runtime(run_id)["power_generation"] == 1
        assert all(evt not in str(turn_on) for evt in ("boot_session_id", "0x51", "logs"))


def test_restore_reisolate_and_reject_prior_session_flags(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        isolate(client, path, auth)
        succeeded(client, path, auth, "VERIFY_RESIDUAL_POWER")
        succeeded(client, path, auth, "VERIFY_ESD")
        prior = runtime(run_id)
        rejected(client, path, auth, "POWER_ON", "POWER_RESTORE_REQUIRED")
        assert runtime(run_id) == prior

        with Session(engine()) as db, db.begin():
            host = db_host(db, run_id)
            snapshot = deepcopy(host.state)
            snapshot[post_recovery.RUNTIME]["physical_session"]["restoration_pending"] = True
            host.state = snapshot
        pending = runtime(run_id)
        rejected(client, path, auth, "RESTORE_POWER", "RESTORATION_REQUIRED")
        assert runtime(run_id) == pending
        with Session(engine()) as db, db.begin():
            host = db_host(db, run_id)
            host.state = {**host.state, post_recovery.RUNTIME: prior}

        succeeded(client, path, auth, "RESTORE_POWER")
        restored = runtime(run_id)
        assert restored["physical_session"] is None
        assert restored["psu_inputs"] == {"A": "CONNECTED", "B": "CONNECTED"}
        assert all(restored[key] == prior[key] for key in ("approval", "target", "service_impact"))
        rejected(client, path, auth, "INSPECT_DIMM", "POWER_ISOLATION_REQUIRED", SLOT)
        succeeded(client, path, auth, "ISOLATE_POWER")
        new = runtime(run_id)["physical_session"]
        assert new["id"] != prior["physical_session"]["id"] and len(new) == 2

        with Session(engine()) as db, db.begin():
            host = db_host(db, run_id)
            snapshot = deepcopy(host.state)
            for field in ("residual_verified_session", "esd_verified_session"):
                snapshot[post_recovery.RUNTIME]["physical_session"][field] = prior["physical_session"][field]
            host.state = snapshot
        rejected(client, path, auth, "INSPECT_DIMM", "RESIDUAL_POWER_REQUIRED", SLOT)
        succeeded(client, path, auth, "VERIFY_RESIDUAL_POWER")
        rejected(client, path, auth, "INSPECT_DIMM", "ESD_REQUIRED", SLOT)
        succeeded(client, path, auth, "VERIFY_ESD")
        succeeded(client, path, auth, "INSPECT_DIMM", SLOT)


def test_rejected_action_is_durable_but_unauthorized_malformed_and_stale_requests_are_not_audited(clones):
    (actor, run_id), (outsider, _second) = clones
    before = host_state(run_id)
    with TestClient(app) as client, TestClient(app) as unauthorized, TestClient(app) as other:
        auth = login(client, actor)
        outside_auth = login(other, outsider)
        path = ticket_paths(client, run_id)["in_progress"]
        assert post(unauthorized, path, {}, "POWER_OFF").status_code in (401, 403)
        assert post(other, path, outside_auth, "POWER_OFF").status_code == 404
        assert post(client, path, auth, "POWER_OFF", {"residual": "true"}).status_code == 422
        assert post(client, path, auth, "POWER_OFF", safety_ready=True).status_code == 422
        version = request(client, "GET", path).json()["version"]
        assert post(client, path, auth, "POWER_OFF", version=version - 1).json()["error"]["code"] == "VERSION_CONFLICT"
        assert not all_action_events(run_id)

        details = rejected(client, path, auth, "POWER_OFF", "WORK_APPROVAL_REQUIRED", key="blocked", version=version)
        assert rejected(client, path, auth, "POWER_OFF", "WORK_APPROVAL_REQUIRED", key="blocked", version=version) == details
        reuse = post(client, path, auth, "POWER_ON", key="blocked", version=version)
        assert reuse.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
        audit, = all_action_events(run_id)
        assert str(audit.id) == details["action_id"] and audit.ticket_version == version + 1
        assert audit.details["state_changed"] is False
        assert audit.details["scope"] == {"host_key": data.PRIMARY_HOST, "ticket_key": data.BOOT_TICKET}
        assert audit.event_type == "action_rejected" and host_state(run_id) == before
        timeline = request(client, "GET", f"{BASE}/{run_id}/events").json()["items"]
        public = next(event for event in timeline if event["id"] == str(audit.id))["payload"]
        assert "_post_evaluation" not in public
        assert audit.details["_post_evaluation"] == {"parameters": {}, "physical_session_id": None}
        assert {**public, "_post_evaluation": audit.details["_post_evaluation"]} == audit.details
        history = request(client, "GET", path + "/actions").json()["activity"]
        assert history[-1]["kind"] == "REJECTION"


def test_concurrent_isolation_and_failed_event_write_are_atomic(clones, monkeypatch):
    (actor, run_id), _ = clones
    with TestClient(app, raise_server_exceptions=False) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        prepare(client, path, auth)
        succeeded(client, path, auth, "POWER_OFF")

        def parallel(keys, version=None):
            barrier = Barrier(len(keys))

            def perform(key):
                barrier.wait(timeout=10)
                return post(client, path, auth, "ISOLATE_POWER", key=key, version=version)

            with ThreadPoolExecutor(max_workers=len(keys)) as pool:
                return list(pool.map(perform, keys))

        version = request(client, "GET", path).json()["version"]
        responses = parallel(["same-isolate", "same-isolate"], version)
        assert sorted(r.status_code for r in responses) == [200, 201]
        assert responses[0].json() == responses[1].json()
        first_session = runtime(run_id)["physical_session"]
        assert sorted(r.status_code for r in parallel(["dup-a", "dup-b"])) == [409, 409]
        assert runtime(run_id)["physical_session"] == first_session
        assert all(event.event_type == actions.ACTION for event in all_action_events(run_id))

        succeeded(client, path, auth, "RESTORE_POWER")
        version = request(client, "GET", path).json()["version"]
        responses = parallel(["new-a", "new-b"], version)
        assert sorted(r.status_code for r in responses) == [201, 409]
        assert next(r for r in responses if r.status_code == 409).json()["error"]["code"] == "VERSION_CONFLICT"
        before, count = runtime(run_id), len(all_action_events(run_id))

        commit_reached = False

        def fail_commit(db):
            nonlocal commit_reached
            pending = db.scalar(select(TicketEvent).where(
                TicketEvent.simulation_run_id == run_id, TicketEvent.action_request_key == "retry-restore",
            ))
            assert pending is not None and pending.event_type == actions.ACTION
            assert db_host(db, run_id).state[post_recovery.RUNTIME]["physical_session"] is None
            commit_reached = True
            raise RuntimeError("synthetic commit failure")

        with monkeypatch.context() as patch:
            patch.setattr(Session, "commit", fail_commit)
            response = post(client, path, auth, "RESTORE_POWER", key="retry-restore")
            assert response.status_code == 500
        assert commit_reached
        assert runtime(run_id) == before and len(all_action_events(run_id)) == count
        succeeded(client, path, auth, "RESTORE_POWER", key="retry-restore")
        assert runtime(run_id)["physical_session"] is None


def test_public_and_worker_views_do_not_expose_runtime_or_unobserved_fault(clones):
    (actor, run_id), (outsider, _second) = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        ticket_id = UUID(path.rsplit("/", 1)[1])
        isolate(client, path, auth)
        session_id = runtime(run_id)["physical_session"]["id"]
        with Session(engine()) as db, db.begin():
            host = db_host(db, run_id)
            host.state = {**host.state, "error_code": "0x51", "private_future_logs": ["hidden"]}
        for suffix in (f"{BASE}/{run_id}/hosts", f"{BASE}/{run_id}/events", path, path + "/actions", path + "/operations"):
            response = request(client, "GET", suffix)
            assert_no_answer(response.text)
            assert all(secret not in response.text for secret in (session_id, "0x51", "private_future_logs", "power_generation"))
        views = request(client, "GET", f"{BASE}/{run_id}/hosts").json()["items"]
        public = next(row["state"] for row in views if row["host_key"] == data.PRIMARY_HOST)
        assert not public["bmc_reachable"] and public["psu_inputs"] == {"A": "ISOLATED", "B": "ISOLATED"}

    with Session(engine()) as db:
        _, facts, *_ = scoped_context(db, actor[2], PageContext(page_id="ticket", run_id=run_id, ticket_id=ticket_id),
                                      details=True)
        assert facts[-1]["ticket"]["observed_error"] == ""
        assert_no_answer(str(facts))
        assert session_id not in str(facts)
    toolbox = Toolbox(actor[2], ticket_id, run_id=run_id)
    for tool in ("get_ticket_details", "get_ticket_history"):
        result = asyncio.run(toolbox.execute(tool, {"ticket_id": str(ticket_id)}))
        assert result.status == "ok"
        assert all(secret not in str(result) for secret in (session_id, "0x51", "private_future_logs"))
    other = Toolbox(outsider[2], ticket_id, run_id=run_id)
    result = asyncio.run(other.execute("get_ticket_details", {"ticket_id": str(ticket_id)}))
    assert result.status == "rejected"


def test_phase31_clone_without_runtime_initializes_on_write(clones):
    (actor, run_id), _ = clones
    with Session(engine()) as db, db.begin():
        host = db_host(db, run_id)
        host.state = {key: value for key, value in host.state.items() if key != post_recovery.RUNTIME}
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        succeeded(client, path, auth, "CHECK_BMC_STATUS")
        assert post_recovery.RUNTIME not in host_state(run_id)
        isolate(client, path, auth)
        assert runtime(run_id)["power_generation"] == 0
        assert runtime(run_id)["physical_session"] is not None
