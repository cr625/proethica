"""HTTP and streamed errors exposed to API clients."""

import json
from http import HTTPStatus

from flask import Response, current_app, request
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response as WerkzeugResponse

PROMPT_SAVE_FAILED = "The Phase 3 synthesis prompt could not be saved."
INTERNAL_ERROR = "The request could not be completed."


def error_format() -> str:
    """Recognize API routes even when routing fails before a blueprint matches."""
    accepted = request.accept_mimetypes.best_match(
        ["text/html", "application/json", "text/event-stream"]
    )
    rule = request.url_rule.rule if request.url_rule else request.path
    stream_route = rule.endswith(("_stream", "/stream")) or (request.endpoint or "").endswith(
        "_streaming"
    )
    if accepted == "text/event-stream" or (stream_route and accepted != "application/json"):
        return "stream"
    if (
        accepted == "application/json"
        or request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "api" in rule.split("/")
        or request.path == "/documents"
        or request.path.startswith("/documents/")
        or (request.blueprint or "").startswith("api_")
    ):
        return "json"
    return "html"


def error_payload(status: int, code: str | None = None, message: str | None = None) -> dict:
    try:
        status_info = HTTPStatus(status)
    except ValueError:
        return {
            "success": False,
            "status": status,
            "code": code or "request_failed",
            "error": message or INTERNAL_ERROR,
        }
    return {
        "success": False,
        "status": status,
        "code": code or status_info.name.lower(),
        "error": message or (INTERNAL_ERROR if status == 500 else status_info.phrase),
    }


def stream_failure(error: Exception | None = None, *, prompt_save: bool = False) -> dict:
    status = error.code if isinstance(error, HTTPException) and error.code else 500
    payload = (
        error_payload(500, "prompt_save_failed", PROMPT_SAVE_FAILED)
        if prompt_save
        else error_payload(status)
    )
    message = payload["error"]
    return {
        **payload,
        "error": True,
        "stage": "ERROR",
        "progress": 100,
        "messages": [message],
        "message": message,
    }


def stream_event(data: dict) -> str:
    """Serialize progress, preserving the existing Step 4 stage and messages fields."""
    if data.get("error") or data.get("stage") == "ERROR":
        data = dict(data)
        data.setdefault("success", False)
        data.setdefault("code", "extraction_failed")
        messages = data.get("messages") or [INTERNAL_ERROR]
        data.setdefault("message", messages[0])
    return f"data: {json.dumps(data)}\n\n"


def http_error_response(error: HTTPException, *, code=None, message=None) -> WerkzeugResponse:
    """Keep Werkzeug headers such as Allow and WWW-Authenticate."""
    response = error.get_response()
    payload = error_payload(response.status_code, code, message)
    if error_format() == "stream":
        message = payload["error"]
        payload.update(error=True, stage="ERROR", progress=100, messages=[message], message=message)
        response.set_data(stream_event(payload))
        response.mimetype = "text/event-stream"
    else:
        response.set_data(current_app.json.dumps(payload))
        response.mimetype = "application/json"
    return response


def normalize_json_error(response: Response) -> Response:
    """Apply the same public envelope to errors returned directly by legacy views."""
    if response.status_code < 400 or not response.is_json or response.is_streamed:
        return response
    body = response.get_json(silent=True)
    if not isinstance(body, dict):
        return response
    if response.status_code == 500:
        # Only audited public diagnostics may override the generic server error.
        body = (
            error_payload(500, "prompt_save_failed", PROMPT_SAVE_FAILED)
            if body.get("code") == "prompt_save_failed"
            else error_payload(500)
        )
    else:
        for key, value in error_payload(response.status_code).items():
            body.setdefault(key, value)
    if error_format() == "stream":
        message = body.get("error") or body.get("message") or INTERNAL_ERROR
        response.set_data(
            stream_event(
                {
                    **body,
                    "stage": "ERROR",
                    "error": True,
                    "progress": 100,
                    "messages": [message],
                    "message": message,
                }
            )
        )
        response.mimetype = "text/event-stream"
    else:
        response.set_data(current_app.json.dumps(body))
    return response
