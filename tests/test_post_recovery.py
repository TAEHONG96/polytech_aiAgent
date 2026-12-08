import asyncio
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.agent.tools import Toolbox
from app.auth import password_hasher
from app.db import engine
from app.knowledge import routes as knowledge
from app.knowledge.documents import register_sop
from app.knowledge.embedding import EMBEDDING_DIM, FakeEmbedder
from app.knowledge.indexing import process_next
from app.knowledge.models import IndexJob, IndexStatus, KnowledgeChunk, SopDocument
from app.models import Ticket, User
from app.simulation.models import (
    Scenario, ScenarioHost, ScenarioIncident, ScenarioShiftSlot, ScenarioTicketTemplate, SimulationRun, SimulationRunHost,
)
from app.simulation.routes import clone_seed
from main import app
from test_simulation import POSTGRES, login, start
from app.simulation import post_recovery_data as data
from app.simulation.seed_post_recovery import sop_sources
from tests.qa_seed_post_recovery import DATABASE, requeue_sops, seed

PAYLOAD = {"scenario_key": data.KEY, "scenario_version": data.VERSION}
PRIVATE = ("post_recovery_truth", "POST_SPD_READ_FAILURE", "DIMM_A1_DEFECTIVE", "MEM-00501",
           "MEM-00421", "approved_spare_ids", "cached_module_ids")


def assert_no_answer(text, *, observed_history=False):
    for token in PRIVATE:
        if token == "MEM-00421" and observed_history:
            continue
        assert token not in text


def test_post_content_contract():
    slots = data.slots()
    assert {row["slot"] for row in slots} == {f"{ch}{i}" for ch in "ABCDEFGH" for i in range(2)}
    assert sum(row["capacity_gib"] for row in slots) == 256
    for cpu, channels in enumerate(("ABCD", "EFGH")):
        assert len([row for row in slots if row["cpu"] == cpu and row["channel"] in channels]) == 8

    shifts = list(data.shift_slots())
    assert [slot["crew_code"] for slot in shifts] == ["A", "B", "C"]
    assert [slot["shift_type"] for slot in shifts] == ["NIGHT", "DAY", "NIGHT"]
    assert shifts[0]["ends_at"] == shifts[1]["starts_at"] == data.START
    assert shifts[1]["ends_at"] == shifts[2]["starts_at"]
    assert all(slot["ends_at"] - slot["starts_at"] == timedelta(hours=12) for slot in shifts)

    fault = data.private_content()
    assert fault["installed_module_ids"]["A0"] == "MEM-00080"
    assert fault["cached_module_ids"]["A1"] == "MEM-00081"
    assert fault["installed_module_ids"]["A1"] == "MEM-00421"
    assert len(set(fault["installed_module_ids"].values())) == 16
    expected = (set(), {"capacity_gib"}, {"rated_mt_s", "timing"}, {"rank"}, {"timing"})
    for spare, difference in zip(fault["spare_dimms"], expected, strict=True):
        assert {key for key, value in data.dimm_spec().items() if spare[key] != value} == difference
        assert spare["available"] is True

    sops = list(sop_sources())
    assert len({filename for _, _, filename, _ in sops}) == 6
    for (_, title, _, original) in sops:
        assert data.PROFILE in title and f"v{data.VERSION}" in title
        assert_no_answer(original.decode())
    hosts = {row["host_key"]: row for row in data.hosts()}
    approval = data.configuration()["work_approval"]
    assert approval["asset"] == hosts[approval["host_key"]]["initial_state"]["asset"]
    assert approval["ticket_key"] == data.BOOT_TICKET
    for host in hosts.values():
        assert_no_answer(str(host["initial_state"]))


@pytest.fixture(scope="module")
def owner():
    if engine().url.database != DATABASE:
        pytest.skip(f"Requires the dedicated {DATABASE} database.")
    owner = create_engine(engine().url.set(username="postgres", password=os.environ["TEST_DB_OWNER_PASSWORD"]))
    try:
        yield owner
    finally:
        owner.dispose()


@pytest.fixture(scope="module")
def accounts(owner):
    password = "synthetic-phase31-password"
    hashed = password_hasher.hash(password)
    actors = [(f"phase31-{uuid4().hex}", password, uuid4()) for _ in range(3)]
    with Session(owner) as db, db.begin():
        db.add_all(User(id=uid, username=name, password_hash=hashed, display_name=name,
                        is_active=True, role="trainee", created_at=datetime.now(timezone.utc))
                   for name, _, uid in actors)
    return actors


