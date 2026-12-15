"""Active pipeline runs and their expiration rules."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.models import db
from app.models.pipeline_run import (
    EXECUTING_RUN_STATUSES,
    PIPELINE_STATUS,
    TERMINAL_RUN_STATUSES,
    PipelineRun,
)

logger = logging.getLogger(__name__)


def _expiry_reason(run, now):
    last_update = run.updated_at or run.created_at
    if last_update is None:
        return None
    age = now - last_update
    if run.status == PIPELINE_STATUS['WAITING_REVIEW'] and age > timedelta(hours=24):
        return "Review window expired"
    if run.status in ('pending', 'paused') and age > timedelta(minutes=10):
        return f"Stale {run.status} run (>10 min)"
    if run.status in EXECUTING_RUN_STATUSES and age > timedelta(hours=2, minutes=30):
        return f"Stuck {run.status.upper()} run (>2.5h with no update)"
    return None


def live_runs(nonterminal_runs):
    """Filter a read-only list with the same expiry rules as dispatch admission."""
    now = datetime.now(UTC).replace(tzinfo=None)
    return (run for run in nonterminal_runs if _expiry_reason(run, now) is None)


def find_active_run(case_id):
    """Retire stale rows and return the newest remaining run under row locks."""
    runs = (
        PipelineRun.query.filter(
            PipelineRun.case_id == case_id,
            PipelineRun.status.notin_(TERMINAL_RUN_STATUSES),
        )
        .order_by(PipelineRun.created_at.desc(), PipelineRun.id.desc())
        .with_for_update()
        .populate_existing()
        .all()
    )
    now = datetime.now(UTC).replace(tzinfo=None)
    active = None
    retired = False
    for run in runs:
        reason = _expiry_reason(run, now)
        if reason is None:
            if active is None:
                active = run
            continue
        if run.status == PIPELINE_STATUS["WAITING_REVIEW"]:
            run.set_status(PIPELINE_STATUS["COMPLETED"])
        else:
            run.set_error(reason, run.current_step)
        retired = True
        logger.warning("Retired stale pipeline run %s for case %s", run.id, case_id)
    return active, retired


def lock_case_for_dispatch(case_id):
    """Hold the case lock through stale run cleanup and creation of its replacement."""
    db.session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": case_id})
    run, _ = find_active_run(case_id)
    return run
