"""Exercise browser access decisions with production authentication and real CSRF."""

from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
from bs4 import BeautifulSoup

from app import db
from app.models import Document, World
from app.models.document_section import DocumentSection
from app.models.entity_triple import EntityTriple
from app.models.experiment import Prediction
from app.models.extraction_prompt_template import ExtractionPromptTemplate
from app.models.synthesis_config import SynthesisConfig
from app.models.user import User


@pytest.fixture
def site(app):
    app.config.update(ENVIRONMENT="production", WTF_CSRF_ENABLED=True)
    return app


def csrf(client):
    return client.get("/auth/session").json["csrf_token"]


def consent_fields(client):
    form = BeautifulSoup(client.get("/validation/").data, "html.parser").select_one('form[action$="/enroll"]')
    return {"consent": "yes", **{field["name"]: field["value"] for field in form.select('input[type="hidden"]')}}


def sign_in(site, client, role):
    with site.app_context():
        db.session.add(User(role, f"{role}@example.invalid", "test-password", is_admin=role == "admin", role=role))
        db.session.commit()
    response = client.post("/auth/login?next=/auth/session", follow_redirects=True, data={
        "csrf_token": csrf(client), "username": role, "password": "test-password",
    })
    assert response.json["authenticated"]
    return {"X-CSRFToken": response.json["csrf_token"]}


def test_public_viewer_uses_a_session_token_without_login(site, client):
    with site.app_context():
        template = ExtractionPromptTemplate(name="Example", step_number=1, concept_type="roles",
                                            template_text="Role: {{ example }}")
        db.session.add(template)
        db.session.commit()
        url = f"/api/prompts/template/{template.id}/render"

    with patch("app.services.extraction.shared_prompt_samples.shared_prompt_sample",
               return_value={"example": "engineer"}):
        assert client.post(url, json={}).status_code == 400
        token = csrf(client)
        assert client.post(url, json={}, headers={"X-CSRFToken": token}).json["rendered_prompt"] == "Role: engineer"
        other = site.test_client()
        assert other.post(url, json={}, headers={"X-CSRFToken": token}).status_code == 400
    annotated = client.post("/annotations/api/annotate_text", json={"case_id": 1, "text": ""},
                            headers={"X-CSRFToken": token})
    assert annotated.status_code == 200 and annotated.json["spans"] == []


def test_consent_and_orientation_use_the_participant_session(site, client):
    response = client.post("/validation/enroll", data=consent_fields(client))
    assert urlsplit(response.location).path == "/validation/orientation"
    orientation = client.get(response.location)
    form = BeautifulSoup(orientation.data, "html.parser").select_one('form[method="post" i]')
    response = client.post("/validation/orientation", data={field['name']: field['value'] for field in form.select('input[type=hidden]')})
    assert urlsplit(response.location).path == "/validation/"
    assert not client.get("/auth/session").json["authenticated"]
    other = site.test_client()
    response = other.post("/validation/orientation", data={"csrf_token": csrf(other)})
    assert urlsplit(response.location).path == "/validation/" and "code=" not in response.location


@pytest.mark.parametrize("role", ["admin", "test_user", "demo"])
def test_synthesis_config_requires_editor_and_token(site, client, role):
    headers = sign_in(site, client, role)
    url = "/api/prompts/step4/config"
    defaults = client.get(url)
    assert defaults.status_code == 200 and defaults.json["config"]["top_candidates_limit"] == 8
    with site.app_context():
        assert SynthesisConfig.query.count() == 0

    assert client.put(url, json={"top_candidates_limit": 11}).status_code == 400
    saved = client.put(url, json={"top_candidates_limit": 11}, headers=headers)
    expected = 200 if role == "admin" else 403
    assert saved.status_code == expected
    with site.app_context():
        rows = SynthesisConfig.query.all()
        assert [row.top_candidates_limit for row in rows] == ([11] if role == "admin" else [])


