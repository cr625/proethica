"""Reviewed ontology links have no extraction confidence score."""

from bs4 import BeautifulSoup
import pytest


@pytest.mark.parametrize("kind", ["class", "individual"])
@pytest.mark.parametrize("method,score,linked", [
    ("case_review", None, True),
    ("reviewed", None, True),
    ("llm", 0, False),
    ("llm", 0.80, False),
    ("llm", 0.95, True),
])
def test_match_badge(app, kind, method, score, linked):
    entity = dict(
        id=1, entity_label="Engineer", case_id=4, is_published=True,
        matched_ontology_uri="http://proethica.org/ontology/intermediate#EngineerRole",
        matched_ontology_label="Engineer Role", match_method=method, match_confidence=score,
        rdf_json_ld={},
    )
    with app.test_request_context():
        template = app.jinja_env.get_template(f"scenario_pipeline/_{kind}_cards.html")
        html = template.render(
            case={"id": 4}, concept_colors={}, concept_type="roles",
            type_data={"classes": [entity], "individuals": [entity]},
            ontserve_web_url="http://localhost:5003",
        )
    view = BeautifulSoup(html, "html.parser")
    badge = view.select_one(".match-status-badge")
    assert badge.get_text(strip=True) == ("Linked" if linked else "Review")
    assert ("match-linked" in badge["class"]) == linked
    assert badge["data-matched-uri"] == entity["matched_ontology_uri"]
    assert bool(view.select_one(".match-confidence-bar")) == (score is not None)
    if score is None:
        assert "data-confidence" not in badge.attrs
    else:
        assert float(badge["data-confidence"]) == score
