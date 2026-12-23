"""Byte-parity tests for the batch-narrative Step-4 prompt migration.

Golden files were captured from the PRE-migration inline builders with the
inputs in step4_narrative_fixtures.
Each test drives the MIGRATED builder on the same inputs with
get_step4_template stubbed to render the sidecar body directly (jinja2, no
seeded DB, no LLM) and asserts the produced prompt is byte-identical to the
golden.

Documented deviations, applied to the goldens at capture time: step4_case_summary and
step4_timeline_phases (case_synthesizer/narrative.py) previously lacked
STYLE_FORMATTING_LINE; the migration adds it, so those two goldens carry the
STYLE line the pre-migration builders did not emit. Both tension fixtures
include the subsequent addition of social consensus to the rating prompt.
The opening fixture now covers the third-person narrative introduction.

The batch's templates contain no Jinja conditionals (all list blocks are
code-built and passed as strings), so most prompts need one golden;
step4_narrative_tensions additionally exercises the builder's empty-tensions
fallback ('None identified yet') as a reduced variant.
"""

from pathlib import Path

import jinja2
import pytest

from app.utils.seed_step4_prompts import SIDECAR_DIR, parse_sidecar, check_variables
from tests.extraction import step4_narrative_fixtures as fx

REPO = Path(__file__).resolve().parents[2]
GOLDEN_DIR = REPO / 'tests' / 'fixtures' / 'step4_prompt_golden'

BATCH_CONCEPT_TYPES = [
    'step4_narrative_characters',
    'step4_narrative_tensions',
    'step4_narrative_timeline',
    'step4_narrative_opening',
    'step4_narrative_insights',
    'step4_case_summary',
    'step4_timeline_phases',
]


class SidecarTemplate:
    """DB-row stand-in: renders the sidecar body exactly as
    ExtractionPromptTemplate.render does (default jinja2 settings)."""

    def __init__(self, concept_type):
        path = SIDECAR_DIR / f'{concept_type}.md'
        meta, body = parse_sidecar(path)
        check_variables(path, meta, body)
        self.body = body

    def render(self, **variables):
        return jinja2.Template(self.body).render(**variables)


def _fake_loader(concept_type):
    return SidecarTemplate(concept_type)


def golden(name):
    return (GOLDEN_DIR / f'{name}.txt').read_text()


@pytest.mark.parametrize('concept_type', BATCH_CONCEPT_TYPES)
def test_sidecar_declares_all_body_variables(concept_type):
    path = SIDECAR_DIR / f'{concept_type}.md'
    meta, body = parse_sidecar(path)
    check_variables(path, meta, body)


def test_characters_prompt_parity(monkeypatch):
    from app.services.narrative import narrative_element_extractor as mod

    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    captured = {}
    monkeypatch.setattr(
        'app.utils.llm_utils.streaming_completion',
        fx.make_fake_streaming('{"enhancements": [], "missing_characters": []}', captured))

    ex = mod.NarrativeElementExtractor.__new__(mod.NarrativeElementExtractor)
    ex.llm_client = object()
    ex._load_case_facts = lambda cid: fx.FACTS
    _, trace = ex._enhance_characters_with_llm(fx.characters(), fx.foundation(), fx.CASE_ID)

    assert trace is not None
    assert captured['prompt'] == golden('step4_narrative_characters')
    assert trace['prompt'] == captured['prompt']


def test_tensions_prompt_parity_full(monkeypatch):
    from app.services.narrative import narrative_element_extractor as mod

    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    captured = {}
    monkeypatch.setattr(
        'app.utils.llm_utils.streaming_completion',
        fx.make_fake_streaming('{"ratings": [], "additional": []}', captured))

    ex = mod.NarrativeElementExtractor.__new__(mod.NarrativeElementExtractor)
    ex.llm_client = object()
    _, trace = ex._enhance_tensions_with_llm(fx.tensions(), fx.foundation(), fx.CASE_ID)

    assert trace is not None
    assert captured['prompt'] == golden('step4_narrative_tensions')