def test_health_cache_changes_only_on_admin_post(site, client):
    url = "/health/clear-cache"
    assert client.get(url).status_code == 405
    assert client.post(url, json={}, headers={"X-CSRFToken": csrf(client)}).status_code == 401
    headers = sign_in(site, client, "admin")
    assert client.post(url, json={}).status_code == 400
    assert client.post(url, json={}, headers=headers).json == {"message": "Cache cleared"}


def test_operator_can_process_a_document_and_only_admin_can_approve_shared_types(site, client):
    data = {"url": "https://example.invalid/case", "title": "Example", "document_type": "case"}
    url = "/documents/process-url"
    with patch("app.routes.documents.EmbeddingService") as embeddings:
        assert client.post(url, json=data, headers={"X-CSRFToken": csrf(client)}).status_code == 401
        demo = site.test_client()
        assert demo.post(url, json=data, headers=sign_in(site, demo, "demo")).status_code == 403
        embeddings.assert_not_called()
        operator = sign_in(site, client, "test_user")
        embeddings.return_value.process_url.return_value = 7
        saved = client.post(url, json=data, headers=operator)
        assert saved.status_code == 201 and saved.json["document_id"] == 7
    with site.app_context():
        triple = EntityTriple(subject="urn:test:concept", predicate="urn:test:type", is_literal=True,
                              entity_type="guideline_concept", entity_id=1,
                              object_literal="example", needs_type_review=True)
        db.session.add(triple)
        db.session.commit()
        triple_id = triple.id
    approval = {"concept_ids": [triple_id]}
    url = "/type-management/api/batch-approve"
    detail = f"/type-management/concept/{triple_id}"
    selector = f'form[action="{detail}/update"]'
    assert not BeautifulSoup(client.get(detail).data, "html.parser").select_one(selector)
    assert client.post(url, json=approval, headers=operator).status_code == 403
    admin = site.test_client()
    headers = sign_in(site, admin, "admin")
    assert BeautifulSoup(admin.get(detail).data, "html.parser").select_one(selector)
    approved = admin.post(url, json=approval, headers=headers)
    assert approved.status_code == 200 and approved.json["updated_count"] == 1
    with site.app_context():
        assert not db.session.get(EntityTriple, triple_id).needs_type_review


@pytest.mark.parametrize("stored_in_sections_table", [False, True])
def test_viewing_legacy_embeddings_does_not_rewrite_the_document(site, client, stored_in_sections_table):
    sections = {} if stored_in_sections_table else {"facts": {"embedding": [0.0], "content": "Facts"}}
    sections["unembedded"] = {"content": "No vector"}
    metadata = {"document_structure": {"document_uri": "urn:test", "structure_triples": "example",
                                       "sections": sections}}
    with site.app_context():
        doc = Document(title="Structured case", document_type="case", doc_metadata=metadata,
                       world=World(name="Engineering"))
        db.session.add(doc)
        db.session.flush()
        doc_id = doc.id
        db.session.add(DocumentSection(document_id=doc.id, section_id="missing", section_type="unembedded", content="No vector"))
        if stored_in_sections_table:
            db.session.add(DocumentSection(document_id=doc.id, section_id="1", section_type="facts",
                                           content="Facts", embedding=[0.0] * 384))
        db.session.commit()
    response = client.get(f"/structure/view/{doc_id}")
    assert response.status_code == 200 and b"Embeddings Active" in response.data
    assert "1 × 384D" in response.get_data(as_text=True)
    assert b">unembedded</span>" not in response.data
    with site.app_context():
        assert db.session.get(Document, doc_id).doc_metadata == metadata


