"""Template context, error responses, and request activity tracking."""

import logging
from flask import request
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException, InternalServerError

from app.utils.client_errors import error_format, http_error_response, normalize_json_error


def register_request_hooks(app):
    @app.errorhandler(CSRFError)
    def csrf_error(error):
        if error_format() != 'html':
            code = 'csrf_expired' if error.description == 'The CSRF token has expired.' else 'csrf_invalid'
            return http_error_response(error, code=code, message=error.description)
        return error.get_response()

    @app.context_processor
    def inject_environment():
        """Add environment variables to template context."""
        from app.utils.environment_auth import is_demo_user
        return {
            'environment': app.config.get('ENVIRONMENT', 'development'),
            'app_name': 'ProEthica',
            'ontserve_web_url': app.config.get('ONTSERVE_WEB_URL', 'http://localhost:5003'),
            'demo_readonly': is_demo_user(),
        }

    @app.context_processor
    def inject_pipeline_status():
        """
        Inject pipeline_status for scenario pipeline pages.
        Only runs the query if we're on a scenario pipeline route with a case_id.
        """
        result = {'pipeline_status': None}

        # Only compute for scenario_pipeline routes
        if request.blueprint in {'scenario_pipeline', 'step4', 'step5'}:
            # Try to get case_id from URL parameters
            case_id = request.view_args.get('case_id') if request.view_args else None
            if case_id:
                try:
                    from app.services.pipeline_status_service import PipelineStatusService
                    result['pipeline_status'] = PipelineStatusService.get_step_status(case_id)
                except Exception as e:
                    logging.getLogger(__name__).warning(f"Failed to get pipeline status: {e}")

        return result

    # Canonical nine-component concept maps as template globals
    # (single source of truth: app/concept_meta.py).
    from app.concept_meta import CONCEPT_COLORS, CONCEPT_ABBREVS
    app.jinja_env.globals['concept_colors'] = CONCEPT_COLORS
    app.jinja_env.globals['concept_abbrevs'] = CONCEPT_ABBREVS

    # Error handlers for authentication and permissions
    def render_error(status):
        # Error pages must render even when the database backing the navigation
        # and the signed-in user is unavailable.
        return app.jinja_env.get_template(f'errors/{status}.html').render(), status

    app.after_request(normalize_json_error)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error_format() != "html":
            return http_error_response(error)
        if error.code in (403, 404):
            return render_error(error.code)
        return error.get_response()

    @app.errorhandler(500)
    def internal_error(error):
        """Handle 500 Internal Server errors with tracking and alerting."""
        from flask_login import current_user
        logger = logging.getLogger(__name__)

        # Log the error
        logger.error(f"500 error on {request.path}: {error}")

        # Capture error for tracking and alerting. The exception the view raised
        # names the alert and its rate-limit key; the generic InternalServerError
        # stays the one the HTTP response is built from, so the exception message
        # never reaches the client.
        try:
            from app.utils.error_tracker import capture_error
            user_id = current_user.id if current_user.is_authenticated else None
            capture_error(
                error=getattr(error, "original_exception", None) or error,
                path=request.path,
                method=request.method,
                user_id=user_id,
                remote_addr=request.remote_addr,
                send_alert=True
            )
        except Exception as track_error:
            logger.warning(f"Failed to track error: {track_error}")

        if error_format() != "html":
            return http_error_response(error)

        # Check if templates exist, otherwise return JSON
        try:
            return render_error(500)
        except Exception:
            return {'error': 'Internal server error', 'status': 500}, 500

    @app.errorhandler(Exception)
    def unexpected_error(error):
        if error_format() == "html":
            raise
        from app.models import db
        db.session.rollback()
        logging.getLogger(__name__).exception("Unhandled request error on %s", request.path)
        return internal_error(InternalServerError(original_exception=error))

    # Activity tracking middleware
    @app.after_request
    def track_activity(response):
        """Track significant user activities for the activity log."""
        from flask_login import current_user

        if response.status_code >= 300 or not request.endpoint:
            return response

        try:
            from app.utils.activity_tracker import log_activity

            path = request.path
            method = request.method
            action, category = activity_for_request(response)
            # Log if we identified an action
            if action and category:
                log_activity(
                    action=action,
                    category=category,
                    user_id=current_user.id if current_user.is_authenticated else None,
                    username=current_user.username if current_user.is_authenticated else None,
                    path=path,
                    method=method,
                    remote_addr=request.remote_addr,
                    user_agent=request.headers.get('User-Agent', '')
                )

        except Exception as e:
            # Don't let activity tracking break the request
            logging.getLogger(__name__).debug(f"Activity tracking error: {e}")

        return response

def activity_for_request(response):
    """Classify matched pages and mutations using the same identifiers as url_for."""
    endpoint = request.endpoint
    blueprint = request.blueprint
    view = (endpoint or "").partition(".")[2]
    args = request.view_args or {}
    case_id = args.get("case_id", args.get("id"))
    read = request.method == "GET"
    write = request.method in {"POST", "PUT", "PATCH", "DELETE"}
    if not (read or write) or (read and (response.is_json or response.mimetype == "text/event-stream")):
        return None, None
    if blueprint == "admin":
        if write:
            return f"Admin action on {request.path}", "admin"
        action = {
            "dashboard": "Viewed admin dashboard", "users": "Viewed user management",
            "validation_dashboard": "Viewed validation studies", "data_overview": "Viewed data overview",
        }.get(view)
        return action, "admin"
    if endpoint == "index.index" and read:
        return "Visited home page", "page_view"
    if blueprint == "docs" and read:
        return "Viewed documentation", "page_view"
    if endpoint == "cases.list_cases" and read:
        return "Viewed cases list", "page_view"
    if blueprint == "precedents" and read:
        return "Viewed precedents", "page_view"
    pipeline = blueprint in {"scenario_pipeline", "entity_review", "step4", "step5"}
    if case_id is not None and (pipeline or (blueprint == "cases" and view.startswith("case_pipeline"))):
        if write:
            return f"Pipeline action on case {case_id}", "pipeline"
        step = {"step4": "step 4", "step5": "step 5", "entity_review": "entity review"}.get(blueprint, "")
        if endpoint == "scenario_pipeline.overview":
            step = "overview"
        detail = f" {step}" if step else ""
        return f"Viewed pipeline{detail} for case {case_id}", "pipeline"
    if blueprint in {"cases", "doc_structure"}:
        if write:
            return f"Modified {request.path}", "document"
        if case_id is not None:
            detail = " structure" if view == "view_case_structure" or blueprint == "doc_structure" else ""
            return f"Viewed case {case_id}{detail}", "document"
    return None, None
