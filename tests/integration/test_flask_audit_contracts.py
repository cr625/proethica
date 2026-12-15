"""Regression cases for HTTP contracts, Step 4 persistence and uploaded files."""

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from flask import Blueprint, abort

from app.models import Document, db
from app.models.guideline import Guideline
from app.routes.scenario_pipeline.step4 import phase3


def events(response):
    return [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines()
            if line.startswith("data: ")]


def test_negotiated_errors_preserve_http_headers_and_html(app, client):
    @app.get("/api/review-forbidden")
    def forbidden():
        abort(403)

    @app.get("/api/review-failure")
    def failure():
        return {"error": "private fixture details", "traceback": "stack"}, 500

    @app.get("/api/review-unhandled")
    def unhandled():
        raise RuntimeError("private exception fixture")

    assert client.get("/missing-review-page").mimetype == "text/html"
    assert client.get("/api/missing-review-page").json["code"] == "not_found"
    assert client.get("/api/review-forbidden").json["code"] == "forbidden"
    method = client.post("/api/review-forbidden")
    assert method.status_code == 405 and "GET" in method.headers["Allow"]
    assert method.json["code"] == "method_not_allowed"
    response = client.get("/api/review-failure")
    assert response.json["code"] == "internal_server_error"
    assert b"private fixture" not in response.data and b"traceback" not in response.data
    unexpected = client.get("/api/review-unhandled")
    assert unexpected.status_code == 500 and unexpected.json["code"] == "internal_server_error"
    assert b"private exception" not in unexpected.data
    stream = client.get("/missing-review-page", headers={"Accept": "text/event-stream"})
    assert stream.mimetype == "text/event-stream" and stream.status_code == 404
    assert events(stream)[0]["code"] == "not_found"