def test_prediction_generation_requires_an_explicit_operator_action(site, client):
    with site.app_context():
        document = Document(title="Synthetic case", world=World(name="Engineering"), document_type="case")
        db.session.add(document)
        db.session.commit()
        case_id = document.id
    url = f"/experiment/double_blind/{case_id}"
    with patch("app.routes.experiment.prediction_routes.PredictionService") as provider:
        assert client.get(url).status_code == 200
        assert client.head(url).status_code == 200
        assert client.post(url + "/prepare", json={}, headers={"X-CSRFToken": csrf(client)}).status_code == 401
        headers = sign_in(site, client, "test_user")
        page = BeautifulSoup(client.get(url).data, "html.parser")
        form = page.select_one(f'form[action="{url}/prepare"]')
        assert form.select_one('[name="csrf_token"]')["value"]
        provider.assert_not_called()
        provider.return_value.generate_conclusion_prediction.return_value = {"success": True, "prediction": "Example"}
        response = client.post(url + "/prepare", headers=headers)
        assert response.status_code == 302 and urlsplit(response.location).path == url
        assert provider.return_value.generate_conclusion_prediction.call_count == 2
        with site.app_context():
            assert {row.condition for row in Prediction.query.all()} == {"baseline", "proethica"}
        public = site.test_client()
        provider.return_value.get_document_sections.return_value = {"conclusion": "Example conclusion"}
        response = public.get(url)
        assert response.status_code == 200
        preview = BeautifulSoup(response.data, "html.parser").select_one("section#evaluationForm")
        assert preview and not preview.select_one('button[type="submit"]')
        assert b"Synthetic case" in response.data
        assert provider.return_value.generate_conclusion_prediction.call_count == 2


def test_participant_binding_and_completion(site, client, monkeypatch):
    from app.models.view_utility_evaluation import ValidationSession
    monkeypatch.setenv("PROLIFIC_COMPLETION_CODE_SUCCESS", "synthetic-payout")
    entry = "/validation/?prolific_pid=synthetic-panel-id"
    client.get(entry)
    client.post("/validation/enroll", data=consent_fields(client))
    with site.app_context():
        participant = ValidationSession.query.one()
        world = World(name="Study world")
        db.session.add_all([Document(id=case_id, title=f"Case {case_id}", world=world, document_type="case")
                            for case_id in (101, 102)])
        participant.assigned_cases = [101, 102]
        participant.completed_cases = [101, 101]
        db.session.commit()
        session_id = participant.session_id
        status = f"/validation/session/{session_id}/status"
        code = participant.participant_code
    own = client.get(status)
    assert own.status_code == 200 and not own.json["is_complete"]
    assert "participant_code" not in own.json
    other = site.test_client()
    other.get(entry)
    duplicate = other.post("/validation/enroll", data=consent_fields(other), follow_redirects=True)
    assert code.encode() not in duplicate.data
    assert other.get(status).status_code == 404
    with other.session_transaction() as session:
        assert not session.get("participant_code") and session["prolific"]["prolific_pid"] == "synthetic-panel-id"
    ranking = {f"rank_{view}_view": i for i, view in enumerate(
        ("provisions", "qc", "decisions", "timeline", "narrative"), 1)}
    bound = {"csrf_token": csrf(client), "study_session_id": session_id}
    ranking.update(bound)
    assert client.post("/validation/case/101/submit", data=bound).location.endswith("/orientation")
    client.post("/validation/orientation", data=bound)
    assert client.post("/validation/retrospective", data=ranking).location.endswith("/validation/")
    assert b"synthetic-payout" not in client.get("/validation/complete", follow_redirects=True).data
    client.get("/validation/demographics")
    from datetime import datetime
    from app.services.validation.likert_items import NARR_ITEMS, TIMELINE_ITEMS, QC_ITEMS, DECS_ITEMS, PROV_ITEMS, OVERALL_ITEMS
    ratings = {item["name"]: "5" for group in (NARR_ITEMS, TIMELINE_ITEMS, QC_ITEMS, DECS_ITEMS, PROV_ITEMS, OVERALL_ITEMS)
               for item in group}
    with site.app_context():
        participant = ValidationSession.query.one()
        assert participant.completed_at is None
        participant.completed_at = datetime.utcnow()  # Historical demographics stamp, before any reflection.
        db.session.commit()
    for case_id in (101, 102):
        assert client.post(f"/validation/case/{case_id}/submit", data={**bound, **ratings}).status_code == 302
    assert client.get("/validation/complete").location.endswith("/retrospective")
    client.post("/validation/case/101/submit", data={**bound, "next_step": "views"})
    assert client.get(status).json["is_complete"]
    finished = client.post("/validation/retrospective", data=ranking, follow_redirects=True)
    assert finished.status_code == 200 and b"cc=synthetic-payout" in finished.data
    assert client.post("/validation/case/101/submit", data=bound).location.endswith("/complete")
    with site.app_context():
        participant = ValidationSession.query.one()
        participant.recruitment_source = "preview"
        db.session.commit()
    preview = client.get("/validation/complete")
    assert b"end of the study preview" in preview.data and b"synthetic-payout" not in preview.data


