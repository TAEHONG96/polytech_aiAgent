"""Register the unpublished POST training fixture in its dedicated QA database."""

import argparse
import json
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.knowledge.indexing import enqueue_sop
from app.knowledge.models import SopDocument
from app.simulation import post_recovery_data as data, seed_post_recovery

DATABASE = "polytech_post_recovery_qa"


def require_qa(owner):
    if os.environ.get("APP_ENV") != "simulation" or owner.url.database != DATABASE or owner.url.username != "postgres":
        raise ValueError(f"Requires APP_ENV=simulation and owner access to dedicated DB {DATABASE}.")


def seed(owner, operator):
    require_qa(owner)
    return seed_post_recovery.seed(owner, operator)


def requeue_sops(owner):
    """Queue this scenario's existing originals for its configured QA worker."""
    require_qa(owner)
    with Session(owner) as db, db.begin():
        docs = list(db.scalars(select(SopDocument).where(
            SopDocument.training_scenario_id == data.SCENARIO_ID,
        ).order_by(SopDocument.id).with_for_update()))
        if len(docs) != len(data.SOP_CODES):
            raise ValueError("Register the six POST scenario SOPs before reindexing.")
        return {str(doc.id): enqueue_sop(db, doc).status for doc in docs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--apply", action="store_true")
    modes.add_argument("--reindex-sops", action="store_true")
    parser.add_argument("--operator", default=os.environ.get("APP_AUTH_USERNAME", "demo"))
    args = parser.parse_args()
    if args.apply:
        result = {code: str(doc_id) for code, doc_id in seed(engine(), args.operator).items()}
    else:
        result = requeue_sops(engine())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
