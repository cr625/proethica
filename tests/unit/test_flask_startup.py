import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask_wtf.csrf import CSRFProtect, generate_csrf

from app import create_app, db


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setattr("config.load_environment", lambda: None)
    monkeypatch.setenv("SECRET_KEY", "private-key-for-startup-tests")
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", "sqlite://")
    monkeypatch.setenv("TEST_DATABASE_URL", "sqlite://")


@pytest.mark.parametrize(
    "profile", ["development", "production", "production-simulation", "testing"]
)
def test_factory_and_liveness_require_no_external_services(settings, profile):
    with (
        patch("sqlalchemy.engine.Engine.connect") as connect,
        patch("socket.socket.connect") as socket_connect,
        patch("app.utils.prompt_seeder.seed_initial_prompt_templates") as seed,
        patch("app.utils.nltk_verification.verify_nltk_resources") as verify,
    ):
        app = create_app(profile)
        assert app.test_client().get("/health").status_code == 200
        assert ("debug" in app.blueprints) == (profile == "development")
        assert "debug_env" not in app.blueprints
        assert app.extensions["csrf"] is app.csrf
        for operation in (connect, socket_connect, seed, verify):
            operation.assert_not_called()


@pytest.mark.parametrize("profile", ["production", "production-simulation"])
def test_production_requires_private_key_and_database(settings, monkeypatch, profile):
    for key in (
        "",
        "dev-secret-key-change-in-production",
        "dev-secret-change-in-production",
        "<generate-a-strong-random-key>",
    ):
        monkeypatch.setenv("SECRET_KEY", key)
        with pytest.raises(RuntimeError, match="SECRET_KEY"):
            create_app(profile)
    monkeypatch.setenv("SECRET_KEY", "private-for-test")
    monkeypatch.delenv("SQLALCHEMY_DATABASE_URI")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="SQLALCHEMY_DATABASE_URI"):
        create_app(profile)


def test_environment_evaluated_for_each_factory(settings, monkeypatch, capsys, caplog):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv(
        "SQLALCHEMY_DATABASE_URI", r"postgresql\x3a//tester:private-db-marker@localhost/unused"
    )
    monkeypatch.setenv("ONTSERVE_MCP_URL", "https://configured.invalid")
    first = create_app("development")
    monkeypatch.setenv("ONTSERVE_MCP_URL", "http://other.invalid:4567")
    second = create_app("testing")
    assert first.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql://")
    assert second.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"
    assert first.config["ONTSERVE_MCP_URL"] == "https://configured.invalid"
    assert second.config["ONTSERVE_MCP_URL"] == "http://other.invalid:4567"
    output = capsys.readouterr()
    assert "private-db-marker" not in output.out + output.err + caplog.text


def test_csrf_setup_failure_stops_startup(settings, monkeypatch):
    monkeypatch.setattr(
        CSRFProtect, "init_app", Mock(side_effect=RuntimeError("CSRF setup failed"))
    )
    with pytest.raises(RuntimeError, match="CSRF setup failed"):
        create_app("development")


def test_local_launcher_uses_configured_mcp_and_loopback(settings, monkeypatch):
    import run
    from app.services.ontserve.mcp_transport import MCPTransport
    from app.services.ontserve.ontserve_config import get_mcp_address

    monkeypatch.setenv("FLASK_ENV", "development")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("SKIP_MCP", "false")
    monkeypatch.setenv("ONTSERVE_MCP_HOST", "legacy.invalid")
    monkeypatch.setenv("ONTSERVE_MCP_PORT", "1234")
    monkeypatch.setenv("ONTSERVE_MCP_URL", "https://configured.invalid/service")
    monkeypatch.delenv("FLASK_HOST", raising=False)
    with (
        patch("flask.Flask.run") as serve,
        patch.object(run, "check_pipeline_services"),
        patch.object(run, "check_mcp_server", return_value=True) as check,
    ):
        run.main()
    check.assert_called_once_with("configured.invalid", 443)
    assert serve.call_args.kwargs["host"] == "127.0.0.1"
    assert MCPTransport().base_url == "https://configured.invalid/service"
    monkeypatch.delenv("ONTSERVE_MCP_URL")
    assert get_mcp_address(MCPTransport().base_url) == ("legacy.invalid", 1234)


