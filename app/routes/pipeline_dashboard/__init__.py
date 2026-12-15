"""Pipeline automation dashboard blueprint package."""
from flask import Blueprint, render_template, jsonify, request
from app.models import db
from app.models.pipeline_run import PipelineRun, PipelineQueue, PIPELINE_STATUS
from app.models.document import Document
from app.services.pipeline_state_manager import PipelineStateManager
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

pipeline_bp = Blueprint('pipeline', __name__, url_prefix='/pipeline')

from app.routes.pipeline_dashboard.view_routes import register_view_routes
from app.routes.pipeline_dashboard.injection_routes import register_injection_routes
from app.routes.pipeline_dashboard.run_routes import register_run_routes
from app.routes.pipeline_dashboard.queue_routes import register_queue_routes
from app.routes.pipeline_dashboard.case_routes import register_case_routes
from app.routes.pipeline_dashboard.stats_routes import register_stats_routes

register_view_routes(pipeline_bp)
register_injection_routes(pipeline_bp)
register_run_routes(pipeline_bp)
register_queue_routes(pipeline_bp)
register_case_routes(pipeline_bp)
register_stats_routes(pipeline_bp)

__all__ = ["pipeline_bp"]
