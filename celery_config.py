"""Celery application for the web process, workers, and Beat."""

import os
from functools import cache
from threading import Lock

from celery import Celery, Task
from flask import current_app, has_app_context

from config import load_environment

_worker_lock = Lock()


@cache
def _worker_app():
    from app import create_app

    return create_app(default_config_name="production")


class FlaskTask(Task):
    def __call__(self, *args, **kwargs):
        if has_app_context():
            app = current_app._get_current_object()
        else:
            with _worker_lock:
                app = _worker_app()
        with app.app_context():
            return self.run(*args, **kwargs)


celery = Celery(
    "app",
    broker="redis://localhost:6379/1",
    backend="redis://localhost:6379/1",
    include=["app.tasks.pipeline_tasks"],
    task_cls=FlaskTask,
)
celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=7200,
    task_soft_time_limit=6000,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=20,
    broker_connection_retry_on_startup=True,
    task_eager_propagates=True,
)


def _beat_defaults():
    load_environment()
    schedule = {
        "recover-case-dispatches": {
            "task": "proethica.tasks.recover_case_dispatches",
            "schedule": 60.0,
            "options": {"expires": 60},
        }
    }
    if os.environ.get("HEALTHCHECKS_PING_URL"):
        schedule["heartbeat-every-5-minutes"] = {
            "task": "proethica.tasks.heartbeat",
            "schedule": 300.0,
        }
    return {"beat_schedule": schedule}


celery.add_defaults(_beat_defaults)


def get_celery():
    """Return the shared Celery application used by task publishers."""
    load_environment()
    return celery