@pytest.mark.parametrize("exit_code", [None, 7])
def test_local_mcp_uses_ontserve_environment_and_reports_exit(tmp_path, monkeypatch, caplog, exit_code):
    import run

    root = tmp_path / "OntServe"
    python = root / "venv-ontserve" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch(mode=0o700)
    server = root / "servers" / "mcp_server.py"
    server.parent.mkdir()
    server.touch()
    monkeypatch.setenv("ONTSERVE_BASE_PATH", str(root))
    monkeypatch.delenv("ONTSERVE_PYTHON", raising=False)
    monkeypatch.setattr(run, "__file__", str(tmp_path / "run.py"))
    process = Mock(pid=12345)
    if exit_code is None:
        process.wait.side_effect = subprocess.TimeoutExpired("mcp", 1)
    else:
        process.wait.return_value = exit_code
    with patch.object(run.subprocess, "Popen", return_value=process) as spawn, \
         patch.object(run, "check_mcp_server", side_effect=[False, True]):
        assert run.start_mcp_server("::1", 8112) is (exit_code is None)
    args, kwargs = spawn.call_args
    assert args[0] == [str(python), str(server)]
    assert kwargs["cwd"] == root
    assert kwargs["env"]["ONTSERVE_HOST"] == "::1" and kwargs["env"]["ONTSERVE_MCP_PORT"] == "8112"
    process.wait.assert_called_once_with(timeout=1)
    assert (tmp_path / ".mcp_server.pid").exists() is (exit_code is None)
    if exit_code is not None:
        assert "exited with code 7" in caplog.text


def test_setup_commands_report_failures_and_seed_once(settings):
    from app.models.prompt_templates import SectionPromptTemplate

    app = create_app("testing")
    runner = app.test_cli_runner()
    assert runner.invoke(args=["seed-prompts"]).exit_code != 0
    with app.app_context():
        SectionPromptTemplate.__table__.create(db.engine)
        assert runner.invoke(args=["seed-prompts"]).exit_code == 0
        count = SectionPromptTemplate.query.count()
        assert count > 0
        assert runner.invoke(args=["seed-prompts"]).exit_code == 0
        assert SectionPromptTemplate.query.count() == count
    with patch(
        "app.utils.nltk_verification.verify_nltk_resources",
        side_effect=RuntimeError("missing data"),
    ):
        result = runner.invoke(args=["verify-nltk"])
        assert result.exit_code != 0
        assert "missing data" in result.output


def test_batch_admin_writes_require_csrf_and_admin(settings):
    app = create_app("production")
    app.add_url_rule("/test-token", view_func=lambda: generate_csrf())
    app.login_manager.user_loader(
        lambda user_id: SimpleNamespace(
            id=user_id,
            is_authenticated=True,
            is_admin=user_id == "admin",
            role=user_id,
            username=user_id,
        )
    )
    client = app.test_client()
    path = "/pipeline/api/set_injection_mode"
    payload = {"mode": "label_only"}
    assert client.post(path, json=payload).status_code == 400
    headers = {"X-CSRFToken": client.get("/test-token").get_data(as_text=True)}
    assert client.post(path, json=payload, headers=headers).status_code == 401
    for role in ("demo", "test_user", "admin"):
        with client.session_transaction() as session:
            session["_user_id"] = role
        response = client.post(path, json=payload, headers=headers)
        assert response.status_code == (200 if role == "admin" else 403)
    assert app.config["INJECTION_MODE"] == "label_only"
    for rule in app.url_map.iter_rules():
        name = rule.endpoint.split(".")[0]
        if name not in {"pipeline", "provenance", "api_document_annotations"}:
            continue
        if not rule.methods.intersection({"POST", "PUT", "DELETE", "PATCH"}):
            continue
        view = app.view_functions[rule.endpoint]
        expected = {"admin_production"} if name == "pipeline" else {"llm", "write"}
        assert view._proethica_auth_guard in expected, rule.endpoint
        assert app.blueprints[name] not in app.csrf._exempt_blueprints
        assert f"{view.__module__}.{view.__name__}" not in app.csrf._exempt_views


