"""Blueprints and their application registration order."""

from app.routes.auth import auth_bp
from app.routes.documents import documents_bp
from app.routes.experiment import experiment_bp
from app.routes.worlds import worlds_bp


def register_blueprints(app):
    from app.routes.admin import admin_bp
    from app.routes.annotations import annotations_bp
    from app.routes.api_document_annotations import bp as document_annotations_bp
    from app.routes.cases import cases_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.docs import docs_bp
    from app.routes.document_structure import doc_structure_bp
    from app.routes.domains import domains_bp
    from app.routes.health import health_bp
    from app.routes.index import index_bp
    from app.routes.ontology import ontology_bp
    from app.routes.pipeline_dashboard import pipeline_bp
    from app.routes.precedents import precedents_bp
    from app.routes.prompt_builder import prompt_builder_bp
    from app.routes.prompt_editor import prompt_editor_bp
    from app.routes.provenance import provenance_bp
    from app.routes.provisions_api import provisions_api_bp
    from app.routes.reasoning import reasoning_bp
    from app.routes.scenario_pipeline import interactive_scenario_bp
    from app.routes.scenario_pipeline.entity_review import bp as entity_review_bp
    from app.routes.scenario_pipeline.step4 import bp as step4_bp
    from app.routes.scenario_pipeline.step5 import bp as step5_bp
    from app.routes.study import study_bp
    from app.routes.tools import tools_bp
    from app.routes.type_management import type_management_bp
    from app.routes.wizard import wizard_bp

    app.register_blueprint(index_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp, url_prefix="/dashboard")
    app.register_blueprint(worlds_bp, url_prefix="/worlds")
    app.register_blueprint(domains_bp, url_prefix="/domains")
    app.register_blueprint(interactive_scenario_bp)
    app.register_blueprint(entity_review_bp, url_prefix="/scenario_pipeline")
    app.register_blueprint(step4_bp)
    app.register_blueprint(step5_bp)
    app.register_blueprint(ontology_bp, url_prefix="/ontology")
    if app.config["ENVIRONMENT"] == "development":
        from app.routes.debug import debug_bp

        app.register_blueprint(debug_bp, url_prefix="/debug")
    app.register_blueprint(documents_bp, url_prefix="/documents")
    app.register_blueprint(cases_bp, url_prefix="/cases")
    app.register_blueprint(doc_structure_bp)
    app.register_blueprint(experiment_bp, url_prefix="/experiment")
    app.register_blueprint(study_bp, url_prefix="/validation")
    app.register_blueprint(type_management_bp)
    app.register_blueprint(wizard_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(prompt_builder_bp)
    app.register_blueprint(annotations_bp)
    app.register_blueprint(document_annotations_bp)
    app.register_blueprint(reasoning_bp)
    app.register_blueprint(provenance_bp)
    app.register_blueprint(prompt_editor_bp)
    app.register_blueprint(tools_bp)
    app.register_blueprint(precedents_bp)
    app.register_blueprint(provisions_api_bp)
    app.register_blueprint(pipeline_bp)
    app.register_blueprint(docs_bp)
    app.register_blueprint(health_bp)
