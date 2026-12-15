"""Durable publication of Celery jobs recorded in pipeline_runs."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy import and_, or_, select, update

from app.models import db
from app.models.pipeline_run import PIPELINE_STATUS, UNCLAIMED_DISPATCH_STATUSES, PipelineRun

logger = logging.getLogger(__name__)

# Mapping from PSM substep IDs to Celery task dispatch info.
# Each entry: (task_function_name, extra_kwargs)
SUBSTEP_DISPATCH = {
    'pass1_facts':          ('run_step1_task', {'section_type': 'facts'}),
    'pass1_discussion':     ('run_step1_task', {'section_type': 'discussion'}),
    'pass2_facts':          ('run_step2_task', {'section_type': 'facts'}),
    'pass2_discussion':     ('run_step2_task', {'section_type': 'discussion'}),
    'pass3':                ('run_step3_task', {}),
    'reconcile':            ('run_reconcile_task', {}),
    'commit_extraction':    ('run_commit_task', {'step_name': 'commit_extraction'}),
    'step4_provisions':     ('run_step4_substep_task', {'substep': 'step4_provisions'}),
    'step4_precedents':     ('run_step4_substep_task', {'substep': 'step4_precedents'}),
    'step4_qc':             ('run_step4_substep_task', {'substep': 'step4_qc'}),
    'step4_transformation': ('run_step4_substep_task', {'substep': 'step4_transformation'}),
    'step4_rich_analysis':  ('run_step4_substep_task', {'substep': 'step4_rich_analysis'}),
    'step4_phase3':         ('run_step4_substep_task', {'substep': 'step4_phase3'}),
    'step4_phase4':         ('run_step4_substep_task', {'substep': 'step4_phase4'}),
    'commit_synthesis':     ('run_commit_task', {'step_name': 'commit_synthesis'}),
}


def submit_dispatch(run, step):
    """Commit the caller's changes and the delivery identity before contacting Redis."""
    task_id = str(uuid4())
    run.celery_task_id = task_id
    run.current_step = step
    run.set_status(PIPELINE_STATUS['DISPATCH_PENDING'])
    db.session.add(run)
    db.session.flush()
    run_id = run.id
    db.session.commit()

    try:
        publish_dispatch(run_id, task_id)
        pending = False
    except OperationalError:
        logger.warning("Pipeline run %s awaits broker recovery", run_id, exc_info=True)
        pending = True
    return {'run_id': run_id, 'task_id': task_id, 'dispatch_pending': pending}


def publish_dispatch(run_id, task_id):
    from app.tasks.pipeline_tasks import execute_case_dispatch

    try:
        execute_case_dispatch.apply_async(args=(run_id,), task_id=task_id, retry=False)
    except (OperationalError, RedisConnectionError, RedisTimeoutError, RuntimeError) as exc:
        # Celery wraps Redis connection failures while subscribing to task results.
        if isinstance(exc, RuntimeError) and not isinstance(
            exc.__cause__, (RedisConnectionError, RedisTimeoutError)
        ):
            raise
        raise OperationalError(f"Pipeline run {run_id} is still waiting for delivery.") from exc

    # A fast worker may already have claimed the job. A late acknowledgement
    # must never change its status or a subsequent interactive step.
    db.session.execute(
        update(PipelineRun)
        .where(PipelineRun.id == run_id, PipelineRun.celery_task_id == task_id,
               PipelineRun.status.in_(UNCLAIMED_DISPATCH_STATUSES))
        .values(status=PIPELINE_STATUS['QUEUED'], updated_at=datetime.now(UTC).replace(tzinfo=None))
    )
    db.session.commit()


def recover_dispatches():
    """Republish unsent jobs and old deliveries that no worker has claimed."""
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=2, minutes=30)
    jobs = db.session.execute(
        select(PipelineRun.id, PipelineRun.celery_task_id)
        .where(or_(
            PipelineRun.status == PIPELINE_STATUS['DISPATCH_PENDING'],
            and_(PipelineRun.status == PIPELINE_STATUS['QUEUED'], PipelineRun.updated_at < cutoff),
        ))
        .order_by(PipelineRun.updated_at, PipelineRun.id)
        .limit(100)
    ).all()
    db.session.commit()
    for run_id, task_id in jobs:
        publish_dispatch(run_id, task_id)
    return len(jobs)


def dispatch_signature(run):
    from app.tasks import pipeline_tasks

    if run.current_step == 'initializing':
        return pipeline_tasks.run_full_pipeline_task.s(
            case_id=run.case_id, config=run.config, run_id=run.id)
    if run.current_step == 'step4':
        return pipeline_tasks.run_step4_task.s(run_id=run.id)
    name, kwargs = SUBSTEP_DISPATCH[run.current_step]
    return getattr(pipeline_tasks, name).s(run.id, **kwargs)
