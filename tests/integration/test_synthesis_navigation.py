"""Navigation from the published case synthesis and the extraction workflow."""

import json

import pytest
from bs4 import BeautifulSoup

from app import db
from app.models.case_precedent_features import CasePrecedentFeatures
from app.models.document import Document
from app.models.extraction_prompt import ExtractionPrompt
from app.models.temporary_rdf_storage import TemporaryRDFStorage


@pytest.fixture
def case_ids(create_test_world):
    world = create_test_world()
    case = Document(title="Case with a synthesis", document_type="case", world_id=world.id)
    cited = Document(title="Earlier opinion", document_type="case", world_id=world.id)
    db.session.add_all([case, cited])
    db.session.flush()
    db.session.add(CasePrecedentFeatures(case_id=case.id, cited_case_ids=[cited.id]))
    db.session.add(TemporaryRDFStorage(
        case_id=case.id, extraction_session_id="navigation", storage_type="individual",
        extraction_type="precedent_case_reference", entity_label=cited.title,
        rdf_json_ld={"internalCaseId": cited.id, "citationType": "supporting"},
    ))
    db.session.add(ExtractionPrompt(
        case_id=case.id, step_number=4, concept_type="phase4_narrative",
        prompt_text="Reconstruct the case narrative.",
        raw_response=json.dumps({"scenario_seeds": {"opening_context": "An engineer reviews a plan."}}),
    ))
    db.session.commit()
    return case.id, cited.id


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    return BeautifulSoup(response.data, "html.parser")


def test_readers_can_follow_the_case_and_see_all_synthesis_tabs(client, case_ids):
    case, cited = case_ids
    review = page(client, f"/scenario_pipeline/case/{case}/step4/review")
    assert review.select_one(".step-info").get_text(strip=True) == "Step 4 of 4"
    assert len(review.select("#reviewTabContent > .tab-pane")) == 8
    assert "An engineer reviews a plan." in review.select_one("#narrative").get_text()
    citation = review.select_one(f'#precedents a[href="/cases/{cited}"]')
    toggle = review.select_one(f'#precedents button[aria-controls="prec-cited-{cited}"]')
    assert citation and citation.find_parent(attrs={"data-bs-toggle": "collapse"}) is None
    assert toggle and review.select_one(toggle["data-bs-target"])
    assert not review.select('a[href$="/overview"], a[href$="/step4"], a[href*="/step4#"], '
                             'a[href$="/step4/entities"], a[href$="/enhanced_temporal/review"]')

    empty = page(client, f"/scenario_pipeline/case/{cited}/step4/review")
    assert "No narrative data available" in empty.select_one("#narrative").get_text()
    assert not empty.select('#narrative a[href*="/step4#"]')
    assert "Run the extraction pipeline" not in empty.select_one("#precedents").get_text()


def test_signed_in_extraction_links_open_the_corresponding_sections(auth_client, case_ids):
    case, cited = case_ids
    pipeline = f"/scenario_pipeline/case/{case}"
    review = page(auth_client, f"{pipeline}/step4/review")
    extraction = page(auth_client, f"{pipeline}/step4")
    sections = {
        "provisions": "provisionsSection", "precedents": "precedentsSection",
        "questions": "questionsSection", "decisionpoints": "decisionSynthesisSection",
        "timeline": "phase4-card", "narrative": "phase4-card",
    }
    for tab, section in sections.items():
        link = review.select_one(f'#{tab} a[href="{pipeline}/step4#{section}"]')
        assert link and link.get_text(strip=True) == "View Extraction"
        assert extraction.find(id=section)
    assert review.select_one(f'a[href="{pipeline}/step4/entities"]')
    assert review.select_one(f'#timeline a[href="{pipeline}/enhanced_temporal/review"]')
    assert review.select_one(f'#precedents a[href="/scenario_pipeline/case/{cited}/overview"]')

    empty = page(auth_client, f"/scenario_pipeline/case/{cited}/step4/review")
    assert empty.select_one(f'#narrative a[href="/scenario_pipeline/case/{cited}/step4#phase4-card"]')


def test_overview_lists_only_the_four_numbered_steps(client, case_ids):
    case, _ = case_ids
    pipeline = f"/scenario_pipeline/case/{case}"
    overview = page(client, f"{pipeline}/overview")
    steps = overview.select(".alert-heading + p + ul li")
    assert [item.get_text(strip=True).split(" - ")[0] for item in steps] == [
        "Step 1", "Step 2", "Step 3", "Step 4",
    ]
    assert overview.select_one(".step-info") is None


