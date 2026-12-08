"""Scope scenario-specific training SOPs to their own simulation."""
from alembic import op
import sqlalchemy as sa

revision = "0012_scenario_sop_scope"
down_revision = "0011_companion_tutor"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sop_documents", sa.Column("training_scenario_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_sop_training_scenario", "sop_documents", "simulation_scenarios",
                          ["training_scenario_id"], ["id"])


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM sop_documents WHERE training_scenario_id IS NOT NULL LIMIT 1"
    )).scalar() is not None:
        raise RuntimeError("Remove scoped SOPs before dropping their access boundary.")
    op.drop_constraint("fk_sop_training_scenario", "sop_documents", type_="foreignkey")
    op.drop_column("sop_documents", "training_scenario_id")
