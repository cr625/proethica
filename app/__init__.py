"""Flask application factory for ProEthica."""

import logging

from flask import Flask
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from app.models import db


def create_app(config_name=None, *, default_config_name="development"):
    app = Flask(__name__)
    from config import configure_app

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    configure_app(app, config_name, default_config_name)
    from app.services.entity.rdf_storage_service import store_extraction_results

    db.init_app(app)
    app.extensions["store_extraction_results"] = store_extraction_results
    app.db = db
    app.csrf = CSRFProtect(app)

    login_manager = LoginManager(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."
    login_manager.login_message_category = "info"

    @login_manager.unauthorized_handler
    def require_login():
        from flask import abort, flash, redirect, request
        from flask_login import login_url
        from app.utils.client_errors import error_format

        if error_format() != "html":
            abort(401)
        flash(login_manager.login_message, login_manager.login_message_category)
        return redirect(login_url(login_manager.login_view, request.url))

    @login_manager.user_loader
    def load_user(user_id):
        from app.models.user import User

        return db.session.get(User, int(user_id))

    from app.cli import retry_pipeline_dispatches, seed_prompts, upgrade_schema_command, verify_nltk
    from app.request_hooks import register_request_hooks
    from app.routes import register_blueprints
    from app.template_filters import init_app as init_filters
    from app.utils.template_helpers import register_template_helpers

    init_filters(app)
    register_template_helpers(app)
    register_blueprints(app)
    register_request_hooks(app)
    app.cli.add_command(upgrade_schema_command)
    app.cli.add_command(seed_prompts)
    app.cli.add_command(retry_pipeline_dispatches)
    app.cli.add_command(verify_nltk)
    return app
