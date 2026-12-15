import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from bs4 import BeautifulSoup

from app import db
from app.models import Document, World
from app.models.pipeline_run import PipelineRun
from app.models.user import User
from app.services.qc.run_qc_audit import run_audit


def test_case_list_switches_domain_and_preserves_filters(app, client):
    with app.app_context():
        engineering = World(name="Engineering")
        medicine = World(name="Medicine")
        for world, title in [(engineering, "Bridge assessment"), (medicine, "Hospital planning")]:
            db.session.add(Document(world=world, title=title, document_type="case",
                                    doc_metadata={"subject_tags": ["Public safety"]}))
        db.session.commit()
        old_id, new_id = engineering.id, medicine.id

    with patch("app.routes.index.check_mcp", return_value={"status": "down"}):
        home = client.get("/")
    assert home.status_code == 200
    assert b"Engineering" in home.data and b"Medicine" in home.data

    page = client.get(f"/cases/?world_id={old_id}&status=all&tag=Public+safety&entities=A&entities=B")
    assert page.status_code == 200 and b"Bridge assessment" in page.data
    soup = BeautifulSoup(page.data, "html.parser")
    link = soup.select_one(f'a[href^="/set-domain/{new_id}?"]')["href"]
    switched = client.get(link, follow_redirects=True)
    assert parse_qs(switched.request.query_string.decode()) == {
        "world_id": [str(new_id)], "status": ["all"], "tag": ["Public safety"], "entities": ["A", "B"],
    }
    assert switched.status_code == 200 and b"Hospital planning" in switched.data
    assert b"Bridge assessment" not in switched.data
    assert BeautifulSoup(switched.data, "html.parser").select_one("#domainSelector").get_text(strip=True) == "Medicine"
    plain = client.get(f"/set-domain/{old_id}", headers={"Referer": "http://localhost/cases/?status=all"})
    assert parse_qs(urlsplit(plain.location).query) == {"status": ["all"], "world_id": [str(old_id)]}


@pytest.mark.parametrize("action", ["stop", "continue"])
def test_expired_review_token_can_be_refreshed_without_losing_the_run(app, client, action):
    app.config.update(ENVIRONMENT="production", WTF_CSRF_ENABLED=True)
    with app.app_context():
        user = User("reviewer", "reviewer@example.invalid", "test-password")
        case = Document(title="Review case", document_type="case", world=World(name="Engineering"))
        db.session.add_all([user, case])
        db.session.flush()
        run = PipelineRun(case_id=case.id, status="waiting_review", current_step="pass1_facts",
                          config={"mode": "interactive"})
        db.session.add(run)
        db.session.commit()
        case_id, run_id = case.id, run.id

    with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=int(time.time()) - 3601):
        state = client.get("/auth/session")
        assert state.cache_control.no_store and state.json["login_required_for_writes"]
        assert not state.json["authenticated"]
        signed_in = client.post("/auth/login?next=/auth/session", follow_redirects=True, data={
            "csrf_token": state.json["csrf_token"], "username": "reviewer", "password": "test-password",
        })
        assert signed_in.json["authenticated"] and not signed_in.json["demo_readonly"]
        page = client.get(f"/cases/{case_id}/pipeline")
        old = BeautifulSoup(page.data, "html.parser").select_one('meta[name="csrf-token"]')["content"]

    url = f"/cases/{case_id}/pipeline/{action}"
    rejected = client.post(url, json={}, headers={"X-CSRFToken": old})
    assert rejected.status_code == 400 and rejected.json["code"] == "csrf_expired"
    with app.app_context():
        assert db.session.get(PipelineRun, run_id).status == "waiting_review"
    fresh_page = client.get(f"/cases/{case_id}/pipeline")
    fresh = BeautifulSoup(fresh_page.data, "html.parser").select_one('meta[name="csrf-token"]')["content"]
    with patch("app.routes.cases.pipeline._find_next_substep", return_value=None):
        response = client.post(url, json={}, headers={"X-CSRFToken": fresh})
    assert response.status_code == 200
    with app.app_context():
        assert db.session.get(PipelineRun, run_id).status == "completed"


def test_qc_records_findings_for_an_empty_extraction(app):
    with app.app_context():
        case = Document(title="Empty case", document_type="case", world=World(name="Engineering"))
        db.session.add(case)
        db.session.commit()
        audit = run_audit(case.id)
        assert audit["overall_status"] == "FAIL"
        checks = {check["check_id"]: check for check in audit["check_results"]}
        assert checks["V6"]["status"] == "FAIL"
        assert checks["V9"]["details"] == {"total": 0, "published": 0, "unpublished": 0}