def test_study_preview_link_preserves_the_signed_in_account(site, client):
    from app.models.view_utility_evaluation import ValidationSession
    headers = sign_in(site, client, "test_user")
    preview = "/validation/preview/start?show=consent"
    form = BeautifulSoup(client.get(preview).data, "html.parser").select_one('form[method="post"]')
    assert form.select_one('[name="csrf_token"]')
    rejected = client.post(preview)
    assert rejected.status_code == 302 and urlsplit(rejected.location).path == "/validation/"
    with client.session_transaction() as session:
        assert not session.get("preview_mode")
    with site.app_context():
        assert not ValidationSession.query.count()
    assert client.post(preview, headers=headers).status_code == 200
    client.post("/validation/enroll", data=consent_fields(client))
    with site.app_context():
        assert ValidationSession.query.one().recruitment_source == "preview"
    assert client.get("/auth/session").json["authenticated"]


@pytest.mark.parametrize("stored_type,api_type", [("case_study", "case"), ("guideline", "guideline")])
def test_annotation_writes_require_the_document_world_editor(site, client, stored_type, api_type):
    from app.models.document_concept_annotation import DocumentConceptAnnotation
    owner = site.test_client()
    owner_headers = sign_in(site, owner, "owner")
    other_headers = sign_in(site, client, "other")
    with site.app_context():
        world = World(name="Owner's world", created_by=User.query.filter_by(username="owner").one().id)
        doc = Document(title="Fixture", content="A case for the annotation checks.", world=world, document_type=stored_type)
        db.session.add(doc)
        db.session.flush()
        ann = DocumentConceptAnnotation(document_type=api_type, document_id=doc.id, world_id=world.id,
                                        text_segment="case", ontology_name="test", concept_uri="urn:example:case")
        db.session.add(ann)
        db.session.commit()
        base = f"/api/document-annotations/{api_type}/{doc.id}"
        legacy = f"/annotations/api/annotation/{ann.id}/validate"
        review = f"{base}/annotations/{ann.id}"
        world_id = world.id
    for method, url in (("POST", f"{base}/annotate"), ("POST", review + "/approve"),
                        ("POST", review + "/reject"), ("POST", base + "/annotations/batch/approve"),
                        ("DELETE", base + "/annotations/clear"), ("POST", legacy)):
        assert client.open(url, method=method, headers=other_headers, json={}).status_code == 403
    assert owner.post(legacy, headers=owner_headers, json={"action": "approve"}).status_code == 200
    assert owner.post(review + "/reject", headers=owner_headers, json={}).status_code == 200
    assert owner.post(base + "/annotate", headers=owner_headers, json={"world_id": world_id + 1}).status_code == 400
    assert owner.delete(base + "/annotations/clear", headers=owner_headers).json["deleted_count"] == 1


