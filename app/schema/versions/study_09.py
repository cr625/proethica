"""Retain the participant's three free-text reflections for each case."""

import sqlalchemy as sa
from alembic import op

from app.schema.legacy import revision_present

revision = "study_09"
down_revision = "study_08"

reflections = ("refl_most_useful_view", "refl_changes", "refl_final")


def upgrade():
    if not revision_present({"view_utility_evaluations": set(reflections)}):
        for name in reflections:
            op.add_column("view_utility_evaluations", sa.Column(name, sa.Text()))
