"""Error alerts: no email from a test run, and an alert names the exception a view raised."""

import socket
from unittest.mock import patch

import pytest

from app.utils import alerting


@pytest.fixture
def alerts_enabled(monkeypatch):
    """The ALERT_* settings of a .env with alert emails on, with dummy SMTP host and recipient."""
    monkeypatch.setenv("ALERT_EMAIL_ENABLED", "true")
    monkeypatch.setenv("ALERT_SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("ALERT_EMAIL_TO", "alerts@example.invalid")
    monkeypatch.delenv("ALERT_SMTP_USER", raising=False)
    monkeypatch.delenv("ALERT_SMTP_PASS", raising=False)
    alerting.clear_rate_limits()
    yield
    alerting.clear_rate_limits()


def test_alert_emails_are_off_for_the_test_session():
    # Set by tests/conftest.py before the app loads the local .env.
    assert alerting.get_alert_config()["email_enabled"] is False


def test_testing_app_sends_no_alert_when_a_view_raises(app, client, alerts_enabled):
    @app.get("/api/alert-fixture")
    def unhandled():
        raise RuntimeError("alert fixture")

    with patch("apprise.Apprise") as apprise_class:
        response = client.get("/api/alert-fixture")

    assert response.status_code == 500
    apprise_class.assert_not_called()
    apprise_class.return_value.notify.assert_not_called()


def test_alert_names_the_exception_the_view_raised(app, client):
    @app.get("/api/alert-cause-fixture")
    def unhandled():
        raise LookupError("x" * 1000)

    # Replacing send_alert keeps the call away from Apprise and SMTP.
    with patch.object(alerting, "send_alert", return_value=False) as send:
        response = client.get("/api/alert-cause-fixture")

    assert response.status_code == 500
    assert response.json["code"] == "internal_server_error"
    assert b"xxx" not in response.data
    send.assert_called_once()
    title, message = send.call_args.args[:2]
    assert title == "Application Error: LookupError"
    detail = "x" * alerting.ERROR_DETAIL_LIMIT + "..."
    assert f"Error: {detail}\n" in message


def test_alert_body_names_the_host(monkeypatch):
    monkeypatch.delenv("HOSTNAME", raising=False)
    body = alerting._format_alert_body("Title", "Message", alerting.AlertLevel.ERROR)
    assert f"Host: {socket.gethostname()}" in body
