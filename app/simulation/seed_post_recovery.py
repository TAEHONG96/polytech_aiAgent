"""Install the synthetic POST recovery exercise and its SOP originals."""

import hashlib
import json
import os
import re
from pathlib import Path

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.db import engine
from app.knowledge.documents import original_path, register_sop
from app.knowledge.embedding import FakeEmbedder
from app.knowledge.models import SopDocument
from app.models import User
from app.settings import settings
from app.simulation.models import Scenario, ScenarioHost, ScenarioIncident, ScenarioShiftSlot, ScenarioTicketTemplate
from app.simulation import post_recovery_data as data

SOP_PATH = Path(__file__).resolve().parents[2] / "docs/post-recovery/02_SOP.md"


def sop_sources():
    source = SOP_PATH.read_text(encoding="utf-8")
    headings = list(re.finditer(r"^# (SOP-[A-Z]+-\d{3})\. (.+)$", source, re.MULTILINE))
    if tuple(match[1] for match in headings) != data.SOP_CODES:
        raise ValueError("Expected the six approved POST scenario SOP sections, in order.")
    for match in headings:
        code, topic = match.groups()
        body = source[match.end():].partition("\n---\n")[0].strip()
        title = f"{code}. {topic} · {data.PROFILE} v{data.VERSION}"
        payload = (
            f"# {title}\n\n"
            f"승인된 교육용 SOP · 합성 장비 · 적용 프로파일 {data.PROFILE} · 버전 {data.VERSION}\n\n"
            "담당 DCO Hardware. 실제 장비는 제조사 및 사업장 승인 절차를 우선합니다.\n\n"
            f"{body}\n"
        ).encode()
        yield code, title, f"{data.KEY}-{data.VERSION}-{code.lower()}.md", payload


def require_match(row, expected, label):
    if row is None or any(getattr(row, key) != value for key, value in expected.items()):
        raise ValueError(f"Seed collision or content drift: {label}")


def ensure_sops(db, actor):
    ids = {}
    for code, title, filename, payload in sop_sources():
        digest = hashlib.sha256(payload).hexdigest()
        rows = list(db.scalars(select(SopDocument).where(or_(
            SopDocument.filename == filename, SopDocument.content_sha256 == digest,
        ))))
        if not rows:
            doc, _ = register_sop(db, actor_id=actor, filename=filename, content_type="text/markdown",
                                  payload=payload, title=title, training_scenario_id=data.SCENARIO_ID)
        else:
            if len(rows) != 1:
                raise ValueError(f"Ambiguous SOP collision: {code}")
            doc = rows[0]
            require_match(doc, {
                "filename": filename, "title": title, "content_sha256": digest, "content_type": "text/markdown",
                "training_approved": True, "training_scenario_id": data.SCENARIO_ID,
            }, code)
            if original_path(doc.id).read_bytes() != payload:
                raise ValueError(f"SOP original differs: {code}")
        ids[code] = doc.id
    return ids


def ensure_rows(db, model, fields):
    expected = {row["id"]: row for row in fields}
    current = {row.id: row for row in db.scalars(select(model).where(model.scenario_id == data.SCENARIO_ID))}
    if current and current.keys() != expected.keys():
        raise ValueError(f"Seed collision or partial content: {model.__tablename__}")
    if current:
        for key, fields in expected.items():
            require_match(current[key], fields, key)
        return
    for fields in expected.values():
        extra = {}
        if model is ScenarioIncident:
            embedder = FakeEmbedder()
            vector, = embedder.documents(fields["title"], [fields["resolution"]])
            extra = {"embedding": vector, "embedding_profile": embedder.profile.fingerprint}
        db.add(model(**fields, **extra))
    db.flush()


def seed(owner, operator, *, publish=False):
    fields = {
        "id": data.SCENARIO_ID, "scenario_key": data.KEY, "version": data.VERSION,
        "title": data.TITLE, "timezone": data.KST.key, "virtual_start_at": data.START,
        "config": data.configuration(),
    }
    with owner.connect() as guard:
        guard.execute(text("SELECT pg_advisory_lock(hashtext(:key))"), {"key": data.KEY})
        try:
            with Session(owner) as db:
                actor = db.scalar(select(User.id).where(User.username == operator.strip().casefold(),
                                                       User.role == "operator", User.is_active.is_(True)))
                if actor is None:
                    raise ValueError("An active operator is required.")
                existing = db.scalar(select(Scenario).where(or_(
                    Scenario.id == data.SCENARIO_ID,
                    (Scenario.scenario_key == data.KEY) & (Scenario.version == data.VERSION),
                )))
                if existing is None:
                    existing = Scenario(**fields, is_published=False)
                    db.add(existing)
                    db.commit()  # Scoped SOP registrations each commit through the existing document workflow.
                else:
                    require_match(existing, fields, data.KEY)
                if not publish and existing.is_published:
                    raise ValueError("The QA seed requires an unpublished scenario.")
                sop_ids = ensure_sops(db, actor)
                ensure_rows(db, ScenarioShiftSlot, data.shift_slots())
                ensure_rows(db, ScenarioHost, data.hosts())
                ensure_rows(db, ScenarioTicketTemplate, data.ticket_templates(sop_ids))
                ensure_rows(db, ScenarioIncident, data.host_history())
                if publish and not existing.is_published:
                    existing.is_published = True
                db.commit()
                return sop_ids
        finally:
            guard.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": data.KEY})


def main():
    owner = engine()
    if os.environ.get("APP_ENV") != "production" or not settings().post_recovery_only or owner.url.username != "postgres":
        raise ValueError("Requires the production POST recovery deployment with owner access.")
    documents = seed(owner, os.environ.get("APP_AUTH_USERNAME", "operator"), publish=True)
    print(json.dumps({code: str(doc_id) for code, doc_id in documents.items()}, sort_keys=True))


if __name__ == "__main__":
    main()