def original_rows(owner, legacy_run_id):
    with Session(owner) as db:
        scenarios = select(Scenario.id).where(Scenario.is_published.is_(True))
        rows = {
            model.__tablename__: db.execute(select(model.__table__).where(model.scenario_id.in_(scenarios))
                                            .order_by(model.id)).all()
            for model in (ScenarioShiftSlot, ScenarioHost, ScenarioTicketTemplate)
        }
        rows["scenarios"] = db.execute(select(Scenario.__table__).where(Scenario.is_published.is_(True))
                                       .order_by(Scenario.id)).all()
        rows["legacy_run"] = db.execute(select(SimulationRun.__table__)
                                         .where(SimulationRun.id == legacy_run_id)).all()
        rows["legacy_tickets"] = db.execute(select(Ticket.__table__).where(Ticket.simulation_run_id == legacy_run_id)
                                             .order_by(Ticket.id)).all()
        return rows


@pytest.fixture(scope="module")
def seeded(owner, accounts, tmp_path_factory):
    operator = os.environ.get("APP_AUTH_USERNAME", "demo")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("APP_ENV", "simulation")
        patch.setenv("SOP_STORAGE_DIR", str(tmp_path_factory.mktemp("phase31-originals")))
        patch.setattr(knowledge, "worker_query_vector", lambda query, profile: FakeEmbedder().query(query))
        with TestClient(app) as legacy:
            auth = login(legacy, accounts[2])
            launched = start(legacy, auth)
            assert launched.status_code == 201, launched.text
            legacy_path = launched.headers["Location"]
        legacy_id = UUID(legacy_path.rsplit("/", 1)[1])
        before = original_rows(owner, legacy_id)
        with Session(owner) as db:
            actor = db.scalar(select(User.id).where(User.username == operator))
            legacy_doc, _ = register_sop(db, actor_id=actor, filename=f"legacy-{uuid4()}.md",
                                         content_type="text/markdown", payload=b"# Legacy training reference\n\nOld profile.",
                                         title="Legacy training reference")
            legacy_doc.training_approved = True
            legacy_sop = legacy_doc.id
            db.commit()
        documents = seed(owner, operator)
        assert seed(owner, operator) == documents
        assert original_rows(owner, legacy_id) == before
        yield documents, legacy_path, legacy_sop