def test_domain_navigation_honors_selection_and_queries_once(settings):
    from flask import render_template, render_template_string, session
    from sqlalchemy import event

    from app.models.world import World
    from app.utils.template_helpers import get_domain_navigation

    app = create_app("testing")
    with app.app_context():
        World.__table__.create(db.engine)
        db.session.add_all([World(id=1, name="Engineering"), World(id=2, name="Medicine")])
        db.session.commit()
        queries = []
        event.listen(
            db.engine,
            "before_cursor_execute",
            lambda conn, cursor, statement, params, ctx, many: queries.append(statement),
        )
        with app.test_request_context():
            render_template_string("standalone")
            assert queries == []
            assert get_domain_navigation()["selected_id"] == 1
            assert "selected_domain_id" not in session
            assert "Engineering" in render_template("base.html")
            assert len(queries) == 1
    client = app.test_client()
    assert client.get("/set-domain/2").status_code == 302
    assert "world_id=2" in client.get("/auth/login").get_data(as_text=True)
    with client.session_transaction() as saved:
        assert saved["selected_domain_id"] == 2


def test_worker_import_and_wsgi_in_a_fresh_process(settings):
    code = """
import sys
from unittest.mock import patch
from celery.app.utils import find_app
import celery_config
assert 'app' not in sys.modules
assert find_app('celery_config') is find_app('celery_config.celery') is celery_config.celery
with patch('app.create_app', side_effect=AssertionError('unexpected Flask factory call')):
    from app.tasks.pipeline_tasks import run_step1_task
    assert run_step1_task.app is celery_config.celery
    assert celery_config.celery.conf.beat_schedule['heartbeat-every-5-minutes']['schedule'] == 300
with patch('socket.socket.connect') as connect, patch('sqlalchemy.engine.Engine.connect') as db_connect:
    from wsgi import app, application
    assert application is app and app.config['ENVIRONMENT'] == 'production'
    assert app.test_client().get('/health').status_code == 200
    assert not connect.called and not db_connect.called
"""
    environment = {
        **os.environ,
        "PYTHON_DOTENV_DISABLED": "1",
        "HEALTHCHECKS_PING_URL": "https://heartbeat.invalid",
    }
    for name in ("FLASK_ENV", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        environment.pop(name, None)
    subprocess.run([sys.executable, "-c", code], check=True, env=environment)


def test_missing_domain_schema_surfaces_in_development(settings):
    from sqlalchemy.exc import OperationalError

    app = create_app("development")
    client = app.test_client()
    with pytest.raises(OperationalError, match="worlds"):
        client.get("/")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    with patch("app.utils.error_tracker.capture_error"):
        response = client.get("/")
    assert response.status_code == 500
    assert b"Server Error (500)" in response.data
    assert b"No domains configured" not in response.data

    with patch("sqlalchemy.engine.Engine.connect", side_effect=AssertionError("database access")):
        with client.session_transaction() as session:
            session["_user_id"] = "123"
        response = client.get("/unknown-review-page")
    assert response.status_code == 404
    assert b"Page Not Found" in response.data


def test_tasks_use_isolated_contexts_and_reuse_worker_app(settings):
    from flask import current_app, g, has_app_context

    from celery_config import _worker_app, celery

    @celery.task(name="tests.flask_startup.context")
    def context_task():
        assert not hasattr(g, "outer")
        return current_app.config["ENVIRONMENT"]

    _worker_app.cache_clear()
    try:
        caller = create_app("testing")
        with patch("app.create_app", wraps=create_app) as factory:
            with caller.app_context():
                g.outer = True
                assert context_task.apply().get() == "testing"
                assert g.outer
            factory.assert_not_called()
            with patch.dict(os.environ, {"FLASK_ENV": "production"}):
                assert context_task.apply().get() == "production"
                assert context_task.apply().get() == "production"
            factory.assert_called_once_with(default_config_name="production")
        assert not has_app_context()
    finally:
        _worker_app.cache_clear()
        celery.tasks.unregister(context_task.name)
