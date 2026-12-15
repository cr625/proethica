"""Record per-view dwell times and the participant's layout cohort."""

import sqlalchemy as sa
from alembic import op

from app.schema.legacy import revision_present

revision = "study_08"
down_revision = "study_07"

timers = (
    "time_view_narrative",
    "time_view_timeline",
    "time_view_qc",
    "time_view_decisions",
    "time_view_provisions",
)


def upgrade():
    if revision_present(
        {"view_utility_evaluations": set(timers), "validation_sessions": {"layout_version"}}
    ):
        return
    for name in timers:
        op.add_column("view_utility_evaluations", sa.Column(name, sa.Integer()))
    op.add_column(
        "validation_sessions",
        sa.Column("layout_version", sa.String(20), nullable=False, server_default="inline_v1"),
    )
    op.execute(
        "UPDATE validation_sessions SET layout_version = 'sequential_v1' "
        "WHERE completed_at < CURRENT_TIMESTAMP"
    )
