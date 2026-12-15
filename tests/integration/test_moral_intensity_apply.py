"""Integration tests for apply_moral_intensity.

Shared logic behind the live Phase-4 post-pass and the corpus backfill driver.
The MoralIntensityExtractor is faked so the tests are deterministic and make no
LLM call.
"""
import json

import pytest

from app import db
from app.models.extraction_prompt import ExtractionPrompt
from app.services.extraction.moral_intensity import (
    JONES_DIMS,
    build_prompt,
    is_rated,
    parse_tension_response,
)
from app.services.extraction.moral_intensity_apply import apply_moral_intensity

RATINGS = {
    "magnitude_of_consequences": "high", "social_consensus": "medium",
    "probability_of_effect": "low", "temporal_immediacy": "near-term",
    "proximity": "direct", "concentration_of_effect": "diffuse",
}


class _FakeMIExtractor:
    def __init__(self, ratings_by_id):
        self._ratings = ratings_by_id
        self.calls = 0
        self.tensions = []

    def extract(self, case_id, tensions):
        self.calls += 1
        self.tensions = tensions
        return self._ratings


def _phase4_row(case_id, conflicts):
    return ExtractionPrompt(
        case_id=case_id, concept_type="phase4_narrative", section_type="discussion",
        step_number=4, prompt_text="p",
        raw_response=json.dumps({"narrative_elements": {"conflicts": conflicts}}),
    )


@pytest.mark.parametrize("fenced", [False, True])
@pytest.mark.parametrize("response", [
    {"ratings": [{"conflict_id": "a"}], "additional": [{"entity1_label": "b"}]},
    [{"entity1_label": "a"}, {"entity1_label": "b"}],
])
def test_tension_parser_preserves_response_shape(response, fenced):
    text = json.dumps(response)
    if fenced:
        text = f"```json\n{text}\n```"
    assert parse_tension_response(text, "test") == response


def test_is_rated_helper():
    assert not is_rated({"entity1_label": "A"})
    # A partial rating (one dim, or an older five-dim form) is incomplete under
    # the six-dimension Jones construct, so it must be re-rated rather than skipped.
    assert not is_rated({"magnitude_of_consequences": "high"})
    assert is_rated({k: "high" for k in JONES_DIMS})


def test_partial_answer_is_saved_and_retried(app_context):
    case_id = 9301
    conflicts = [
        {"conflict_id": "t1", "entity1_label": "A", "entity2_label": "B"},
        {"conflict_id": "t2", "entity1_label": "C", "entity2_label": "D",
         **RATINGS},
    ]
    db.session.add(_phase4_row(case_id, conflicts))
    db.session.commit()

    extractor = _FakeMIExtractor({"t1": {"magnitude_of_consequences": "low",
                                         "proximity": "direct"}})
    stats = apply_moral_intensity(case_id, extractor=extractor)

    assert stats == {"total": 2, "already_rated": 1, "newly_rated": 0, "missed": 1}
    assert [t.conflict_id for t in extractor.tensions] == ["t1"]
    assert extractor.tensions[0].missing_dimensions == JONES_DIMS

    row = (ExtractionPrompt.query.filter_by(case_id=case_id, concept_type="phase4_narrative")
           .order_by(ExtractionPrompt.created_at.desc()).first())
    data = json.loads(row.raw_response)
    t1 = next(c for c in data["narrative_elements"]["conflicts"] if c["conflict_id"] == "t1")
    assert t1["magnitude_of_consequences"] == "low"
    assert "moral_intensity_backfilled_at" in data

    retry = _FakeMIExtractor({"t1": RATINGS})
    assert apply_moral_intensity(case_id, extractor=retry)["newly_rated"] == 1
    assert set(retry.tensions[0].missing_dimensions) == set(JONES_DIMS) - {
        "magnitude_of_consequences", "proximity"
    }
    saved = json.loads(row.raw_response)["narrative_elements"]["conflicts"]
    assert saved[0]["magnitude_of_consequences"] == "low"
    assert is_rated(saved[0])
    assert saved[1] == conflicts[1]


def test_legacy_record_requests_only_social_consensus(app_context):
    legacy = RATINGS.copy()
    del legacy["social_consensus"]
    row = _phase4_row(9306, [{"conflict_id": "tension_1", **RATINGS}, legacy])
    db.session.add(row)
    db.session.commit()

    extractor = _FakeMIExtractor({"tension_2": {"social_consensus": "low"}})
    assert apply_moral_intensity(9306, extractor=extractor)["newly_rated"] == 1
    assert [t.conflict_id for t in extractor.tensions] == ["tension_2"]
    assert extractor.tensions[0].missing_dimensions == ("social_consensus",)
    assert "Fields to return: social_consensus\n" in build_prompt(extractor.tensions)
    saved = json.loads(row.raw_response)["narrative_elements"]["conflicts"]
    assert saved[1] == {**legacy, "social_consensus": "low", "conflict_id": "tension_2"}
    assert apply_moral_intensity(9306, extractor=extractor)["already_rated"] == 2
    assert extractor.calls == 1


