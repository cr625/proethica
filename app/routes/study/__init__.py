"""Study (validation-study) blueprint package -- session/case/retrospective/api/admin/flow routes."""
import hashlib
import logging
import os
import random
import secrets
import uuid
from datetime import datetime
from flask import Blueprint, request, render_template, redirect, url_for, flash, session, jsonify
from flask_wtf.csrf import CSRFError
from app import db
from app.models import Document
from app.models.view_utility_evaluation import (
    ValidationSession, ViewUtilityEvaluation, RetrospectiveReflection
)
from app.services.validation.synthesis_view_builder import SynthesisViewBuilder
from app.services.validation.case_assignment_service import assign_cases
from app.services.validation.likert_items import (
    NARR_ITEMS, TIMELINE_ITEMS, QC_ITEMS, DECS_ITEMS, PROV_ITEMS, OVERALL_ITEMS,
)

logger = logging.getLogger(__name__)

study_bp = Blueprint('study', __name__)

from app.routes.study.session_routes import register_session_routes
from app.routes.study.case_routes import register_case_routes
from app.routes.study.retrospective_routes import register_retrospective_routes
from app.routes.study.api_routes import register_api_routes
from app.routes.study.admin_routes import register_admin_routes
from app.routes.study.flow_demo_routes import register_flow_demo_routes

register_session_routes(study_bp)
register_case_routes(study_bp)
register_retrospective_routes(study_bp)
register_api_routes(study_bp)
register_admin_routes(study_bp)
register_flow_demo_routes(study_bp)


@study_bp.before_request
def _gate_study_routes():
    """
    Withhold or close the validation-study routes.

    Under ANONYMOUS_MODE every study route renders the neutral withheld notice:
    the consent documents (`_info_sheet_v2.html`, `_info_sheet_v3_prolific.html`)
    and the completion page name the investigators and the reviewing IRB, and
    their wording is bound to the approved protocol, so the routes are made
    unreachable instead of the documents being edited.

    When VALIDATION_STUDY_OPEN is false, the participant routes render the
    closed-study page (HTTP 410 for submissions and API calls), so no new
    session or rating reaches the study tables. The admin dashboard and the
    exports remain available.
    """
    from flask import current_app
    if current_app.config.get('ANONYMOUS_MODE', False):
        return render_template('withheld.html'), 404
    if current_app.config.get('VALIDATION_STUDY_OPEN', False):
        return None
    if (request.endpoint or '').startswith('study.admin_'):
        return None
    if '/api/' in request.path:
        return jsonify(error='The validation study is closed.'), 410
    status = 200 if request.method in ('GET', 'HEAD') else 410
    return render_template('validation_study/closed.html'), status



# Back-compat re-export: tests/unit/test_retrospective_shuffle.py imports this directly.
from app.routes.study.helpers import _RANKING_VIEWS  # noqa: E402,F401

__all__ = ["study_bp"]
