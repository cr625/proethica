"""
Entity Review Routes Package

Provides user interface for reviewing, editing, and approving extracted entities
before commitment to OntServe permanent storage.
"""

from flask import Blueprint

bp = Blueprint('entity_review', __name__)

from app.routes.scenario_pipeline.entity_review.review_views import register_review_view_routes
from app.routes.scenario_pipeline.entity_review.entity_mgmt import register_entity_mgmt_routes
from app.routes.scenario_pipeline.entity_review.ontserve_ops import register_ontserve_ops_routes
from app.routes.scenario_pipeline.entity_review.reconciliation import register_reconciliation_routes

register_review_view_routes(bp)
register_entity_mgmt_routes(bp)
register_ontserve_ops_routes(bp)
register_reconciliation_routes(bp)