def test_tensions_prompt_parity_empty(monkeypatch):
    from app.services.narrative import narrative_element_extractor as mod

    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    captured = {}
    monkeypatch.setattr(
        'app.utils.llm_utils.streaming_completion',
        fx.make_fake_streaming('{"ratings": [], "additional": []}', captured))

    ex = mod.NarrativeElementExtractor.__new__(mod.NarrativeElementExtractor)
    ex.llm_client = object()
    _, trace = ex._enhance_tensions_with_llm([], fx.foundation(), fx.CASE_ID)

    assert trace is not None
    assert captured['prompt'] == golden('step4_narrative_tensions__empty')


def test_timeline_prompt_parity(monkeypatch):
    from app.services.narrative import timeline_constructor as mod

    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    captured = {}
    monkeypatch.setattr(
        'app.utils.llm_utils.streaming_completion',
        fx.make_fake_streaming('[]', captured))

    tc = mod.TimelineConstructor.__new__(mod.TimelineConstructor)
    tc.llm_client = object()
    _, trace = tc._enhance_timeline_with_llm(fx.timeline_events(), None, fx.CASE_ID)

    assert trace is not None
    assert captured['prompt'] == golden('step4_narrative_timeline')


def test_opening_prompt_parity(monkeypatch):
    from app.services.narrative import opening as mod

    client = fx.FakeAnthropicClient(['Engineer A inspects a garage.'])
    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    monkeypatch.setattr(mod, 'get_llm_client', lambda: client)
    monkeypatch.setattr(mod, '_load_case_facts', lambda cid: fx.FACTS)
    opening = mod.generate_narrative_opening(fx.CASE_ID, fx.narrative_elements_for_opening())
    assert opening.protagonist_label == 'Engineer A'
    assert opening.opening_context == 'Engineer A inspects a garage.'
    assert client.messages.prompts == [golden('step4_narrative_opening')]
    assert opening.llm_traces[0]['prompt'] == client.messages.prompts[0]


def test_insights_prompt_parity(monkeypatch):
    from app.services.narrative import insight_deriver as mod

    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    captured = {}
    monkeypatch.setattr(
        'app.utils.llm_utils.streaming_completion',
        fx.make_fake_streaming('{}', captured))

    ins = mod.InsightDeriver.__new__(mod.InsightDeriver)
    ins.llm_client = object()
    _, trace = ins._generate_insights_with_llm(
        fx.narrative_elements_for_insights(), fx.principles(), [], fx.TRANSFORMATION_TYPE)

    assert trace is not None
    assert captured['prompt'] == golden('step4_narrative_insights')


def test_case_summary_and_timeline_phases_parity(monkeypatch):
    # DEVIATION (documented in the module docstring): these two goldens carry
    # STYLE_FORMATTING_LINE, which the pre-migration builders did not emit;
    # it was inserted into the captured prompts at golden-capture time.
    from app.services.case_synthesizer import narrative as mod

    monkeypatch.setattr(mod, 'get_step4_template', _fake_loader)
    mix = mod.NarrativeConstructionMixin()
    mix.llm_client = fx.FakeAnthropicClient(['A summary.', '```json\n[]\n```'])

    _, traces = mix._construct_narrative_with_llm(
        fx.CASE_ID, fx.case_document(), fx.foundation(),
        fx.canonical_points(), fx.conclusions())

    assert len(mix.llm_client.messages.prompts) == 2
    summary_prompt, timeline_prompt = mix.llm_client.messages.prompts
    assert summary_prompt == golden('step4_case_summary')
    assert timeline_prompt == golden('step4_timeline_phases')
    assert len(traces) == 2
    assert traces[0].prompt == summary_prompt
    assert traces[1].prompt == timeline_prompt
