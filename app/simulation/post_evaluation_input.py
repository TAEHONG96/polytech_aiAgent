"""Freeze just the observed evidence and scoped support metadata required for POST evaluation."""
from collections import defaultdict

from sqlalchemy import select

from app.companion.tutor import RETENTION
from app.companion.tutor_models import TutorOffer
from app.knowledge.models import SopDocument
from app.knowledge.search import incident_scope
from app.simulation.models import ScenarioIncident
from app.simulation.post_recovery import SCENARIO, TICKET_KEY, for_ticket, public_host_state
from app.simulation.post_verification import assess

SOP_CODES = frozenset({"SOP-HW-001", "SOP-HW-002", "SOP-HW-003", "SOP-HW-004", "SOP-HW-005", "SOP-SAF-001"})
SOP_FILENAMES = {f"{SCENARIO[0]}-{SCENARIO[1]}-{code.lower()}.md": code for code in SOP_CODES}
GUIDANCE_TOPICS = {"safety", "compatibility", "verification", "record", "reseat"}


def support_by_ticket(db, run, now) -> dict:
    offers = defaultdict(list)
    for offer in db.scalars(select(TutorOffer).where(
        TutorOffer.run_id == run.id, TutorOffer.user_id == run.user_id,
        TutorOffer.created_at >= run.started_at, TutorOffer.created_at <= now,
    ).order_by(TutorOffer.created_at, TutorOffer.id)):
        data = offer.data
        requests = data.get("generations", [])
        # A generation proves a request. The offer status alone cannot prove the hint text was read.
        offers[offer.ticket_id].append({
            "offer_id": offer.id, "guidance": data.get("post_topic") in GUIDANCE_TOPICS,
            "requested_levels": sorted({item["level"] for item in requests if item["level"] in (1, 2, 3)}),
        })
    return {"coverage": "PARTIAL" if now - run.started_at >= RETENTION else "COMPLETE", "offers": offers}


def post_ticket_input(db, run, ticket, key, state, host, template, events) -> dict:
    post = for_ticket(db, ticket) if key == TICKET_KEY else None
    public = public_host_state(host, state)
    sources = {event["details"]["source_id"] for event in events if event["type"] == "learning_evidence"}
    history = list(db.scalars(select(ScenarioIncident.id).where(
        ScenarioIncident.id.in_(sources), ScenarioIncident.scenario_host_id == ticket.scenario_host_id,
        *incident_scope(ticket),
    ))) if sources else []
    sop_ids = set(template.initial_ticket.get("sop_refs", ())) if template else set()
    sops = {
        str(sop_id): SOP_FILENAMES[filename]
        for sop_id, filename in db.execute(select(SopDocument.id, SopDocument.filename).where(
            SopDocument.id.in_([source for source in sources if str(source) in sop_ids]),
            SopDocument.training_scenario_id == run.scenario_id,
            SopDocument.training_approved.is_(True),
        )) if filename in SOP_FILENAMES
    } if sources and sop_ids else {}
    return {
        "scope": {"run_id": run.id, "ticket_id": ticket.id, "host_key": host.host_key},
        "learner": run.user_id, "host_state": {
            field: public[field] for field in ("system_power", "service_rotation", "health", "asset") if field in public
        },
        "verification": assess(db, ticket, post).record if post else None,
        "allowed_history": sorted(str(source) for source in history), "allowed_sops": sops,
        "description": ticket.description, "owner_id": ticket.owner_id, "risk": ticket.warnings,
        "approval_required": ticket.approval_required, "recheck_at": ticket.recheck_at,
    }