def test_teaching_exercise_routes_are_retired(client, case_ids):
    case, _ = case_ids
    pipeline = f"/scenario_pipeline/case/{case}"
    for suffix in ('step5', 'step5/data', 'step5/narrative', 'step5/decisions',
                   'step5/timeline', 'generate_scenario', 'timeline'):
        assert client.get(f"{pipeline}/{suffix}").status_code == 404
    assert client.get(f"/cases/{case}/scenario").status_code == 404
    rules = list(client.application.url_map.iter_rules())
    assert not any(rule.endpoint.startswith("step5.") or "generate_scenario" in rule.rule
                   or "clear_scenario" in rule.rule for rule in rules)


def test_combined_reader_distinguishes_local_preview_from_published_reviews(client, case_ids, monkeypatch):
    from app.routes.scenario_pipeline.step4 import views

    case, _ = case_ids
    path = f"/scenario_pipeline/case/{case}/step4/review"
    calls = []

    version = 1

    def narrative(perspective, conclusions, *, include_draft):
        calls.append(include_draft)
        return dict(
            ber="24-1", status="reviewed", reader_version=version, opening="Engineer L reviews the plans.",
            moments=[dict(title="Reviewing the plans", decision="Engineer L must decide whether to sign.",
                          arguments=["sign"])],
            participants=[], open_issues={},
            arguments={"sign": dict(title="Signing the plans", claim="The plans need review.",
                                    attribution="ProEthica’s analysis", grounds="The review is incomplete.",
                                    warrant="Signing implies responsibility.", backing="Code provision",
                                    duty=["Review", "Review_Duty"])},
        )

    monkeypatch.setattr(views, "narrative_preview", narrative)
    monkeypatch.delenv("PROETHICA_NARRATIVE_PREVIEW", raising=False)
    monkeypatch.setitem(client.application.config, "ENVIRONMENT", "production")
    assert not page(client, path + "?reader=combined").select(".case-reading")
    assert calls == [False]
    calls.clear()
    monkeypatch.setitem(client.application.config, "ENVIRONMENT", "development")
    with monkeypatch.context() as isolated:
        def unexpected_choices(*args):
            raise AssertionError("The local reader must be independent of the earlier choices")

        isolated.setattr(views, "reviewed_perspective", unexpected_choices)
        assert not page(client, path + "?reader=original").select(".perspective")
        combined = page(client, path)
    for pane in ("narrative", "decisionpoints", "questions"):
        assert combined.select_one(f"#{pane} > .card > .card-header")
        assert combined.select_one(f"#{pane} > .card > .card-body .synthview, "
                                   f"#{pane} > .card > .card-body.synthview")
    assert "Reader preview" not in combined.select_one(".step-info").get_text()
    # Only a link to a specific decision or argument should switch tabs from the reading pane.
    assert [a["href"] for a in combined.select('.case-reading a[href^="#"]')] == [
        "#narrative/1", "#reasoning/sign",
    ]
    assert not combined.select('#questions a[href="#narrative"], #questions a[href="#reasoning"]')
    assert combined.select_one("#moment-1 a")["href"] == "#reasoning/sign"
    assert combined.select_one("#argument-sign .dp-toulmin-grounds dd").text == "The review is incomplete."
    assert combined.select_one('a[href$="?reader=original#decision-points"]')
    assert calls == [False, False]
    assert page(client, path + "?reader=combined").select_one("#decisionpoints .case-reading")
    assert calls == [False, False, True]
    calls.clear()
    for args in ("reader=original", "print=1&reader=combined", "validation_mode=1&reader=combined"):
        assert not page(client, path + "?" + args).select(".case-reading")
    assert calls == [False, False]

    # Published reviews replace the earlier cards in the reader, bookmarks and print.
    with client.session_transaction() as session:
        session.pop("validation_study_mode")
    version = 2
    monkeypatch.setitem(client.application.config, "ENVIRONMENT", "production")
    calls.clear()
    for suffix in ("", "?reader=original", "?reader=combined", "?print=1&reader=combined"):
        published = page(client, path + suffix)
        assert published.select_one("#argument-sign")
        assert "Ethical Arguments" in published.select_one("#reasoning-heading").get_text()
        assert not published.select('a[href*="reader=original"]')
    assert not page(client, path + "?validation_mode=1&reader=combined").select(".case-reading")
    assert calls == [False] * 4
