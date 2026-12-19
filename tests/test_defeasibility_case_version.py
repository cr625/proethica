"""The obligation-conflict view states the date and number of the case version it shows.

current_case_version reads the current version of the case ontology from the OntServe
database and gives its date in UTC, so that the page reads the same on every server.
"""
from datetime import datetime, timedelta, timezone
from unittest import mock

from app.services import defeasibility_view_service as svc


class _Cursor:
    def __init__(self, row):
        self.row = row
        self.args = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, args):
        self.args = args

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, row):
        self.cur = _Cursor(row)
        self.closed = False

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True


def _patched(row):
    conn = _Connection(row)
    return conn, mock.patch("psycopg2.connect", return_value=conn)


def test_version_number_and_utc_date():
    est = timezone(timedelta(hours=-5))
    conn, patch = _patched((34, datetime(2026, 12, 19, 21, 30, tzinfo=est)))
    with patch:
        version = svc.current_case_version(8)
    assert version == {"number": 34, "date": "2026-12-20"}
    assert conn.cur.args == ("proethica-case-8",)
    assert conn.closed


def test_no_current_version():
    conn, patch = _patched(None)
    with patch:
        assert svc.current_case_version(8) is None
    assert conn.closed


def test_ontserve_unreachable():
    with mock.patch("psycopg2.connect", side_effect=OSError("connection refused")):
        assert svc.current_case_version(8) is None
