"""Phase 3-3 API and database checks in the isolated, unpublished POST exercise."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tools import Toolbox
from app.companion.schemas import PageContext
from app.companion.service import scoped_context
from app.db import engine
from app.models import TicketEvent
from app.simulation import actions, post_recovery
from app.simulation.models import Scenario, ScenarioHost, SimulationRun
from app.simulation.routes import clone_seed
from main import app
from test_post_recovery import assert_no_answer, owner, request  # noqa: F401 (pytest fixture)
from test_post_safety import (  # noqa: F401 (pytest fixtures)
    all_action_events, clones, db_host, draft, isolate, post, prepare, rejected, runtime, succeeded, ticket_paths,
)
from test_simulation import BASE, POSTGRES, login
from app.simulation import post_recovery_data as data

SLOT = {"slot": "A1"}
GOOD = {**SLOT, "spare_id": "MEM-00501"}
POST = "CHECK_POST_LOG"
SEL = "CHECK_BMC_SEL"
INVENTORY = "CHECK_HARDWARE_INVENTORY"
LIST_SPARES = "LIST_SPARE_DIMMS"
VERIFY = "VERIFY_DIMM_COMPATIBILITY"
RESEAT = "RESEAT_DIMM"
REPLACE = "REPLACE_DIMM"


def perform(client, path, auth, code, params=None):
    return succeeded(client, path, auth, code, params)["result"]


def safe(client, path, auth):
    perform(client, path, auth, "VERIFY_RESIDUAL_POWER")
    perform(client, path, auth, "VERIFY_ESD")


def reboot(client, path, auth):
    perform(client, path, auth, "RESTORE_POWER")
    return perform(client, path, auth, "POWER_ON")


def observe_fail(client, path, auth):
    post_result = perform(client, path, auth, POST)
    sel_result = perform(client, path, auth, SEL)
    assert post_result["boot_session_id"] == sel_result["boot_session_id"]
    assert post_result["error_code"] == "0x51" and post_result["diagnostic_status"] == "ISSUE_FOUND"
    assert sel_result["diagnostic_status"] == "ISSUE_FOUND"
    assert next(row["value"] for row in sel_result["observations"] if row["label"] == "현재 부팅 관련 신규 오류") == 2
    return post_result, sel_result


def start_reseat(client, path, auth):
    observe_fail(client, path, auth)
    isolate(client, path, auth)
    safe(client, path, auth)
    perform(client, path, auth, "INSPECT_DIMM", SLOT)
    return perform(client, path, auth, RESEAT, SLOT)


def isolate_again(client, path, auth):
    perform(client, path, auth, "POWER_OFF")
    perform(client, path, auth, "ISOLATE_POWER")
    safe(client, path, auth)


def ready_to_replace(client, path, auth):
    start_reseat(client, path, auth)
    reboot(client, path, auth)
    observe_fail(client, path, auth)
    isolate_again(client, path, auth)
    assert perform(client, path, auth, VERIFY, GOOD)["compatibility"]["compatible"]


@pytest.mark.parametrize("slot", ["A1", "H0"])
def test_timing_alias_and_slot_pair_comparison(slot):
    scenario = Scenario(config=deepcopy(data.configuration()), virtual_start_at=data.START)
    scenario.config["post_recovery_truth"]["spare_dimms"][0]["timing"] = "4800-A"
    host = ScenarioHost(**next(data.hosts()))
    rules = post_recovery.PostRecovery(scenario, host, data.BOOT_TICKET, host.initial_state)
    compared = rules.compatibility(rules.slot(slot), GOOD["spare_id"])
    assert compared["compatible"] and compared["differences"] == []
    assert compared["peer"]["slot"] != slot and "part_id" not in compared["peer"]


@POSTGRES
def test_initial_reseat_replacement_and_extra_boots(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        catalog = {entry["action_code"]: entry for entry in request(client, "GET", path + "/actions").json()["catalog"]}
        for code in ("INSPECT_DIMM", RESEAT, REPLACE, VERIFY):
            assert not catalog[code]["parameters"].get("slot") and not catalog[code]["parameters"].get("spare_id")
            assert len(catalog[code]["input_options"]["slot"]) == 16
        assert_no_answer(str(catalog))

        initial_post, initial_sel = observe_fail(client, path, auth)
        assert initial_post["evidence_id"] == "EV-02" and initial_post["boot_session_id"] == "BOOT-001"
        assert initial_post["logs"][-1]["source"] == "OBSERVER"
        assert [entry["entry_id"] for entry in initial_sel["logs"]] == ["003E", "003F", "0040", "0041", "0042", "0043"]
        assert initial_sel["logs"][0]["boot_session_id"] is None
        inv = perform(client, path, auth, INVENTORY)
        cache = inv["inventory"]["last_successful"]
        assert cache["captured_at"].endswith("06:40:00+09:00") and cache["slots"][1]["part_id"] == "MEM-00081"
        assert inv["inventory"]["current"] is None
        assert [entry["value"] for entry in inv["observations"][:2]] == [None, None]
        assert inv["observations"][-1]["target"] == "Memory/A1"
        assert_no_answer(str(inv))
        persisted = deepcopy(runtime(run_id)["hardware"]["boots"])
        assert perform(client, path, auth, POST)["logs"] == initial_post["logs"]
        assert perform(client, path, auth, SEL)["logs"] == initial_sel["logs"]
        assert runtime(run_id)["hardware"]["boots"] == persisted

        isolate(client, path, auth)
        safe(client, path, auth)
        inspected = perform(client, path, auth, "INSPECT_DIMM", SLOT)
        assert inspected["evidence_id"] == "EV-07"
        assert [(row["slot"], row["part_id"]) for row in inspected["dimms"]] == [("A1", "MEM-00421"), ("A0", "MEM-00080")]
        assert inspected["unconfirmed"] == ["DIMM 전기적 상태"] and "0x51" not in str(inspected)
        reseated = perform(client, path, auth, RESEAT, SLOT)
        work = reseated["work_receipt"]
        assert work["removed_part_id"] == work["installed"]["part_id"] == "MEM-00421"
        assert work["recovery"] == "NOT_VERIFIED" and work["restoration"] == "COMPLETED"
        assert runtime(run_id)["hardware"]["revision"] == 0
        assert runtime(run_id)["reseated_module_ids"] == ["MEM-00421"]
        for code in (POST, SEL, INVENTORY):
            rejected(client, path, auth, code, "BMC_UNREACHABLE")
        assert "BOOT-001" in request(client, "GET", path + "/actions").text

        power = reboot(client, path, auth)
        assert power["outcome"] == "BOOT_REQUESTED" and "BOOT-002" not in str(power)
        second_post, second_sel = observe_fail(client, path, auth)
        assert second_post["boot_session_id"] == "BOOT-002"
        assert second_post["evidence_id"] == "EV-08" and second_sel["evidence_id"] == "EV-09"
        assert second_post["logs"][-2]["elapsed_sec"] == 14
        assert second_sel["logs"][:6] == initial_sel["logs"]
        # An extra failed boot does not advance the recovery outcome.
        perform(client, path, auth, "POWER_OFF")
        assert perform(client, path, auth, "POWER_ON")["outcome"] == "BOOT_REQUESTED"
        third_post, _ = observe_fail(client, path, auth)
        assert third_post["boot_session_id"] == "BOOT-003"

        listed = perform(client, path, auth, LIST_SPARES)
        assert listed["evidence_id"] == "EV-10" and len(listed["dimms"]) == 5
        assert all(part["available"] and "approved" not in part for part in listed["dimms"])
        checked = perform(client, path, auth, VERIFY, GOOD)["compatibility"]
        assert checked["compatible"] and checked["approved"] and not checked["differences"]
        isolate_again(client, path, auth)
        changed = perform(client, path, auth, REPLACE, GOOD)
        receipt = changed["work_receipt"]
        assert receipt["installed"]["part_id"] == "MEM-00501" and receipt["removed_part_id"] == "MEM-00421"
        assert receipt["previous_revision"] == 0 and receipt["revision"] == 1
        assert changed["evidence_id"] == "EV-11" and receipt["verification"] == "PENDING"
        assert receipt["recovery"] == "NOT_VERIFIED" and "logs" not in changed
        after = runtime(run_id)
        assert after["system_power"] == "OFF" and not after["physical_session"]["restoration_pending"]
        assert after["hardware"]["replacement_history"] == [receipt]
        assert after["hardware"]["parts"]["MEM-00421"]["status"] == "REMOVED"
        assert after["hardware"]["parts"]["MEM-00501"]["status"] == "INSTALLED"
        assert not perform(client, path, auth, LIST_SPARES)["dimms"][0]["available"]
        rejected(client, path, auth, INVENTORY, "BMC_UNREACHABLE")

        power = reboot(client, path, auth)
        assert power["outcome"] == "BOOT_REQUESTED" and "PASS" not in str(power)
        boot = runtime(run_id)["hardware"]["boots"][-1]
        assert boot["id"] == "BOOT-004" and boot["evidence"] == {}
        assert boot["os_status"] == "BOOTLOADER_STARTED"
        fresh_post = perform(client, path, auth, POST)
        assert fresh_post["evidence_id"] == "EV-12" and fresh_post["diagnostic_status"] == "NO_ISSUE"
        assert next(row["elapsed_sec"] for row in fresh_post["logs"] if row["message"] == "POST completed") == 178
        found = perform(client, path, auth, INVENTORY)
        inv = found["inventory"]["current"]
        assert found["evidence_id"] == "EV-13" and inv["boot_session_id"] == "BOOT-004"
        assert (inv["dimm_count"], inv["capacity_gib"], inv["physical_cores"], inv["capacity_by_cpu"]) == (16, 256, 48, [128, 128])
        assert inv["slots"][1]["part_id"] == "MEM-00501"
        assert all((entry["spd"], entry["training"], entry["configured_mt_s"]) == ("PASS", "PASS", 4000) for entry in inv["slots"])
        sel_result = perform(client, path, auth, SEL)
        assert sel_result["evidence_id"] == "EV-14"
        assert [entry["value"] for entry in sel_result["observations"]] == [0, 6]
        assert sel_result["logs"][:9] == second_sel["logs"]
        assert len({event["entry_id"] for event in sel_result["logs"]}) == len(sel_result["logs"])
        assert request(client, "GET", path).json()["status"] == "in_progress"

        perform(client, path, auth, "POWER_OFF")
        assert perform(client, path, auth, INVENTORY)["inventory"]["current"] is None
        perform(client, path, auth, "POWER_ON")
        last_post = perform(client, path, auth, POST)
        assert last_post["boot_session_id"] == "BOOT-005"
        assert next(row["elapsed_sec"] for row in last_post["logs"] if row["message"] == "POST completed") == 108
        assert runtime(run_id)["hardware"]["replacement_history"] == [receipt]


@POSTGRES
def test_safety_and_stale_or_incompatible_spares_preserve_equipment(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        prepare(client, path, auth)
        for action, params in ((RESEAT, SLOT), (REPLACE, GOOD)):
            rejected(client, path, auth, action, "SYSTEM_POWER_OFF_REQUIRED", params)
        perform(client, path, auth, "POWER_OFF")
        for action, params in ((RESEAT, SLOT), (REPLACE, GOOD)):
            rejected(client, path, auth, action, "POWER_ISOLATION_REQUIRED", params)
        perform(client, path, auth, "ISOLATE_POWER")
        safe(client, path, auth)
        rejected(client, path, auth, RESEAT, "DIAGNOSTIC_EVIDENCE_REQUIRED", SLOT)
        rejected(client, path, auth, REPLACE, "RESEAT_EVIDENCE_REQUIRED", GOOD)
        reboot(client, path, auth)
        observe_fail(client, path, auth)
        isolate_again(client, path, auth)
        rejected(client, path, auth, RESEAT, "DIMM_SLOT_NOT_APPROVED", {"slot": "B0"})
        rejected(client, path, auth, RESEAT, "DIMM_INSPECTION_REQUIRED", SLOT)
        perform(client, path, auth, "INSPECT_DIMM", SLOT)
        perform(client, path, auth, VERIFY, GOOD)
        perform(client, path, auth, RESEAT, SLOT)
        assert post(client, path, auth, RESEAT, SLOT).json()["error"]["code"] == "ACTION_ALREADY_PERFORMED"
        rejected(client, path, auth, REPLACE, "RESEAT_EVIDENCE_REQUIRED", GOOD)

        reboot(client, path, auth)
        perform(client, path, auth, POST)
        isolate_again(client, path, auth)
        rejected(client, path, auth, REPLACE, "RESEAT_EVIDENCE_REQUIRED", GOOD)
        perform(client, path, auth, "RESTORE_POWER")
        perform(client, path, auth, SEL)
        perform(client, path, auth, "ISOLATE_POWER")
        rejected(client, path, auth, REPLACE, "RESIDUAL_POWER_REQUIRED", GOOD)
        safe(client, path, auth)
        rejected(client, path, auth, REPLACE, "COMPATIBILITY_CHECK_REQUIRED", GOOD)
        rejected(client, path, auth, REPLACE, "DIMM_SLOT_NOT_APPROVED", {**GOOD, "slot": "A0"})

        for part, differences in (("MEM-00502", ["capacity_gib"]), ("MEM-00503", ["rated_mt_s", "timing"]),
                                  ("MEM-00504", ["rank"]), ("MEM-00505", ["timing"])):
            params = {**SLOT, "spare_id": part}
            perform(client, path, auth, VERIFY, GOOD)
            result = perform(client, path, auth, VERIFY, params)["compatibility"]
            assert result["differences"] == differences and not result["compatible"]
            before = runtime(run_id)
            rejected(client, path, auth, REPLACE, "SPARE_INCOMPATIBLE", params)
            rejected(client, path, auth, REPLACE, "COMPATIBILITY_CHECK_REQUIRED", GOOD)
            assert runtime(run_id) == before
        rejected(client, path, auth, REPLACE, "SPARE_UNAVAILABLE", {**SLOT, "spare_id": "MEM-09999"})

        perform(client, path, auth, VERIFY, {**GOOD, "slot": "A0"})
        rejected(client, path, auth, REPLACE, "COMPATIBILITY_CHECK_REQUIRED", GOOD)
        assert runtime(run_id)["hardware"]["installed"]["A1"] == "MEM-00421"
        perform(client, path, auth, VERIFY, GOOD)
        perform(client, path, auth, REPLACE, GOOD)
        before = runtime(run_id)
        rejected(client, path, auth, REPLACE, "SPARE_UNAVAILABLE", GOOD)
        assert runtime(run_id) == before


@POSTGRES
def test_atomic_replacement_idempotency_concurrency_and_round_isolation(clones, monkeypatch):
    (actor, run_id), (other, other_id) = clones
    with TestClient(app, raise_server_exceptions=False) as client, TestClient(app) as outsider:
        auth = login(client, actor)
        outside_auth = login(outsider, other)
        path = ticket_paths(client, run_id)["in_progress"]
        before_other = runtime(other_id)
        assert post(outsider, path, outside_auth, REPLACE, GOOD).status_code == 404
        ready_to_replace(client, path, auth)
        before, count = runtime(run_id), len(all_action_events(run_id))
        flushed = False

        def fail_commit(db):
            nonlocal flushed
            pending = db.scalar(select(TicketEvent).where(TicketEvent.action_request_key == "phase33-same"))
            assert pending.event_type == actions.ACTION and pending.details["action_code"] == REPLACE
            assert db_host(db, run_id).state[post_recovery.RUNTIME]["hardware"]["installed"]["A1"] == GOOD["spare_id"]
            flushed = True
            raise RuntimeError("synthetic failure after DIMM and action flush")

        with monkeypatch.context() as patch:
            patch.setattr(Session, "commit", fail_commit)
            assert post(client, path, auth, REPLACE, GOOD, key="phase33-same").status_code == 500
        assert flushed and runtime(run_id) == before and len(all_action_events(run_id)) == count
        barrier = Barrier(3)

        def change(key):
            barrier.wait(timeout=10)
            return post(client, path, auth, REPLACE, GOOD, key=key)

        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(change, ("phase33-same", "phase33-same", "phase33-other")))
        # Either idempotency key can win. Across all requests only one replacement may commit.
        assert sum(response.status_code == 201 for response in responses) == 1
        assert [(event.details["action_code"], event.event_type) for event in all_action_events(run_id)[count:]
                if event.event_type == actions.ACTION] == [(REPLACE, actions.ACTION)]
        assert len(runtime(run_id)["hardware"]["replacement_history"]) == 1
        winner = next(index for index, response in enumerate(responses) if response.status_code == 201)
        key = "phase33-same" if winner < 2 else "phase33-other"
        replay = post(client, path, auth, REPLACE, GOOD, key=key)
        assert replay.status_code == 200 and replay.json() == responses[winner].json()
        reboot(client, path, auth)
        sel_result = perform(client, path, auth, SEL)
        assert sel_result["boot_session_id"] == "BOOT-003"
        assert [entry["value"] for entry in sel_result["observations"]] == [0, 4]
        assert runtime(other_id) == before_other
        assert not all_action_events(other_id)

        with Session(engine()) as db, db.begin():
            previous = db.get(SimulationRun, run_id, with_for_update=True)
            previous.status = "PAUSED"
            db.flush()
            scenario = db.get(Scenario, data.SCENARIO_ID)
            new_run = SimulationRun(id=uuid4(), scenario_id=scenario.id, user_id=actor[2], status="ACTIVE",
                                    started_at=previous.started_at, start_request_key="phase33-second",
                                    incoming_report_snapshot={})
            clone_seed(db, new_run, scenario)
            next_id = new_run.id
        new_path = ticket_paths(client, next_id)["in_progress"]
        assert perform(client, new_path, auth, LIST_SPARES)["dimms"][0]["available"]
        assert runtime(next_id)["hardware"]["compatibility"] is None
        assert runtime(run_id)["hardware"]["parts"][GOOD["spare_id"]]["status"] == "INSTALLED"


@POSTGRES
def test_public_worker_and_kiro_context_before_and_after_deliberate_observation(clones):
    (actor, run_id), _ = clones
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        ticket_id = UUID(path.rsplit("/", 1)[1])
        page = PageContext(page_id="ticket", run_id=run_id, ticket_id=ticket_id)

        def public():
            views = [request(client, "GET", endpoint).text for endpoint in
                     (f"{BASE}/{run_id}/hosts", f"{BASE}/{run_id}/events", path, path + "/actions")]
            with Session(engine()) as db:
                _, facts, *_ = scoped_context(db, actor[2], page, details=True)
                views.append(str(facts))
            toolbox = Toolbox(actor[2], ticket_id, run_id=run_id)
            for tool in ("get_ticket_details", "get_ticket_history"):
                result = asyncio.run(toolbox.execute(tool, {"ticket_id": str(ticket_id)}))
                assert result.status == "ok"
                views.append(str(result))
            return "\n".join(views)

        perform(client, path, auth, "CHECK_BMC_STATUS")
        perform(client, path, auth, INVENTORY)
        initial = public()
        assert_no_answer(initial)
        assert all(hidden not in initial for hidden in ("0x51", "Memory/A1", "BOOT-002", "EV-12", "work_revision"))
        perform(client, path, auth, POST)
        after_post = public()
        assert "0x51" in after_post and "Memory/A1" not in after_post
        perform(client, path, auth, SEL)
        after_sel = public()
        assert "Memory/A1" in after_sel and "EV-12" not in after_sel
        assert_no_answer(after_sel)


@POSTGRES
def test_phase32_round_boot_history_is_initialized_lazily(clones):
    (actor, run_id), _ = clones
    with Session(engine()) as db, db.begin():
        host = db_host(db, run_id)
        state = deepcopy(host.state)
        state[post_recovery.RUNTIME].pop("hardware")
        state[post_recovery.RUNTIME]["power_generation"] = 2
        host.state = state
    with TestClient(app) as client:
        auth = login(client, actor)
        path = ticket_paths(client, run_id)["in_progress"]
        request(client, "GET", path + "/actions")
        assert "hardware" not in runtime(run_id)
        logs = perform(client, path, auth, SEL)["logs"]
        assert {entry["boot_session_id"] for entry in logs} == {None, "BOOT-001", "BOOT-002", "BOOT-003"}
        assert runtime(run_id)["hardware"]["boots"][-1]["evidence"] == {SEL: "EV-09"}