def test_csrf_on_multipart_api_request(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post("/documents", data={"title": "Fixture"})
    assert response.status_code == 400
    assert response.json["code"] == "csrf_invalid"


def test_ontology_redirects_respect_configured_origin_and_prefix(app, auth_client):
    app.config["ONTSERVE_WEB_URL"] = "https://ontology.example/tools/"
    assert auth_client.get("/ontology/").location == "https://ontology.example/tools"
    subpage = auth_client.get("/ontology/a%20b")
    assert subpage.status_code == 302
    assert subpage.json["redirect_url"] == "https://ontology.example/tools/ontology/a%20b"
    api = auth_client.get("/ontology/api/example")
    assert api.status_code == 301
    assert api.json["redirect_url"] == "https://ontology.example/tools/api/example"


@pytest.mark.parametrize("stream", [False, True])
def test_phase3_failed_prompt_commit_rolls_back_and_reports_failure(app, client, create_test_world, stream):
    case = Document(world_id=create_test_world().id, title="Synthetic", document_type="case")
    db.session.add(case)
    db.session.commit()
    bp = Blueprint("phase3_test", __name__)
    phase3.register_phase3_routes(bp, lambda _: {}, lambda _: {"questions": ["fixture"]})
    app.register_blueprint(bp, url_prefix="/audit-fixture")
    url = f"/audit-fixture/case/{case.id}/synthesize_phase3"
    result = SimpleNamespace(extraction_session_id="test", llm_prompt="prompt", llm_response="response",
                             canonical_count=1, candidates_count=1, high_alignment_count=0)
    with (patch.object(phase3, "synthesize_decision_points", return_value=result),
          patch("app.services.entity_analysis.get_obligation_coverage",
                return_value=SimpleNamespace(obligations=[], decision_relevant_count=0,
                                             used_llm_fallback=False, llm_traces=[])),
          patch("app.services.entity_analysis.get_action_option_map",
                return_value=SimpleNamespace(action_sets=[])),
          patch("app.services.entity_analysis.compose_decision_points",
                return_value=SimpleNamespace(decision_points=[])),
          patch.object(phase3, "get_provenance_service", return_value=MagicMock()),
          patch.object(phase3, "DecisionPointSynthesizer") as synthesizer,
          patch.object(db.session, "commit", side_effect=RuntimeError("private fixture details")),
          patch.object(db.session, "rollback", wraps=db.session.rollback) as rollback):
        synthesizer.return_value._llm_generate_from_causal_links.return_value = ([MagicMock()], "p", "r")
        response = client.post(url + ("_stream" if stream else ""), buffered=True)
        if stream:
            delivered = events(response)
            assert delivered[-1]["stage"] == "ERROR"
            assert "COMPLETE" not in [event["stage"] for event in delivered]
            payload = delivered[-1]
        else:
            assert response.status_code == 500
            payload = response.json
        assert payload["success"] is False and payload["code"] == "prompt_save_failed"
        assert b"private fixture" not in response.data
        rollback.assert_called_once()


def test_same_filename_across_world_and_document_uploads(app, admin_client, create_test_world, tmp_path):
    app.config["UPLOAD_FOLDER"] = tmp_path
    world = create_test_world()
    with patch("app.routes.documents.EmbeddingService"):
        uploaded = admin_client.post("/documents", data={
            "file": (BytesIO(b"document"), "policy.txt"), "world_id": str(world.id),
            "title": "Policy", "document_type": "guideline"})
    assert uploaded.status_code == 201
    doc_id = uploaded.json["document_id"]
    guideline = admin_client.post(f"/worlds/{world.id}/edit", data={
        "name": world.name, "guidelines_file": (BytesIO(b"guideline"), "policy.txt")})
    assert guideline.status_code == 302
    guid_path = Path(Guideline.query.filter_by(world_id=world.id).one().file_path)
    doc_path = Path(db.session.get(Document, doc_id).file_path)
    assert guid_path != doc_path and guid_path.name == doc_path.name == "policy.txt"
    download = admin_client.get(f"/documents/{doc_id}/download")
    assert download.data == b"document" and "policy.txt" in download.headers["Content-Disposition"]
    assert admin_client.delete(f"/documents/{doc_id}").status_code == 200
    assert not doc_path.exists() and guid_path.read_bytes() == b"guideline"


def test_failed_document_commit_removes_only_new_file(app, client, create_test_world, tmp_path):
    app.config["UPLOAD_FOLDER"] = tmp_path
    world_id = create_test_world().id
    legacy = tmp_path / "policy.txt"
    legacy.write_bytes(b"keep")
    with patch.object(db.session, "commit", side_effect=RuntimeError("unavailable")):
        response = client.post("/documents", data={
            "file": (BytesIO(b"replacement"), legacy.name), "world_id": str(world_id),
            "title": "Policy", "document_type": "guideline"})
    assert response.status_code == 500
    assert list(tmp_path.iterdir()) == [legacy] and legacy.read_bytes() == b"keep"


def test_legacy_shared_path_survives_document_delete(app, client, create_test_world, tmp_path):
    app.config["UPLOAD_FOLDER"] = tmp_path
    world = create_test_world()
    legacy = tmp_path / "earlier.txt"
    legacy.write_bytes(b"shared")
    doc = Document(title="Earlier", world_id=world.id, document_type="guideline", file_path=str(legacy))
    db.session.add_all([doc, Guideline(title="Earlier", world_id=world.id, file_path=str(legacy))])
    db.session.commit()
    assert client.delete(f"/documents/{doc.id}").status_code == 200
    assert legacy.read_bytes() == b"shared"


def test_activity_uses_matched_case_and_skips_polling(app, client):
    app.view_functions["step4.step4_synthesis"] = lambda case_id: "Step 4"
    app.view_functions["cases.case_pipeline_status"] = lambda case_id: {"status": "pending"}
    with patch("app.utils.activity_tracker.log_activity") as log:
        with app.test_request_context():
            from flask import url_for
            target = url_for("step4.step4_synthesis", case_id=42)
        assert client.get(target).status_code == 200
        client.get("/cases/42/pipeline/status")
    log.assert_called_once()
    assert log.call_args.kwargs["action"] == "Viewed pipeline step 4 for case 42"
    assert log.call_args.kwargs["category"] == "pipeline"
