"""Prompt-editor blueprint package -- web UI, template/instance APIs, and step-4 phase routes."""
from flask import Blueprint, render_template, request, jsonify, redirect, url_for
from flask_login import login_required
from sqlalchemy import func

from app.models import db
from app.models.extraction_prompt_template import (
    ExtractionPromptTemplate, ExtractionPromptTemplateVersion,
    PIPELINE_STEPS, CONCEPT_COLORS, STEP4_PHASES,
    GUIDELINE_PIPELINE_STEPS, GUIDELINE_CONCEPTS
)
from app.models.extraction_prompt import ExtractionPrompt
from app.models.document import Document
from app.models.temporary_rdf_storage import TemporaryRDFStorage

import logging

logger = logging.getLogger(__name__)

prompt_editor_bp = Blueprint('prompt_editor', __name__)

from app.routes.prompt_editor.web_ui_routes import register_web_ui
from app.routes.prompt_editor.templates_api_routes import register_templates_api
from app.routes.prompt_editor.step4_routes import register_step4

register_web_ui(prompt_editor_bp)
register_templates_api(prompt_editor_bp)
register_step4(prompt_editor_bp)


__all__ = ["prompt_editor_bp"]
