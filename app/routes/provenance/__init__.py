"""Provenance blueprint package -- QC-audit/review-log APIs, viewer, detail APIs, pipeline view."""
import logging
from flask import Blueprint, render_template, jsonify, request, redirect, url_for
from sqlalchemy import desc, func, text
import json
from datetime import datetime

logger = logging.getLogger(__name__)

from app.models import db
from app.models.provenance import (
    ProvenanceAgent, ProvenanceActivity, ProvenanceEntity,
    ProvenanceDerivation, ProvenanceUsage, ProvenanceCommunication,
    ProvenanceBundle
)
from app.models.document import Document
from app.models.extraction_prompt import ExtractionPrompt
from app.models.temporary_rdf_storage import TemporaryRDFStorage
from app.services.provenance_service import get_provenance_service
from app.utils.environment_auth import auth_optional

provenance_bp = Blueprint('provenance', __name__)

from app.routes.provenance.qc_review_routes import register_qc_review_routes
from app.routes.provenance.viewer_routes import register_viewer_routes
from app.routes.provenance.detail_api_routes import register_detail_api_routes
from app.routes.provenance.pipeline_routes import register_pipeline_routes

register_qc_review_routes(provenance_bp)
register_viewer_routes(provenance_bp)
register_detail_api_routes(provenance_bp)
register_pipeline_routes(provenance_bp)

__all__ = ["provenance_bp"]