def request(client, method, path, expected=200, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == expected, response.text
    return response


def qa_clone(user_id):
    # Exercise the production clone function while the public start gate keeps the scenario unpublished.
    with Session(engine()) as db, db.begin():
        scenario = db.get(Scenario, data.SCENARIO_ID)
        assert not scenario.is_published
        run = SimulationRun(id=uuid4(), scenario_id=scenario.id, user_id=user_id, status="ACTIVE",
                            started_at=datetime.now(timezone.utc), start_request_key="phase31-qa",
                            incoming_report_snapshot={})
        clone_seed(db, run, scenario)
        return run.id


@POSTGRES
def test_draft_registration_idempotency_and_public_catalog(owner, accounts, seeded):
    documents, _, _ = seeded
    with Session(owner) as db:
        scenario = db.get(Scenario, data.SCENARIO_ID)
        assert not scenario.is_published
        assert scenario.virtual_start_at == data.START
        for model, expected in [(ScenarioShiftSlot, 3), (ScenarioHost, 3), (ScenarioTicketTemplate, 3), (ScenarioIncident, 4)]:
            assert db.scalar(select(func.count()).select_from(model).where(model.scenario_id == scenario.id)) == expected
        assert db.scalar(select(func.count()).select_from(SopDocument).where(
            SopDocument.training_scenario_id == scenario.id, SopDocument.training_approved.is_(True),
        )) == len(documents) == 6
        assert db.scalar(select(func.count()).select_from(SimulationRun).where(
            SimulationRun.scenario_id == scenario.id, SimulationRun.user_id == accounts[0][2],
        )) == 0

    with TestClient(app) as client:
        auth = login(client, accounts[0])
        catalog = request(client, "GET", "/api/v1/simulation").json()["available_scenarios"]
        assert all(item["scenario_key"] != data.KEY for item in catalog)
        assert any(item["scenario_key"] == "dco-basic" for item in catalog)
        denied = start(client, auth, scenario=PAYLOAD)
        assert denied.status_code == 404


@pytest.fixture(scope="module")
def qa_runs(accounts, seeded):
    return [qa_clone(account[2]) for account in accounts[:2]]


@POSTGRES
def test_cloned_draft_content_history_and_ownership(accounts, qa_runs):
    first_run, second_run = qa_runs
    a, b = [f"/api/v1/simulation-runs/{uid}" for uid in (first_run, second_run)]
    with TestClient(app) as alice, TestClient(app) as bob:
        auth = login(alice, accounts[0])
        bob_auth = login(bob, accounts[1])
        schedule = request(alice, "GET", a + "/schedule").json()["slots"]
        assert [row["crew_code"] for row in schedule] == ["A", "B", "C"]
        assert request(alice, "GET", a).json()["virtual_now"] == data.START.isoformat()
        host_list = request(alice, "GET", a + "/hosts")
        hosts = host_list.json()["items"]
        assert len(hosts) == 3
        assert_no_answer(host_list.text)
        assert "0x51" not in host_list.text
        with Session(engine()) as db, db.begin():
            first = db.get(SimulationRunHost, (first_run, data.identifier(data.PRIMARY_HOST)))
            first.state = {**first.state, "qa_marker": True}
        other = request(bob, "GET", b + "/hosts").json()["items"]
        assert hosts == other

        listed = request(alice, "GET", a + "/tickets")
        other_tickets = request(bob, "GET", b + "/tickets").json()["items"]
        tickets = listed.json()["items"]
        assert {(row["status"], row["severity"]) for row in tickets} == {
            ("in_progress", "P2"), ("open", "P3"), ("resolved", "P3"),
        }
        assert {row["id"] for row in tickets}.isdisjoint(row["id"] for row in other_tickets)
        incoming = request(alice, "GET", a + "/incoming-handover")
        assert "07:50 KST" in incoming.json()["summary"]
        assert {link["ticket_id"] for link in incoming.json()["tickets"]} == {row["id"] for row in tickets}
        main = f'{a}/tickets/{next(row["id"] for row in tickets if row["status"] == "in_progress")}'
        network = f'{a}/tickets/{next(row["id"] for row in tickets if row["status"] == "open")}'
        detail = request(alice, "GET", main)
        activity = request(alice, "GET", a + "/events")
        for response in (listed, incoming, detail, activity):
            assert_no_answer(response.text)
            assert "0x51" not in response.text
        assert len(detail.json()["related_sops"]) == 6
        history = request(alice, "GET", main + "/host-incidents")
        assert {row["incident_key"] for row in history.json()["items"]} == {row["incident_key"] for row in data.host_history()}
        assert_no_answer(history.text, observed_history=True)
        source = history.json()["items"][0]["source_url"]
        assert "MEM-00421" in request(alice, "GET", source).text
        request(alice, "GET", network + "/incident-sources/" + source.rsplit("/", 1)[1], 404)
        request(bob, "GET", source, 404)
        request(bob, "GET", main, 404)
        request(bob, "POST", a + "/knowledge/search", 404, headers=bob_auth, json={"query": "부팅"})
        request(alice, "POST", main + "/learning-evidence", 201, headers=auth, json={
            "kind": "HOST_HISTORY", "activity": "VIEWED", "source_id": source.rsplit("/", 1)[1],
        })


@POSTGRES
def test_sop_index_and_search_scopes(accounts, seeded, owner, qa_runs):
    documents, legacy_path, legacy_sop = seeded
    embedder = FakeEmbedder()
    for _ in range(40):
        if not process_next(embedder):
            break
    else:
        pytest.fail("Fake index queue did not drain")
    with Session(owner) as db:
        jobs = db.scalars(select(IndexJob).where(IndexJob.id.in_(documents.values()))).all()
        assert len(jobs) == 6
        assert all(row.status == IndexStatus.COMPLETED and row.indexed_profile == embedder.profile.fingerprint for row in jobs)
        chunks = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.source_id.in_(documents.values()))).all()
        assert {row.source_id for row in chunks} == set(documents.values())
        assert all(len(row.embedding) == EMBEDDING_DIM for row in chunks)
        assert_no_answer(" ".join(chunk.content for chunk in chunks))
        print(f"POST SOP index: {len(jobs)} completed, {len(chunks)} chunks, {EMBEDDING_DIM} dimensions; {embedder.profile.fingerprint}")
    run_id = qa_runs[0]
    post = f"/api/v1/simulation-runs/{run_id}"
    ids = {str(value) for value in documents.values()}
    operator = (os.environ.get("APP_AUTH_USERNAME", "demo"), os.environ.get("APP_BOOTSTRAP_PASSWORD", "local-demo-password"), None)
    with TestClient(app) as alice, TestClient(app) as legacy, TestClient(app) as ops:
        auth = login(alice, accounts[0])
        old_auth = login(legacy, accounts[2])
        op_auth = login(ops, operator)
        assert {item["id"] for item in request(alice, "GET", post + "/sops").json()["items"]} == ids
        main_ticket = next(row for row in request(alice, "GET", post + "/tickets").json()["items"]
                           if row["status"] == "in_progress")
        ticket_id = main_ticket["id"]
        searches = [
            (alice, post, auth, ids),
            (legacy, legacy_path, old_auth, {str(legacy_sop)}),
            (ops, "/api/v1", op_auth, {str(legacy_sop)}),
        ]
        for client, path, headers, expected in searches:
            found = request(client, "POST", path + "/knowledge/search", headers=headers,
                            json={"query": "POST SEL DIMM Legacy", "source_types": ["SOP"], "limit": 20})
            returned = {item["source_id"] for item in found.json()["results"]}
            assert expected <= returned
            if path != post:
                assert ids.isdisjoint(returned)
                visible = request(client, "GET", path + "/sops").json()["items"]
                assert ids.isdisjoint(item["id"] for item in visible)
            else:
                assert returned == ids
            assert_no_answer(found.text)
        query = {"query": "DIMM 교체 점검", "source_types": ["INCIDENT"], "ticket_id": ticket_id}
        found = request(alice, "POST", post + "/knowledge/search", headers=auth, json=query)
        assert len(found.json()["results"]) == 4
        assert_no_answer(found.text, observed_history=True)
        network_ticket = next(row for row in request(alice, "GET", post + "/tickets").json()["items"]
                              if row["status"] == "open")
        assert request(alice, "POST", post + "/knowledge/search", headers=auth, json={
            **query, "ticket_id": network_ticket["id"],
        }).json()["results"] == []

        new_id = str(documents["SOP-HW-001"])
        original = request(alice, "GET", post + f"/sops/{new_id}/original")
        assert "0x51" in original.text  # Generic firmware code table with no scenario-specific observation.
        assert_no_answer(original.text)
        for base, client in [(legacy_path, legacy), ("/api/v1", ops)]:
            request(client, "GET", base + f"/sops/{new_id}", 404)
            request(client, "GET", base + f"/sops/{new_id}/original", 404)
            request(client, "GET", base + f"/sops?cursor={new_id}", 422)
        request(alice, "GET", post + f"/sops/{legacy_sop}", 404)
        request(ops, "POST", f"/api/v1/sops/{new_id}/reindex", 404, headers=op_auth)
        upload = request(ops, "POST", "/api/v1/sops", 409, headers=op_auth,
                         files={"file": ("duplicate.md", original.content, "text/markdown")})
        assert new_id not in upload.text

        legacy_ticket = request(legacy, "GET", legacy_path + "/tickets").json()["items"][0]
        request(legacy, "POST", legacy_path + f"/tickets/{legacy_ticket['id']}/learning-evidence", 404,
                headers=old_auth, json={"kind": "SOP", "activity": "VIEWED", "source_id": new_id})
        tool = Toolbox(accounts[0][2], UUID(ticket_id), provider=embedder, run_id=run_id)
        result = asyncio.run(tool.execute("search_sop", {"query": "POST SEL DIMM", "limit": 5}))
        assert result.status == "ok", result
        worker_ids = {str(source.source_id) for source in tool.evidence.values()}
        assert len(worker_ids) == 5 and worker_ids <= ids
        assert_no_answer(str(result))
        blocked = Toolbox(accounts[1][2], UUID(ticket_id), provider=embedder, run_id=run_id)
        denied = asyncio.run(blocked.execute("search_sop", {"query": "POST", "limit": 5}))
        assert denied.payload == {"error": "TOOL_UNAUTHORIZED"}

    queued = requeue_sops(owner)
    assert set(queued) == ids and set(queued.values()) == {IndexStatus.PENDING}
    assert all(process_next(embedder) for _ in ids)
    with Session(owner) as db:
        assert db.scalar(select(func.count()).select_from(IndexJob).where(
            IndexJob.id.in_(documents.values()), IndexJob.status == IndexStatus.COMPLETED,
            IndexJob.indexed_profile == embedder.profile.fingerprint,
        )) == len(ids)
