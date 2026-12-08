"""Provision fresh synthetic learner runs without publishing the POST scenario."""

import argparse
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import password_hasher
from app.db import engine
from app.knowledge.models import IndexJob, IndexStatus, SopDocument
from app.knowledge.embedding import FakeEmbedder
from app.simulation.models import Scenario, SimulationRun
from app.simulation.routes import clone_seed
from app.simulation import post_recovery_data as data
from tests.qa_seed_post_recovery import require_qa


def provision(prefix: str, password: str) -> int:
    owner = engine()
    require_qa(owner)
    if os.environ.get("AGENT_PROVIDER") != "fake":
        raise ValueError("Use the Fake provider for browser acceptance.")
    if not re.fullmatch(r"phase41-[a-f0-9]{12}", prefix) or len(password) < 16:
        raise ValueError("Supply fresh synthetic Phase 4-1 credentials.")
    with Session(owner) as db, db.begin():
        scenario = db.get(Scenario, data.SCENARIO_ID)
        if scenario is None or scenario.is_published:
            raise ValueError("The dedicated POST scenario must exist and remain unpublished.")
        indexed = db.scalar(select(func.count()).select_from(SopDocument).join(IndexJob, IndexJob.sop_id == SopDocument.id).where(
            SopDocument.training_scenario_id == scenario.id,
            SopDocument.training_approved.is_(True),
            IndexJob.status == IndexStatus.COMPLETED,
            IndexJob.indexed_profile == FakeEmbedder().profile.fingerprint,
        ))
        if indexed != len(data.SOP_CODES):
            raise ValueError("Wait for all six Fake SOP indexes before provisioning.")
        password_hash = password_hasher.hash(password)
        for path in "abcdefghi":
            name = f"{prefix}-{path}"
            user_id = db.scalar(select(func.register_training_user(uuid4(), name, name, password_hash)))
            if user_id is None:
                raise ValueError("Use a new synthetic account prefix for every test run.")
            if path != "g":
                run = SimulationRun(
                    id=uuid4(), user_id=user_id, scenario_id=scenario.id, status="ACTIVE",
                    started_at=datetime.now(timezone.utc), start_request_key=f"{prefix}-{path}",
                    incoming_report_snapshot={},
                )
                clone_seed(db, run, scenario)
    return 8


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix")
    args = parser.parse_args()
    print(f"POST browser runs provisioned: {provision(args.prefix, os.environ['PHASE41_PASSWORD'])}")
