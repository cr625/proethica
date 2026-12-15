"""Exercise the production upgrade on an independently defined, populated v7 schema."""

from uuid import uuid4

import pytest
from sqlalchemy import inspect, text

from app.models import db
from app.schema import upgrade_schema


@pytest.fixture
def historical(app_context):
    with db.engine.connect() as connection, connection.begin() as transaction:
        schema = "study_test_" + uuid4().hex
        connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        connection.exec_driver_sql("""
            CREATE TABLE validation_sessions (
                id integer PRIMARY KEY, completed_at timestamp, participant_code varchar(16),
                consent_acknowledged_at timestamp, completion_code varchar(16),
                prolific_pid_hash varchar(64), recruitment_source varchar(50),
                highest_engineering_degree varchar(50), years_engineering_experience varchar(20),
                role_category varchar(50), nspe_pe_familiarity integer, prior_ethics_course boolean,
                demographics_completed_at timestamp
            );
            CREATE TABLE view_utility_evaluations (
                id integer PRIMARY KEY, qc_issues_visible integer, timeline_temporal_sequence integer,
                attention_check_response integer, low_effort_flag boolean
            );
            CREATE TABLE retrospective_reflections (rank_qc_view integer, rank_timeline_view integer);
            INSERT INTO validation_sessions (id, completed_at, participant_code)
              VALUES (1, '2025-05-10', 'returning'), (2, NULL, 'in_progress');
            INSERT INTO view_utility_evaluations VALUES (1, 5, 6, 4, false);
        """)
        yield connection
        transaction.rollback()


def test_upgrade_populated_study_and_adopt_existing_v10(historical):
    conn = historical
    upgrade_schema(conn)
    assert conn.scalar(text("SELECT version_num FROM proethica_schema_version")) == "study_10"
    assert conn.execute(text("""
        SELECT participant_code, layout_version, orientation_completed_at IS NOT NULL
        FROM validation_sessions ORDER BY id
    """)).all() == [("returning", "sequential_v1", True), ("in_progress", "inline_v1", True)]
    assert conn.execute(text("""
        SELECT qc_issues_visible, timeline_temporal_sequence, refl_final
        FROM view_utility_evaluations
    """)).one() == (5, 6, None)
    conn.exec_driver_sql("INSERT INTO validation_sessions (id) VALUES (3)")
    conn.exec_driver_sql("UPDATE view_utility_evaluations SET refl_final = 'saved answer'")
    # Adopt a manually upgraded v10 database, then rerun the recorded head.
    conn.exec_driver_sql("DROP TABLE proethica_schema_version")
    upgrade_schema(conn)
    upgrade_schema(conn)
    assert conn.scalar(text("SELECT orientation_completed_at FROM validation_sessions WHERE id=3")) is None
    assert conn.scalar(text("SELECT refl_final FROM view_utility_evaluations")) == "saved answer"


def test_partial_manual_revision_rolls_back(historical):
    conn = historical
    conn.exec_driver_sql("ALTER TABLE view_utility_evaluations ADD COLUMN refl_changes text")
    with pytest.raises(RuntimeError, match="Incomplete study schema revision"), conn.begin_nested():
        upgrade_schema(conn)
    assert not inspect(conn).has_table("proethica_schema_version")
    assert "layout_version" not in {c["name"] for c in inspect(conn).get_columns("validation_sessions")}
