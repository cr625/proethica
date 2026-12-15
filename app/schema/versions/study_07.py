"""Recognize the supported study v7 backup and its later revisions."""

from app.schema.legacy import revision_present

revision = "study_07"
down_revision = None


def upgrade():
    if not revision_present(
        {
            "validation_sessions": {
                "id",
                "completed_at",
                "participant_code",
                "consent_acknowledged_at",
                "completion_code",
                "prolific_pid_hash",
                "recruitment_source",
                "highest_engineering_degree",
                "years_engineering_experience",
                "role_category",
                "nspe_pe_familiarity",
                "prior_ethics_course",
                "demographics_completed_at",
            },
            "view_utility_evaluations": {
                "id",
                "qc_issues_visible",
                "timeline_temporal_sequence",
                "attention_check_response",
                "low_effort_flag",
            },
            "retrospective_reflections": {"rank_qc_view", "rank_timeline_view"},
        }
    ):
        raise RuntimeError("Restore a study v7 or later backup before upgrading.")
