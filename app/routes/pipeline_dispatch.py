"""Responses shared by the case and batch pipeline controls."""

from flask import jsonify

from app.models import db
from app.services.pipeline_state_manager.dispatch import submit_dispatch


def dispatch_response(run, step, **payload):
    delivery = submit_dispatch(run, step)
    return jsonify(**payload, **delivery), 202 if delivery['dispatch_pending'] else 200


def active_run_conflict(active):
    run_id = active.id
    db.session.commit()  # Preserve any stale runs retired during admission.
    return jsonify(error='A pipeline run is already active for this case', active_run_id=run_id), 409
