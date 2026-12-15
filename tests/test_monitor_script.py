"""Coverage for the production health monitor at scripts/monitor.py.

The droplet cron job runs `/opt/proethica/venv/bin/python
/opt/proethica/scripts/monitor.py` every five minutes, so the script must
stay at that path in the deployed tree.
"""
import importlib.util
import os
from pathlib import Path

import pytest

MONITOR_PATH = Path(__file__).resolve().parents[1] / 'scripts' / 'monitor.py'


@pytest.fixture(scope='module')
def monitor():
    os.environ.setdefault('MONITOR_LOG_FILE', '/tmp/proethica_monitor_test.log')
    spec = importlib.util.spec_from_file_location('proethica_monitor', MONITOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_monitor_script_exists_at_cron_path():
    assert MONITOR_PATH.is_file()


@pytest.mark.parametrize("scheme,host", [("postgresql", "localhost"), ("postgresql+psycopg2", "dbhost")])
def test_psql_uses_database_uri(monitor, scheme, host):
    env = monitor._postgres_environment(f"{scheme}://proethica_user:fixture@{host}:5432/ai_ethical_dm")
    assert (env["PGUSER"], env["PGPASSWORD"], env["PGDATABASE"], env["PGHOST"], env["PGPORT"]) == (
        "proethica_user", "fixture", "ai_ethical_dm", host, "5432",
    )


def test_psql_uses_libpq_identity_when_uri_omits_credentials(monitor, monkeypatch):
    for key in ("PGDATABASE", "PGHOST", "PGPASSWORD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PGUSER", "fixture-role")
    env = monitor._postgres_environment("")
    assert env["PGDATABASE"] == "ai_ethical_dm" and env["PGUSER"] == "fixture-role"
    assert "PGPASSWORD" not in env and "PGHOST" not in env


def test_psql_preserves_socket_and_escaped_credentials(monitor):
    env = monitor._postgres_environment(
        "postgresql+psycopg2://review:fixture%40test@/review_db?host=%2Ftmp&port=54123"
    )
    assert env["PGHOST"] == "/tmp" and env["PGPORT"] == "54123"
    assert env["PGUSER"] == "review" and env["PGDATABASE"] == "review_db"
    assert env["PGPASSWORD"] == "fixture@test"