def test_public_search_uses_only_local_embeddings(site, client, monkeypatch):
    from app.services.embedding.embedding_service import EmbeddingService

    monkeypatch.setenv("EMBEDDING_PROVIDER_PRIORITY", "openai,local")
    with patch.object(EmbeddingService, "_setup_providers"), patch.object(
        EmbeddingService, "_get_local_embedding", return_value=[0.5] * 384
    ) as local:
        service = EmbeddingService(local_only=True)
        assert service.provider_priority == ["local"] and service.get_embedding("example") == [0.5] * 384
        local.assert_called_once_with("example")

    document_search = "/documents/search"
    with patch("app.routes.documents.EmbeddingService") as chunks:
        chunks.return_value.search_similar_chunks.return_value = []
        for role in (None, "demo", "operator"):
            visitor = site.test_client()
            headers = sign_in(site, visitor, role) if role else {"X-CSRFToken": csrf(visitor)}
            assert visitor.post(document_search, headers=headers, json={"query": "example"}).status_code == 200
            chunks.assert_called_with(local_only=role != "operator")

    with site.app_context():
        doc = Document(world=World(name="Example"), document_type="case", title="Example",
                       doc_metadata={"document_structure": {"sections": {"facts": {"content": "Example"}}}})
        db.session.add(doc)
        db.session.commit()
        compare = f"/structure/compare_sections/{doc.id}/facts"
    with patch("app.routes.document_structure.embedding_routes.SectionEmbeddingService") as sections:
        sections.return_value.find_similar_sections.return_value = []
        assert client.get(compare).status_code == 200
        sections.assert_called_with(local_only=True)
        assert client.post("/structure/search_similar", data={"query": "example", "csrf_token": csrf(client)}).status_code == 200
        sections.assert_called_with(local_only=True)


def test_public_prompt_source_shows_only_the_selected_method(site, client):
    url = "/api/prompts/step4/prompt/provisions/"
    source = client.get(url + "_create_validation_prompt")
    assert source.status_code == 200 and source.json["code"].lstrip().startswith("def _create_validation_prompt(")
    assert client.get(url + "unknown").status_code == 404


def test_experiment_selection_generation_and_individual_ratings(site, client):
    from app.models.experiment import ExperimentEvaluation, ExperimentRun
    operator = sign_in(site, client, "operator")
    with site.app_context():
        doc = Document(world=World(name="Study world"), document_type="case", title="Test case", content="Case facts")
        db.session.add(doc)
        db.session.commit()
        case_id = doc.id
    setup = client.post("/experiment/conclusion_setup", headers=operator, data={"name": "Example", "use_ontology": "y"})
    assert setup.status_code == 302
    form = BeautifulSoup(client.get(setup.location).data, "html.parser").select_one('form[method="POST" i]')
    selected = client.post(setup.location, data={
        form.select_one("input.case-checkbox")["name"]: case_id, "csrf_token": csrf(client)})
    page = client.get(selected.location)
    assert page.status_code == 200 and b'Run Conclusion Prediction' in page.data
    with patch("app.routes.experiment.conclusion_routes.PredictionService") as service:
        service.return_value.generate_conclusion_prediction.return_value = {"success": True, "prediction": "Sample"}
        results = client.post(selected.location, headers=operator, follow_redirects=True)
        assert results.status_code == 200 and b"Sample" in results.data
        assert service.return_value.generate_conclusion_prediction.call_count == 2
        with site.app_context():
            experiment = ExperimentRun.query.one()
            assert experiment.config["selected_cases"] == [case_id]
            rating = f"/experiment/evaluate_prediction/{experiment.predictions[0].id}"
            comparison = f"/experiment/{experiment.id}/compare/{case_id}"
        assert client.get(comparison).status_code == 200
    fields = dict.fromkeys(("reasoning_quality", "persuasiveness", "coherence", "support_quality",
                            "preference_score", "alignment_score"), "7")
    with patch("app.routes.experiment.prediction_routes.PredictionService"):
        assert client.post(rating, headers=operator, data={**fields, "comments": "first"}).status_code == 302
        second = site.test_client()
        headers = sign_in(site, second, "reviewer")
        assert BeautifulSoup(second.get(rating).data, "html.parser").select_one("textarea#comments").get_text(strip=True) == ""
        assert second.post(rating, headers=headers, data={**fields, "comments": "second"}).status_code == 302
        assert BeautifulSoup(client.get(rating).data, "html.parser").select_one("textarea#comments").get_text(strip=True) == "first"
    with site.app_context():
        rows = ExperimentEvaluation.query.all()
        assert len({row.evaluator_id for row in rows}) == 2
        assert {row.comments for row in rows} == {"first", "second"}


