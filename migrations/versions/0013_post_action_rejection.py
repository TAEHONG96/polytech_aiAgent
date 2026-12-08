"""Allow idempotent POST recovery action rejections in the ticket audit."""
from alembic import op
import sqlalchemy as sa

revision = "0013_post_action_rejection"
down_revision = "0012_scenario_sop_scope"

CONSTRAINT = "ck_training_action_request"


def replace_check(events: str) -> None:
    op.drop_constraint(CONSTRAINT, "ticket_events", type_="check")
    op.create_check_constraint(CONSTRAINT, "ticket_events", f"""
        (action_request_key IS NULL AND action_request_digest IS NULL AND event_type NOT IN ({events}))
        OR (action_request_key IS NOT NULL AND action_request_digest IS NOT NULL
            AND simulation_run_id IS NOT NULL AND event_type IN ({events}))
    """)


def upgrade() -> None:
    replace_check("'virtual_action_performed', 'training_note', 'action_rejected'")


def downgrade() -> None:
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM ticket_events WHERE event_type = 'action_rejected' LIMIT 1"
    )).scalar() is not None:
        raise RuntimeError("Action rejection receipts require the idempotent audit constraint.")
    replace_check("'virtual_action_performed', 'training_note'")