def test_initial_prompt_and_saved_narrative_include_all_six_ratings(app_context, monkeypatch):
    from app.services.narrative.narrative_element_extractor import (
        NarrativeElementExtractor,
        NarrativeElements,
    )
    from app.services.step4_synthesis.template_loader import get_step4_template
    from app.utils.seed_step4_prompts import SIDECAR_DIR, seed_one
    from tests.extraction import step4_narrative_fixtures as fx

    name = "step4_narrative_tensions"
    seed_one(SIDECAR_DIR / f"{name}.md", replace=False)
    schema = get_step4_template(name).output_schema["fields"]
    for key in ("ratings", "additional"):
        assert set(RATINGS) <= schema[key]["items"].keys()

    response = {
        "ratings": [{"conflict_id": "tension_1", **RATINGS}],
        "additional": [{"entity1_label": "Disclose the risk", "entity2_label": "Keep confidence",
                        **RATINGS, "social_consensus": "low"}],
    }
    captured = {}
    monkeypatch.setattr("app.utils.llm_utils.streaming_completion",
                        fx.make_fake_streaming(json.dumps(response), captured))
    narrative = NarrativeElementExtractor(use_llm=False)
    narrative.llm_client = object()
    tensions, trace = narrative._enhance_tensions_with_llm(fx.tensions()[:1], fx.foundation(), 9307)
    assert "social_consensus: high | medium | low" in trace["prompt"]
    conflicts = NarrativeElements(case_id=9307, conflicts=tensions).to_dict()["conflicts"]
    assert [c["social_consensus"] for c in conflicts] == ["medium", "low"]
    assert all(is_rated(c) for c in conflicts)
    db.session.add(_phase4_row(9307, conflicts))
    db.session.commit()

    fallback = _FakeMIExtractor({})
    assert apply_moral_intensity(9307, extractor=fallback)["already_rated"] == 2
    assert fallback.calls == 0


def test_counts_missed_when_llm_omits(app_context):
    case_id = 9302
    row = _phase4_row(case_id, [{"conflict_id": "t1", "entity1_label": "A"}])
    original = row.raw_response
    db.session.add(row)
    db.session.commit()

    extractor = _FakeMIExtractor({})  # LLM returned no rating for t1
    stats = apply_moral_intensity(case_id, extractor=extractor)
    assert stats["newly_rated"] == 0
    assert stats["missed"] == 1
    assert row.raw_response == original


def test_intervening_edit_is_preserved(app_context):
    row = _phase4_row(9308, [{"conflict_id": "t1", "description": "original"}])
    db.session.add(row)
    db.session.commit()

    class ConcurrentEdit:
        def extract(self, case_id, tensions):
            updated = _phase4_row(case_id, [{"conflict_id": "t1", "description": "revised"}])
            with db.engine.begin() as connection:
                connection.execute(db.update(ExtractionPrompt).where(ExtractionPrompt.id == row.id)
                                   .values(raw_response=updated.raw_response))
            return {"t1": RATINGS}

    stats = apply_moral_intensity(9308, extractor=ConcurrentEdit())
    assert stats["newly_rated"] == 0 and stats["missed"] == 1
    assert json.loads(row.raw_response)["narrative_elements"]["conflicts"] == [
        {"conflict_id": "t1", "description": "revised"}
    ]
    assert apply_moral_intensity(9308, extractor=_FakeMIExtractor({"t1": RATINGS}))["newly_rated"] == 1


def test_no_unrated_skips_llm(app_context):
    case_id = 9303
    db.session.add(_phase4_row(case_id, [
        {"conflict_id": "t1", **{k: "high" for k in JONES_DIMS}}]))
    db.session.commit()

    extractor = _FakeMIExtractor({"t1": {"proximity": "direct"}})
    stats = apply_moral_intensity(case_id, extractor=extractor)
    assert stats == {"total": 1, "already_rated": 1, "newly_rated": 0, "missed": 0}
    assert extractor.calls == 0


def test_dry_run_skips_llm_and_write(app_context):
    case_id = 9304
    db.session.add(_phase4_row(case_id, [{"conflict_id": "t1", "entity1_label": "A"}]))
    db.session.commit()

    extractor = _FakeMIExtractor({"t1": {"proximity": "direct"}})
    stats = apply_moral_intensity(case_id, extractor=extractor, dry_run=True)
    assert extractor.calls == 0
    assert stats["total"] == 1
    row = (ExtractionPrompt.query.filter_by(case_id=case_id, concept_type="phase4_narrative")
           .order_by(ExtractionPrompt.created_at.desc()).first())
    assert "moral_intensity_backfilled_at" not in json.loads(row.raw_response)


def test_no_phase4_row_returns_empty(app_context):
    stats = apply_moral_intensity(9305, extractor=_FakeMIExtractor({}))
    assert stats == {"total": 0, "already_rated": 0, "newly_rated": 0, "missed": 0}