def test_stale_study_form_and_recruitment_channel(site, client):
    from app.models.view_utility_evaluation import ValidationSession
    drexel = consent_fields(client)
    preview = "/validation/preview/start?show=consent"
    client.post(preview, headers={"X-CSRFToken": csrf(client)})
    preview_consent = consent_fields(client)
    client.get("/validation/?prolific_pid=genuine-fixture")
    for stale in (drexel, preview_consent):
        assert client.post("/validation/enroll", data=stale).location.endswith("/validation/")
    with site.app_context():
        assert ValidationSession.query.count() == 0
    client.post("/validation/enroll", data=consent_fields(client))
    stale_form = BeautifulSoup(client.get("/validation/orientation").data, "html.parser").select_one('form[method="post"]')
    stale = {field["name"]: field["value"] for field in stale_form.select('input[type="hidden"]')}
    with site.app_context():
        assert ValidationSession.query.one().recruitment_source == "prolific_engineering_trained"
    other = site.test_client()
    other.post("/validation/enroll", data=consent_fields(other))
    with other.session_transaction() as session:
        other_code = session["participant_code"]
    client.get("/validation/", query_string={"code": other_code})
    rejected = client.post("/validation/orientation", data=stale)
    assert rejected.location.endswith("/validation/")
    with site.app_context():
        assert ValidationSession.query.filter_by(participant_code=other_code).one().orientation_completed_at is None


def test_overlapping_guideline_ids_keep_each_worlds_annotations(site, client):
    from app.models.guideline import Guideline
    from app.models.document_concept_annotation import DocumentConceptAnnotation
    from app.services.simple_annotation_service import SimpleAnnotationService

    headers = sign_in(site, client, "native_editor")
    other_editor = site.test_client()
    other_headers = sign_in(site, other_editor, "imported_editor")
    with site.app_context():
        own = World(name="Native world", created_by=User.query.filter_by(username="native_editor").one().id)
        other = World(name="Imported world", created_by=User.query.filter_by(username="imported_editor").one().id)
        native = Guideline(id=95, world=own, title="Native guideline")
        imported = Document(id=95, world=other, title="Imported guideline", document_type="guideline")
        db.session.add_all([native, imported])
        db.session.flush()
        rows = [DocumentConceptAnnotation(document_type="guideline", document_id=95, text_segment="x",
                                          ontology_name="test", concept_uri="urn:test", world_id=wid, approval_stage="pending")
                for wid in (own.id, other.id, None)]
        db.session.add_all(rows)
        db.session.commit()
        native_id, other_id, ambiguous_id = [row.id for row in rows]
        own_world, imported_world = own.id, other.id
    base = "/api/document-annotations/guideline/95/annotations"
    for wid, expected in ((own_world, native_id), (imported_world, other_id)):
        listed = client.get(base, query_string={"world_id": wid})
        assert listed.status_code == 200
        assert [row["id"] for row in listed.json["annotations_by_ontology"]["test"]] == [expected]
    assert client.post(base + "/batch/approve", json={}, headers=headers).json["approved_count"] == 1
    assert other_editor.post(base + "/batch/approve", query_string={"world_id": imported_world},
                             headers=other_headers, json={}).json["approved_count"] == 1
    for row_id in (other_id, ambiguous_id):
        assert client.post(f"{base}/{row_id}/approve", json={}, headers=headers).status_code == 404
        assert client.post(f"/annotations/api/annotation/{row_id}/validate", json={"action": "approve"}, headers=headers).status_code == 403
    with site.app_context():
        SimpleAnnotationService()._remove_overlaps_and_store([], "guideline", 95, own_world)
        assert db.session.get(DocumentConceptAnnotation, other_id).is_current
    assert client.delete(base + "/clear", headers=headers).json["deleted_count"] == 1
    with site.app_context():
        assert db.session.get(DocumentConceptAnnotation, native_id) is None
        assert db.session.get(DocumentConceptAnnotation, other_id).approval_stage == "user_approved"
        assert db.session.get(DocumentConceptAnnotation, ambiguous_id).approval_stage == "pending"
