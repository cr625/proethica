"""Grandfather existing participants when introducing the orientation screen."""

import sqlalchemy as sa
from alembic import op

from app.schema.legacy import revision_present

revision = "study_10"
down_revision = "study_09"


def upgrade():
    if revision_present({"validation_sessions": {"orientation_completed_at"}}):
        # A NULL on an installation already running v10 is a new participant.
        return
    op.add_column("validation_sessions", sa.Column("orientation_completed_at", sa.DateTime()))
    op.execute("UPDATE validation_sessions SET orientation_completed_at = CURRENT_TIMESTAMP")
