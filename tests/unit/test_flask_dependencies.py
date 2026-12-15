"""Shared services must work from a worker as well as from a request."""

import ast
from pathlib import Path

import pytest
from sqlalchemy.dialects.postgresql.psycopg2 import dialect
from sqlalchemy.engine import make_url

from app.services.ontserve.ontserve_config import get_ontserve_db_config, get_ontserve_db_url
from app.services.ontserve.ontserve_data_fetcher import OntServeDataFetcher


def test_service_and_model_import_direction():
    app = Path(__file__).resolve().parents[2] / "app"
    for folder, prohibited in (("services", "app.routes"), ("models", "app.services")):
        for source in (app / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text())):
                if isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [f"{node.module}.{item.name}" for item in node.names]
                else:
                    continue
                assert not any(name == prohibited or name.startswith(prohibited + ".")
                               for name in names), f"{source}:{node.lineno}"


@pytest.fixture
def clean_ontserve(monkeypatch):
    for name in ("URL", "HOST", "PORT", "NAME", "USER", "PASSWORD"):
        monkeypatch.delenv("ONTSERVE_DB_" + name, raising=False)


def test_default_connections_delegate_identity_to_libpq(clean_ontserve, monkeypatch):
    monkeypatch.setenv("PGSERVICE", "fixture-service")
    expected = {"dbname": "ontserve"}
    assert get_ontserve_db_config() == expected
    assert OntServeDataFetcher().db_config == expected
    _, options = dialect().create_connect_args(make_url(get_ontserve_db_url()))
    assert options == expected


@pytest.mark.parametrize("user", ["operator@example", None])
def test_socket_and_credentials_survive_driver_conversion(clean_ontserve, monkeypatch, user):
    monkeypatch.setenv("ONTSERVE_DB_HOST", "/tmp/ontserve test")
    monkeypatch.setenv("ONTSERVE_DB_PORT", "55439")
    monkeypatch.setenv("ONTSERVE_DB_PASSWORD", "fixture/@%: test")
    if user:
        monkeypatch.setenv("ONTSERVE_DB_USER", user)
    direct = get_ontserve_db_config()
    url = make_url(get_ontserve_db_url())
    assert "fixture" not in url.render_as_string(hide_password=True)
    _, args = dialect().create_connect_args(url)
    assert {k: str(v) for k, v in args.items()} == direct


def test_ontserve_url_and_individual_override(clean_ontserve, monkeypatch):
    monkeypatch.setenv("ONTSERVE_DB_URL", "postgresql://reader@host/ontserve?sslmode=require")
    monkeypatch.setenv("ONTSERVE_DB_USER", "override")
    assert get_ontserve_db_config() == {
        "user": "override", "host": "host", "dbname": "ontserve", "sslmode": "require",
    }
