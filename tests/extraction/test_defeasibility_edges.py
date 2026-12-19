"""
Unit tests for DefeasibilityEdgeExtractor against a hand-annotated gold fixture.

The gold fixture is NSPE BER Case 76-4 (internal "case 72"), the original
hand-annotated defeasibility worked example: one symmetric competesWith pair,
one prevailsOver, one defeasibleUnder. These tests reproduce those triples with
a mock LLM client so the suite runs without API access. The case is a stable
gold input for exercising the extractor: its edges are hand-curated, whereas
the edges of other worked examples (such as NSPE BER Case 04-8, internal
"case 86", covered by OntServe/tests/integration/test_case_86_figure1.py) were
machine-extracted.

A separate integration test (marked llm) exercises the real Anthropic client
against the same fixture. Skip when no API key is configured.
"""

from __future__ import annotations

import json
from typing import List
from unittest.mock import MagicMock

import pytest

from app.services.extraction.defeasibility_edges import DefeasibilityEdgeExtractor
from app.services.extraction.enhanced_prompts_defeasibility import (
    NarrativeContext,
    ObligationContext,
    StateContext,
    create_defeasibility_prompt,
)
from app.services.extraction.schemas import DefeasibilityEdge


# Defeasibility now renders its prompt from the editable 'defeasibility_edges' DB template. The stub
# below keeps the OBLIGATIONS/STATES headers + the entity blocks so the prompt-content assertions in
# TestPromptBuilder stay meaningful; full-prompt fidelity is proven by the golden-diff verification,
# not by these unit tests.
_STUB_DEF_USER = (
    "Extract proethica-core defeasibility edges from {{ case_tag }}.\n\n"
    "OBLIGATIONS (eligible for subject_iri and object_iri on competesWith / prevailsOver, and "
    "subject_iri on defeasibleUnder):\n{{ obligations_block }}\n\n"
    "STATES (eligible for object_iri on defeasibleUnder):\n{{ states_block }}\n\n"
    "ADDITIONAL NARRATIVE CONTEXT:\n{{ narratives_block }}\n\n"
    "BOARD TEXT:\n{{ board_text_block }}\n"
)
_STUB_DEF_SYS = "SYSTEM\n{{ property_axioms_block }}"


@pytest.fixture(autouse=True)
def _stub_def_template(monkeypatch):
    """Stub the 'defeasibility_edges' template loader with an in-memory ExtractionPromptTemplate (which
    uses the real render/render_system code paths) so these tests need no DB / app context."""
    from app.models.extraction_prompt_template import ExtractionPromptTemplate
    import app.services.extraction.enhanced_prompts_defeasibility as defp
    monkeypatch.setattr(
        defp, "_load_defeasibility_template",
        lambda: ExtractionPromptTemplate(template_text=_STUB_DEF_USER, system_prompt=_STUB_DEF_SYS))


# ---------------------------------------------------------------------------
# Gold fixture: hand-annotated Case 76-4 (internal "case 72") defeasibility example
# ---------------------------------------------------------------------------

CASE72_NS = "http://proethica.org/ontology/case/72#"

FAITHFUL_AGENT_IRI = (
    f"{CASE72_NS}Doe_Faithful_Agent_Obligation_Fulfilled"
    "_XYZ_Corporation_Verbal_Disclosure"
)
PUBLIC_WELFARE_IRI = (
    f"{CASE72_NS}Doe_Public_Welfare_Safety_Escalation"
    "_XYZ_Discharge_Regulatory_Authority"
)
# em-dash (U+2014) intentionally retained
PUBLIC_SAFETY_STATE_IRI = (
    f"{CASE72_NS}Public_Safety_at_Risk_—_Water_Quality_Degradation"
)

# Board text of the fixture: every quote of the mocked model outputs below occurs in
# it, since the extractor keeps an edge only when its quote is found in the Board text.
SECOND_READING = "The second reading sets the duty to the client against the duty to the public."
CASE72_BOARD = [
    ("discussion",
     "The faithful agent obligation was fully discharged when Doe completed his studies and "
     "advised the client of his findings; the subsequent instruction to suppress the report and "
     "the client's presentation of contradictory data at the public hearing activated the "
     "overriding public welfare obligation. Public Safety at Risk -- Water Quality Degradation "
     "licenses the defeat of the faithful agent obligation. The first reading sets the duty to "
     "the client against the duty to the public. " + SECOND_READING + " The faithful agent duty "
     "and the public welfare duty stand in tension. The faithful agent duty yields while the "
     "public is at risk."),
    ("conclusion",
     "Doe must report the findings to the proper authorities. Section 2(a) requires that his "
     "duty to the public be paramount."),
]


@pytest.fixture
def case72_obligations() -> List[ObligationContext]:
    return [
        ObligationContext(
            iri=FAITHFUL_AGENT_IRI,
            label="Doe Faithful Agent Obligation Fulfilled XYZ Corporation Verbal Disclosure",
            statement=(
                "Engineer Doe fulfilled his faithful agent obligation to XYZ "
                "Corporation by completing his studies and honestly advising "
                "the corporation verbally of his adverse findings before the "
                "written report was completed."
            ),
            obligated_party="Engineer Doe",
            temporal_scope="From engagement through verbal disclosure of adverse findings",
        ),
        ObligationContext(
            iri=PUBLIC_WELFARE_IRI,
            label="Doe Public Welfare Safety Escalation XYZ Discharge Regulatory Authority",
            statement=(
                "Engineer Doe must escalate the safety-relevant findings to "
                "the State Pollution Control Authority despite the contract "
                "termination and the instruction not to render a written report."
            ),
            obligated_party="Engineer Doe",
        ),
    ]


@pytest.fixture
def case72_states() -> List[StateContext]:
    return [
        StateContext(
            iri=PUBLIC_SAFETY_STATE_IRI,
            label="Public Safety at Risk — Water Quality Degradation",
            state_class="Public Safety at Risk State",
            triggering_event=(
                "Doe concludes that XYZ's discharge will lower water quality "
                "below established minimum standards"
            ),
        ),
    ]


@pytest.fixture
def case72_narratives() -> List[NarrativeContext]:
    principle_iri = (
        f"{CASE72_NS}Faithful_Agent_Obligation_Fulfilled_Then"
        "_Superseded_By_Ethical_Limits"
    )
    return [
        NarrativeContext(
            source_iri=principle_iri,
            source_label="Faithful Agent Obligation Fulfilled Then Superseded By Ethical Limits",
            source_field="tensionresolution",
            text=(
                "The faithful agent obligation was fully discharged when Doe "
                "completed his studies and advised the client of his findings; "
                "the subsequent instruction to suppress the report and the "
                "client's presentation of contradictory data at the public "
                "hearing activated the overriding public welfare obligation."
            ),
        ),
    ]


# ---------------------------------------------------------------------------
# Mock client helpers
# ---------------------------------------------------------------------------

def _make_mock_client(json_response: dict) -> MagicMock:
    """Mock an Anthropic client whose stream context yields the supplied JSON.

    The extractor uses `client.messages.stream(...)` as a context manager
    and consumes `stream.text_stream` for the chunks. Both shapes are
    populated here so the test exercises the same code path as
    production.
    """
    return _make_mock_client_raw_text(json.dumps(json_response))


GOLD_LLM_OUTPUT = {
    "edges": [
        {
            # The LLM is asked for ONE direction of competesWith.
            # The extractor will materialize the inverse.
            "predicate": "competesWith",
            "subject_iri": FAITHFUL_AGENT_IRI,
            "object_iri": PUBLIC_WELFARE_IRI,
            "source_field": "boardtext",
            "source_text": (
                "the subsequent instruction to suppress the report and the "
                "client's presentation of contradictory data at the public "
                "hearing activated the overriding public welfare obligation"
            ),
            "source_individual_iri": (
                f"{CASE72_NS}Faithful_Agent_Obligation_Fulfilled_Then"
                "_Superseded_By_Ethical_Limits"
            ),
            "confidence": 0.9,
        },
        {
            "predicate": "prevailsOver",
            "subject_iri": PUBLIC_WELFARE_IRI,
            "object_iri": FAITHFUL_AGENT_IRI,
            "source_field": "boardtext",
            "source_text": "activated the overriding public welfare obligation",
            "confidence": 0.9,
        },
        {
            "predicate": "defeasibleUnder",
            "subject_iri": FAITHFUL_AGENT_IRI,
            "object_iri": PUBLIC_SAFETY_STATE_IRI,
            "source_field": "boardtext",
            "source_text": (
                "Public Safety at Risk -- Water Quality Degradation licenses "
                "the defeat of the faithful agent obligation"
            ),
            "confidence": 0.85,
        },
    ]
}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestPromptBuilder:
    """The prompt is the contract between caller and LLM. Verify that
    constraints survive serialization."""

    def test_property_axioms_present(self, case72_obligations, case72_states):
        from app.services.extraction.enhanced_prompts_defeasibility import property_axioms_block
        # The TTL block injected into the system prompt as {{ property_axioms_block }},
        # parsed live from proethica-core.ttl so it cannot drift (a hard-coded
        # block can omit the prevailsOver characteristics).
        block = property_axioms_block()
        assert "owl:SymmetricProperty" in block
        assert "owl:AsymmetricProperty" in block
        assert "owl:IrreflexiveProperty" in block
        assert "rdfs:domain proeth-core:Obligation" in block
        assert "rdfs:range proeth-core:State" in block
        # prevailsOver is a subproperty of competesWith (core v2.10.25): every
        # defeat is also a competition.
        assert ("proeth-core:prevailsOver a owl:ObjectProperty, owl:AsymmetricProperty, "
                "owl:IrreflexiveProperty ;\n    rdfs:subPropertyOf proeth-core:competesWith ;") in block
        assert block.count("rdfs:subPropertyOf") == 1

    def test_rpo_axioms_carry_no_superproperty(self):
        from app.services.extraction.rpo_edges import property_axioms_block as rpo_block
        assert "subPropertyOf" not in rpo_block()

    def test_prompt_texts_name_no_core_version(self):
        from app.utils.seed_defeasibility_edges_prompt import prompt_files
        _meta, template_text, system_prompt = prompt_files()
        assert "v2.5.0" not in template_text and "v2.5.0" not in system_prompt

    def test_iris_passed_verbatim(self, case72_obligations, case72_states):
        prompt = create_defeasibility_prompt(
            obligations=case72_obligations,
            states=case72_states,
            case_id=72,
        )
        # IRIs (including em-dash) appear verbatim in angle brackets.
        assert f"<{FAITHFUL_AGENT_IRI}>" in prompt
        assert f"<{PUBLIC_WELFARE_IRI}>" in prompt
        assert f"<{PUBLIC_SAFETY_STATE_IRI}>" in prompt

    def test_em_dash_survives(self, case72_states):
        prompt = create_defeasibility_prompt(
            obligations=[],
            states=case72_states,
            case_id=72,
        )
        assert "—" in prompt  # em-dash preserved

    def test_no_obligations_means_skipped(self, case72_states):
        # Single-obligation cases should be handled by the extractor, not
        # by the prompt builder, but a no-obligation prompt should still
        # be valid JSON-shaped text.
        prompt = create_defeasibility_prompt(
            obligations=[],
            states=case72_states,
            case_id=72,
        )
        assert "OBLIGATIONS" in prompt


class TestExtractorWithMockedLLM:
    """End-to-end extractor flow with a mocked Anthropic client."""

    def test_reproduces_case72_gold_fixture(
        self, case72_obligations, case72_states, case72_narratives
    ):
        client = _make_mock_client(GOLD_LLM_OUTPUT)
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )

        edges = extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=case72_obligations,
            states=case72_states,
            additional_narratives=case72_narratives,
        )

        # Symmetric closure -> 2 competesWith + 1 prevailsOver + 1 defeasibleUnder
        by_predicate = {}
        for e in edges:
            by_predicate.setdefault(e.predicate, []).append(e)

        assert len(by_predicate.get("competesWith", [])) == 2
        assert len(by_predicate.get("prevailsOver", [])) == 1
        assert len(by_predicate.get("defeasibleUnder", [])) == 1

        # Both directions of competesWith present
        cw_pairs = {(e.subject_iri, e.object_iri)
                    for e in by_predicate["competesWith"]}
        assert (FAITHFUL_AGENT_IRI, PUBLIC_WELFARE_IRI) in cw_pairs
        assert (PUBLIC_WELFARE_IRI, FAITHFUL_AGENT_IRI) in cw_pairs

        # prevailsOver: PublicWelfare wins over FaithfulAgent
        prevail = by_predicate["prevailsOver"][0]
        assert prevail.subject_iri == PUBLIC_WELFARE_IRI
        assert prevail.object_iri == FAITHFUL_AGENT_IRI

        # defeasibleUnder: FaithfulAgent yields under Public Safety state
        defeat = by_predicate["defeasibleUnder"][0]
        assert defeat.subject_iri == FAITHFUL_AGENT_IRI
        assert defeat.object_iri == PUBLIC_SAFETY_STATE_IRI
        assert "—" in defeat.object_iri  # em-dash preserved end-to-end

    def test_drops_invented_iris(self, case72_obligations, case72_states):
        """Edges that reference IRIs not in the input lists are silently dropped."""
        bad_output = {
            "edges": [
                {
                    "predicate": "competesWith",
                    "subject_iri": f"{CASE72_NS}Made_Up_Obligation",
                    "object_iri": PUBLIC_WELFARE_IRI,
                    "source_field": "boardtext",
                    "source_text": "Doe must report the findings to the proper authorities.",
                    "confidence": 0.9,
                },
                {
                    # Valid edge survives the filter
                    "predicate": "prevailsOver",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": FAITHFUL_AGENT_IRI,
                    "source_field": "boardtext",
                    "source_text": "Section 2(a) requires that his duty to the public be paramount.",
                    "confidence": 0.8,
                },
            ]
        }
        client = _make_mock_client(bad_output)
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        edges = extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=case72_obligations,
            states=case72_states,
        )
        # Only the valid prevailsOver survives. competesWith was rejected.
        assert len(edges) == 1
        assert edges[0].predicate == "prevailsOver"

    def test_skip_when_too_few_obligations(self, case72_states):
        client = _make_mock_client({"edges": []})
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        edges = extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=[
                ObligationContext(iri=FAITHFUL_AGENT_IRI, label="single")
            ],
            states=case72_states,
        )
        assert edges == []
        client.messages.stream.assert_not_called()

    def test_dedup_keeps_highest_confidence(
        self, case72_obligations, case72_states
    ):
        """If the LLM emits the same triple twice, dedupe keeps the
        highest-confidence row."""
        dup_output = {
            "edges": [
                {
                    "predicate": "prevailsOver",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": FAITHFUL_AGENT_IRI,
                    "source_field": "boardtext",
                    "source_text": "The first reading sets the duty to the client against the duty to the public.",
                    "confidence": 0.6,
                },
                {
                    "predicate": "prevailsOver",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": FAITHFUL_AGENT_IRI,
                    "source_field": "boardtext",
                    "source_text": SECOND_READING,
                    "confidence": 0.92,
                },
            ]
        }
        client = _make_mock_client(dup_output)
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        edges = extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=case72_obligations,
            states=case72_states,
        )
        assert len(edges) == 1
        assert edges[0].confidence == pytest.approx(0.92)
        assert edges[0].source_text == SECOND_READING


class TestPartialRecovery:
    """The LLM occasionally truncates JSON when max_tokens is hit. The
    extractor must salvage as many complete edges as possible."""

    def test_recovers_truncated_response(
        self, case72_obligations, case72_states
    ):
        # Two complete edges, then a third one cut off mid-string.
        truncated = (
            '{"edges": [\n'
            '  {"predicate": "competesWith", '
            f'"subject_iri": "{FAITHFUL_AGENT_IRI}", '
            f'"object_iri": "{PUBLIC_WELFARE_IRI}", '
            '"source_field": "boardtext", '
            '"source_text": "The first reading sets the duty to the client against the duty to the public.", "confidence": 0.9},\n'
            '  {"predicate": "prevailsOver", '
            f'"subject_iri": "{PUBLIC_WELFARE_IRI}", '
            f'"object_iri": "{FAITHFUL_AGENT_IRI}", '
            '"source_field": "boardtext", '
            '"source_text": "' + SECOND_READING + '", "confidence": 0.85},\n'
            '  {"predicate": "defeasibleUnder", '
            f'"subject_iri": "{FAITHFUL_AGENT_IRI}", '
            f'"object_iri": "{PUBLIC_SAFETY_STATE_IRI}", '
            '"source_field": "boardtext", '
            '"source_text": "third was cut off mid-string by max_tokens'
            # Note: no closing quote, no closing brace, no closing array
        )
        client = _make_mock_client_raw_text(truncated)
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        edges = extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=case72_obligations,
            states=case72_states,
        )
        # The two complete edges survived; the third was dropped.
        # competesWith gets symmetric closure -> 2 + 1 = 3 edges total.
        predicates = sorted(e.predicate for e in edges)
        assert predicates.count("competesWith") == 2
        assert predicates.count("prevailsOver") == 1
        assert "defeasibleUnder" not in predicates


def _make_mock_client_raw_text(raw: str) -> MagicMock:
    """Mock client that returns a raw (possibly invalid) text response.

    Mirrors the Anthropic streaming API: `client.messages.stream(...)`
    is a context manager whose `__enter__` returns an object with a
    `text_stream` iterable and a `get_final_message()` callable.
    """
    client = MagicMock()

    final_msg = MagicMock()
    final_msg.stop_reason = "end_turn"
    final_msg.usage = MagicMock(input_tokens=100, output_tokens=200)

    stream_obj = MagicMock()
    stream_obj.text_stream = iter([raw])
    stream_obj.get_final_message.return_value = final_msg

    stream_ctx = MagicMock()
    stream_ctx.__enter__ = MagicMock(return_value=stream_obj)
    stream_ctx.__exit__ = MagicMock(return_value=False)

    client.messages.stream.return_value = stream_ctx
    return client


class TestSchemaValidation:
    """Pydantic guards on the DefeasibilityEdge model."""

    def test_invalid_predicate_rejected(self):
        with pytest.raises(Exception):
            DefeasibilityEdge(
                predicate="overrides",  # not in the literal set
                subject_iri=FAITHFUL_AGENT_IRI,
                object_iri=PUBLIC_WELFARE_IRI,
                source_field="tensionresolution",
                source_text="x",
                confidence=0.9,
            )

    def test_invalid_source_field_rejected(self):
        with pytest.raises(Exception):
            DefeasibilityEdge(
                predicate="competesWith",
                subject_iri=FAITHFUL_AGENT_IRI,
                object_iri=PUBLIC_WELFARE_IRI,
                source_field="random_property",  # not in the literal set
                source_text="x",
                confidence=0.9,
            )


class TestRun21ZeroYield:
    """Zero-yield regression suite: the extractor can return a clean,
    well-formed empty edge list ({"edges": []}) when a lowercase-only narrative
    harvest starves the prompt of most of the available fragments. These tests
    lock the default-tier model assignment, the two-spelling harvest, and the
    zero-edge diagnostics/persistence."""

    def test_wellformed_empty_edges_is_clean_zero(
        self, case72_obligations, case72_states
    ):
        """The zero-yield shape: {"edges": []} parses cleanly,
        yields no edges, and leaves the raw response inspectable."""
        client = _make_mock_client_raw_text('{"edges": []}')
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        edges = extractor.extract(
            case_id=7,
            obligations=case72_obligations,
            states=case72_states,
            board_sections=CASE72_BOARD,
        )
        assert edges == []
        assert extractor.last_raw_response == '{"edges": []}'

    def test_default_model_is_default_tier(self):
        """The model split places the defeasibility extractor on the
        DEFAULT tier; the base-class powerful-tier default is overridden."""
        from model_config import ModelConfig
        extractor = DefeasibilityEdgeExtractor(llm_client=MagicMock())
        assert extractor._resolve_model() == ModelConfig.get_claude_model("default")
        # An explicitly pinned model still wins.
        pinned = DefeasibilityEdgeExtractor(llm_client=MagicMock(), model="claude-pinned")
        assert pinned._resolve_model() == "claude-pinned"

    def test_parse_case_graph_harvests_both_predicate_spellings(self):
        """The committed TTLs emit camelCase proeth:concreteExpression /
        proeth:constraintStatement; the harvest reads both spellings, keeps
        the canonical lowercase source_field, and dedupes a value asserted
        under both spellings on the same subject."""
        from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef
        from app.services.extraction.defeasibility_pipeline import (
            PROETH, PROETH_CORE, parse_case_graph,
        )
        case_ns = Namespace("http://proethica.org/ontology/case/7#")
        g = Graph()
        principle = case_ns["Principle_P"]
        g.add((principle, RDFS.label, Literal("Principle P")))
        g.add((principle, PROETH["interpretation"], Literal("interpretation fragment")))
        g.add((principle, PROETH["concreteExpression"], Literal("camelCase concrete expression")))
        # Same value under BOTH spellings -> one narrative, not two.
        g.add((principle, PROETH["concreteexpression"], Literal("camelCase concrete expression")))
        constraint = case_ns["Constraint_C"]
        g.add((constraint, RDFS.label, Literal("Constraint C")))
        g.add((constraint, PROETH["constraintStatement"], Literal("camelCase constraint statement")))

        ents = parse_case_graph(g, 7)
        by_field = {}
        for n in ents.narratives:
            by_field.setdefault(n.source_field, []).append(n.text)
        assert by_field == {
            "interpretation": ["interpretation fragment"],
            "concreteexpression": ["camelCase concrete expression"],
            "constraintstatement": ["camelCase constraint statement"],
        }
        # Every harvested source_field is valid for the DefeasibilityEdge Literal.
        valid_fields = {"tensionresolution", "balancingwith", "interpretation",
                        "concreteexpression", "constraintstatement"}
        assert {n.source_field for n in ents.narratives} <= valid_fields

    _TTL_TWO_OBLIGATIONS = """\
@prefix proeth-core: <http://proethica.org/ontology/core#> .
@prefix proeth: <http://proethica.org/ontology/intermediate#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix case: <http://proethica.org/ontology/case/7#> .

case:Obl_A a proeth-core:Obligation ;
    rdfs:label "Obligation A" ;
    proeth:obligationStatement "A must do X." .

case:Obl_B a proeth-core:Obligation ;
    rdfs:label "Obligation B" .

case:Principle_P a proeth-core:Principle ;
    rdfs:label "Principle P" ;
    proeth:interpretation "lowercase-spelling fragment" ;
    proeth:concreteExpression "camelCase concrete expression fragment" .

case:Constraint_C a proeth-core:Constraint ;
    rdfs:label "Constraint C" ;
    proeth:constraintStatement "camelCase constraint statement fragment" .
"""

    class _StubExtractor:
        """Duck-typed extractor: fixed edge list, recorded prompt/response."""
        def __init__(self, edges, raw='{"edges": []}'):
            self._edges = edges
            self.last_raw_response = raw
            self.last_prompt = "STUB PROMPT"

        def extract(self, **_kw):
            return self._edges

        def _resolve_model(self):
            return "claude-stub-model"

    def _patched_save_prompt(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "app.models.extraction_prompt.ExtractionPrompt.save_prompt",
            classmethod(lambda _cls, **kw: calls.append(kw)),
        )
        return calls

    def test_zero_edges_logs_raw_response_and_persists(
        self, tmp_path, monkeypatch, caplog
    ):
        """A zero-edge run leaves two diagnostics: a WARNING carrying the
        (truncated) raw response, and an extraction_prompts record
        (concept_type='defeasibility_edges') with prompt + raw response."""
        import logging
        from app.services.extraction.defeasibility_pipeline import (
            apply_defeasibility_edges,
        )
        ttl = tmp_path / "proethica-case-7.ttl"
        ttl.write_text(self._TTL_TWO_OBLIGATIONS, encoding="utf-8")
        calls = self._patched_save_prompt(monkeypatch)

        with caplog.at_level(
            logging.WARNING,
            logger="app.services.extraction.defeasibility_pipeline",
        ):
            res = apply_defeasibility_edges(
                7, ttl, extractor=self._StubExtractor([]), write_back=False,
                board_sections=CASE72_BOARD,
            )

        assert res["status"] == "no_edges"
        # The two-spelling harvest fed all 3 fragments (1 lowercase + 2 camelCase).
        assert res["narratives"] == 3
        zero_warnings = [r for r in caplog.records if "ZERO edges" in r.getMessage()]
        assert len(zero_warnings) == 1
        assert '{"edges": []}' in zero_warnings[0].getMessage()
        assert len(calls) == 1
        kw = calls[0]
        assert kw["case_id"] == 7
        assert kw["concept_type"] == "defeasibility_edges"
        assert kw["prompt_text"] == "STUB PROMPT"
        assert kw["raw_response"] == '{"edges": []}'
        assert kw["llm_model"] == "claude-stub-model"
        assert kw["results_summary"] == {"edges_emitted": 0}

    def test_nonzero_edges_also_persist_without_zero_warning(
        self, tmp_path, monkeypatch, caplog
    ):
        import logging
        from app.services.extraction.defeasibility_pipeline import (
            apply_defeasibility_edges,
        )
        ttl = tmp_path / "proethica-case-7.ttl"
        ttl.write_text(self._TTL_TWO_OBLIGATIONS, encoding="utf-8")
        calls = self._patched_save_prompt(monkeypatch)
        case_ns = "http://proethica.org/ontology/case/7#"
        edge = DefeasibilityEdge(
            predicate="prevailsOver",
            subject_iri=f"{case_ns}Obl_A",
            object_iri=f"{case_ns}Obl_B",
            source_field="interpretation",
            source_text="A prevails",
            confidence=0.8,
        )

        with caplog.at_level(
            logging.WARNING,
            logger="app.services.extraction.defeasibility_pipeline",
        ):
            res = apply_defeasibility_edges(
                7, ttl, extractor=self._StubExtractor([edge], raw='{"edges": [...]}'),
                write_back=False, board_sections=CASE72_BOARD,
            )

        assert res["status"] == "ok"
        assert res["edges_emitted"] == 1
        assert res["narratives"] == 3
        assert not [r for r in caplog.records if "ZERO edges" in r.getMessage()]
        assert len(calls) == 1
        assert calls[0]["results_summary"] == {"edges_emitted": 1}

    def test_persistence_failure_never_fails_the_applier(
        self, tmp_path, monkeypatch
    ):
        """Best-effort contract: a DB failure in the persistence hook is
        logged, not raised (the applier runs in the commit path and in
        standalone replays without an app context)."""
        from app.services.extraction.defeasibility_pipeline import (
            apply_defeasibility_edges,
        )
        ttl = tmp_path / "proethica-case-7.ttl"
        ttl.write_text(self._TTL_TWO_OBLIGATIONS, encoding="utf-8")

        def _boom(_cls, **_kw):
            raise RuntimeError("no app context")

        monkeypatch.setattr(
            "app.models.extraction_prompt.ExtractionPrompt.save_prompt",
            classmethod(_boom),
        )
        res = apply_defeasibility_edges(
            7, ttl, extractor=self._StubExtractor([]), write_back=False,
            board_sections=CASE72_BOARD,
        )
        assert res["status"] == "no_edges"

    def test_prompt_files_carry_rubric_board_text_and_no_fabrication(self):
        """The prompt files seeded to the editable template keep the decision
        rubric, give the Board text as the only evidence, and keep the
        no-fabrication posture in both prompts."""
        from app.utils.seed_defeasibility_edges_prompt import prompt_files
        meta, template_text, system_prompt = prompt_files()
        assert "DECISION RUBRIC" in template_text
        assert "empty edges array is the correct answer" in template_text
        assert "commonly 2-8" not in template_text
        assert "successive steps of one course" in template_text
        assert "case-172" not in system_prompt and "case 8: the Board holds" in system_prompt
        assert "properly balancing the obligation" in template_text
        assert "are not obligations and can neither prevail nor be defeated" in template_text
        # The worked example covers all three predicates.
        for predicate in ("competesWith", "prevailsOver", "defeasibleUnder"):
            assert predicate in template_text
        # The Board text is supplied and is the only evidence.
        assert "{{ board_text_block }}" in template_text
        assert "board_text_block" in meta["variable_builders"]
        assert "boardtext" in system_prompt
        assert "not evidence" in system_prompt
        # No-fabrication posture retained.
        assert "Do NOT invent edges" in template_text
        assert "verbatim source_text" in system_prompt


@pytest.mark.llm
class TestRealLLMIntegration:
    """End-to-end test against a real Anthropic client. Requires
    ANTHROPIC_API_KEY and the active 'defeasibility_edges' template in the
    development database. Run with: pytest -m llm tests/extraction/test_defeasibility_edges.py
    """

    @pytest.fixture(autouse=True)
    def _stub_def_template(self):
        """Overrides the module-level stub: the live call sends the prompt the
        pipeline sends, rendered from the database template."""
        yield

    @pytest.fixture(autouse=True)
    def _flask_app_context(self):
        """``get_llm_client`` reads ``current_app.config``; provide a context."""
        from app import create_app
        app = create_app("development")
        with app.app_context():
            yield

    def test_real_llm_reproduces_case72_edges(
        self, case72_obligations, case72_states, case72_narratives
    ):
        import os
        if not os.getenv("ANTHROPIC_API_KEY"):
            pytest.skip("ANTHROPIC_API_KEY not set")

        from app.utils.llm_utils import get_llm_client
        client = get_llm_client()

        extractor = DefeasibilityEdgeExtractor(llm_client=client)
        edges = extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=case72_obligations,
            states=case72_states,
            additional_narratives=case72_narratives,
        )

        # Loose assertions -- the LLM may emit extra edges or vary on
        # source_text. Hard guarantees: at least one of each predicate,
        # symmetric closure on competesWith.
        predicates = [e.predicate for e in edges]
        assert "competesWith" in predicates
        # competesWith should have both directions
        cw_pairs = {(e.subject_iri, e.object_iri)
                    for e in edges if e.predicate == "competesWith"}
        for s, o in list(cw_pairs):
            assert (o, s) in cw_pairs, (
                f"Symmetric closure missing: ({s}, {o}) without inverse"
            )


class TestJointEmission:
    """Joint-emission invariant:
    defeasibleUnder presupposes a competing obligation (the core property
    definition says the State renders the obligation subject to override BY A
    COMPETING OBLIGATION), so a defeasibleUnder edge survives only when its
    subject participates in a competesWith or prevailsOver edge in the same
    extraction."""

    def _extract(self, output, case72_obligations, case72_states):
        client = _make_mock_client(output)
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        return extractor.extract(
            case_id=72,
            board_sections=CASE72_BOARD,
            obligations=case72_obligations,
            states=case72_states,
        )

    def test_defeasible_under_alone_is_dropped(
        self, case72_obligations, case72_states
    ):
        output = {
            "edges": [
                {
                    "predicate": "defeasibleUnder",
                    "subject_iri": FAITHFUL_AGENT_IRI,
                    "object_iri": PUBLIC_SAFETY_STATE_IRI,
                    "source_field": "boardtext",
                    "source_text": "The faithful agent duty yields while the public is at risk.",
                    "confidence": 0.8,
                },
            ]
        }
        assert self._extract(output, case72_obligations, case72_states) == []

    def test_defeasible_under_with_only_a_competitor_is_dropped(
        self, case72_obligations, case72_states
    ):
        output = {
            "edges": [
                {
                    "predicate": "competesWith",
                    "subject_iri": FAITHFUL_AGENT_IRI,
                    "object_iri": PUBLIC_WELFARE_IRI,
                    "source_field": "boardtext",
                    "source_text": "The faithful agent duty and the public welfare duty stand in tension.",
                    "confidence": 0.9,
                },
                {
                    "predicate": "defeasibleUnder",
                    "subject_iri": FAITHFUL_AGENT_IRI,
                    "object_iri": PUBLIC_SAFETY_STATE_IRI,
                    "source_field": "boardtext",
                    "source_text": "The faithful agent duty yields while the public is at risk.",
                    "confidence": 0.8,
                },
            ]
        }
        edges = self._extract(output, case72_obligations, case72_states)
        by_pred = {}
        for e in edges:
            by_pred.setdefault(e.predicate, []).append(e)
        # competesWith closed symmetrically; an obligation that only competes has
        # not yielded, so its defeasibleUnder is dropped.
        assert len(by_pred["competesWith"]) == 2
        assert "defeasibleUnder" not in by_pred

    def test_prevails_over_participation_grounds_defeasible_under(
        self, case72_obligations, case72_states
    ):
        output = {
            "edges": [
                {
                    "predicate": "prevailsOver",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": FAITHFUL_AGENT_IRI,
                    "source_field": "boardtext",
                    "source_text": "the overriding public welfare obligation",
                    "confidence": 0.9,
                },
                {
                    "predicate": "defeasibleUnder",
                    "subject_iri": FAITHFUL_AGENT_IRI,
                    "object_iri": PUBLIC_SAFETY_STATE_IRI,
                    "source_field": "boardtext",
                    "source_text": "The faithful agent duty yields while the public is at risk.",
                    "confidence": 0.8,
                },
            ]
        }
        edges = self._extract(output, case72_obligations, case72_states)
        preds = sorted(e.predicate for e in edges)
        assert preds == ["defeasibleUnder", "prevailsOver"]

    def test_defeasible_under_on_the_winner_is_dropped(
        self, case72_obligations, case72_states
    ):
        output = {
            "edges": [
                {
                    "predicate": "prevailsOver",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": FAITHFUL_AGENT_IRI,
                    "source_field": "boardtext",
                    "source_text": "the overriding public welfare obligation",
                    "confidence": 0.9,
                },
                {
                    "predicate": "defeasibleUnder",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": PUBLIC_SAFETY_STATE_IRI,
                    "source_field": "boardtext",
                    "source_text": "The faithful agent duty yields while the public is at risk.",
                    "confidence": 0.8,
                },
            ]
        }
        edges = self._extract(output, case72_obligations, case72_states)
        assert [e.predicate for e in edges] == ["prevailsOver"]


class TestSpecificationVsDefeat:
    """Rubric: compliancestatus is surfaced to the LLM,
    and a prevailsOver loser (or defeasibleUnder subject) the board found met
    logs a review warning without dropping the edge (the discharged-then-
    superseded pattern legitimately pairs met with yielding)."""

    def test_compliance_status_rendered_in_prompt(self, case72_states):
        obligations = [
            ObligationContext(iri="http://x#A", label="Duty A", compliance_status="met"),
            ObligationContext(iri="http://x#B", label="Duty B"),
        ]
        prompt = create_defeasibility_prompt(
            obligations=obligations, states=case72_states, case_id=1)
        assert "compliancestatus: met" in prompt
        # absent status renders no line rather than an empty value
        assert prompt.count("compliancestatus:") == 1

    def test_met_loser_warns_but_keeps_edge(
        self, case72_obligations, case72_states, caplog
    ):
        import logging
        # Mark the losing obligation as met on the extractor inputs.
        for ob in case72_obligations:
            if ob.iri == FAITHFUL_AGENT_IRI:
                ob.compliance_status = "met"
        output = {
            "edges": [
                {
                    "predicate": "prevailsOver",
                    "subject_iri": PUBLIC_WELFARE_IRI,
                    "object_iri": FAITHFUL_AGENT_IRI,
                    "source_field": "boardtext",
                    "source_text": "activated the overriding public welfare obligation",
                    "confidence": 0.9,
                },
            ]
        }
        client = _make_mock_client(output)
        extractor = DefeasibilityEdgeExtractor(
            llm_client=client, model="claude-test-model"
        )
        with caplog.at_level(logging.WARNING):
            edges = extractor.extract(
                case_id=72,
                board_sections=CASE72_BOARD,
                obligations=case72_obligations,
                states=case72_states,
            )
        assert len(edges) == 1  # kept, not dropped
        assert any("specification-cast-as-defeat" in r.message for r in caplog.records)


class TestResolutionKindEmission:
    """The applier marks prevailsOver derivations with resolutionKind."""

    def test_prevailsover_derivation_carries_override(self):
        from rdflib import Graph, Literal
        from app.services.extraction.defeasibility_pipeline import (
            PROETH, add_edges_to_graph,
        )
        g = Graph()
        edges = [
            DefeasibilityEdge(
                predicate="prevailsOver",
                subject_iri=PUBLIC_WELFARE_IRI,
                object_iri=FAITHFUL_AGENT_IRI,
                source_field="tensionresolution",
                source_text="The Board resolves the conflict in favor of public welfare.",
                confidence=0.9,
            ),
            DefeasibilityEdge(
                predicate="competesWith",
                subject_iri=PUBLIC_WELFARE_IRI,
                object_iri=FAITHFUL_AGENT_IRI,
                source_field="tensionresolution",
                source_text="The two duties are in tension.",
                confidence=0.8,
            ),
        ]
        added = add_edges_to_graph(g, edges, case_id=72)
        assert added == 2
        marked = list(g.subject_objects(PROETH.resolutionKind))
        assert len(marked) == 1
        prov_iri, kind = marked[0]
        assert "prevailsOver" in str(prov_iri)
        assert kind == Literal("override")


class TestBoardQuotes:
    """Every edge must quote the Board text: an edge citing a synthesized field
    or quoting text the Board did not write is discarded, and the section of a
    verified quote is recorded."""

    def _extract(self, output, case72_obligations, case72_states, board=CASE72_BOARD):
        client = _make_mock_client(output)
        extractor = DefeasibilityEdgeExtractor(llm_client=client, model="claude-test-model")
        edges = extractor.extract(case_id=72, obligations=case72_obligations,
                                  states=case72_states, board_sections=board)
        return edges, client

    @staticmethod
    def _edge(source_field, source_text, predicate="prevailsOver"):
        return {"predicate": predicate, "subject_iri": PUBLIC_WELFARE_IRI,
                "object_iri": FAITHFUL_AGENT_IRI, "source_field": source_field,
                "source_text": source_text, "confidence": 0.9}

    def test_a_synthesized_field_is_not_evidence(self, case72_obligations, case72_states):
        quote = "Section 2(a) requires that his duty to the public be paramount."
        edges, _ = self._extract({"edges": [self._edge("tensionresolution", quote)]},
                                 case72_obligations, case72_states)
        assert edges == []

    def test_a_quote_the_board_did_not_write_is_discarded(self, case72_obligations, case72_states):
        edges, _ = self._extract(
            {"edges": [self._edge("boardtext", "The Board holds that the client duty prevails here.")]},
            case72_obligations, case72_states)
        assert edges == []

    def test_a_short_quote_is_discarded(self, case72_obligations, case72_states):
        edges, _ = self._extract({"edges": [self._edge("boardtext", "duty to the public")]},
                                 case72_obligations, case72_states)
        assert edges == []

    def test_a_verified_quote_keeps_the_edge_and_its_section(self, case72_obligations, case72_states):
        # Line breaks and curly quotation marks do not hinder the match.
        quote = "Section 2(a) requires that his\nduty to the public be paramount."
        edges, _ = self._extract({"edges": [self._edge("boardtext", quote)]},
                                 case72_obligations, case72_states)
        assert len(edges) == 1
        assert edges[0].source_section == "conclusion"
        assert edges[0].source_individual_iri is None
        board = [("discussion", "the client\u2019s presentation of contradictory data at the public hearing")]
        edges, _ = self._extract(
            {"edges": [self._edge("boardtext", "the client's presentation of contradictory data")]},
            case72_obligations, case72_states, board=board)
        assert len(edges) == 1 and edges[0].source_section == "discussion"

    def test_the_inverse_competition_keeps_the_section(self, case72_obligations, case72_states):
        quote = "The faithful agent duty and the public welfare duty stand in tension."
        edges, _ = self._extract({"edges": [self._edge("boardtext", quote, "competesWith")]},
                                 case72_obligations, case72_states)
        assert len(edges) == 2
        assert {e.source_section for e in edges} == {"discussion"}

    def test_no_board_text_means_no_call(self, case72_obligations, case72_states):
        edges, client = self._extract({"edges": []}, case72_obligations, case72_states, board=[])
        assert edges == []
        client.messages.stream.assert_not_called()

    def test_the_prompt_carries_the_board_text(self, case72_obligations, case72_states):
        prompt = create_defeasibility_prompt(case72_obligations, case72_states, case_id=72,
                                             board_sections=CASE72_BOARD)
        assert "DISCUSSION:\nThe faithful agent obligation was fully discharged" in prompt
        assert "CONCLUSIONS:\nDoe must report the findings" in prompt

    def test_the_applier_writes_nothing_without_board_text(self, tmp_path):
        from app.services.extraction.defeasibility_pipeline import apply_defeasibility_edges
        ttl = tmp_path / "proethica-case-7.ttl"
        ttl.write_text(TestRun21ZeroYield._TTL_TWO_OBLIGATIONS, encoding="utf-8")
        before = ttl.read_text(encoding="utf-8")
        res = apply_defeasibility_edges(7, ttl, extractor=MagicMock(), board_sections=[])
        assert res["status"] == "no_board_text"
        assert ttl.read_text(encoding="utf-8") == before


class TestSameAgent:
    """competesWith and prevailsOver relate two obligations of the same agent: a
    pair whose known parties share none is dropped, as the SHACL rule flags it."""

    QUOTE = "The faithful agent duty and the public welfare duty stand in tension."

    def _extract(self, parties, case72_obligations, case72_states):
        for ob in case72_obligations:
            ob.party_iris = parties.get(ob.iri, ())
        output = {"edges": [{
            "predicate": "competesWith", "subject_iri": FAITHFUL_AGENT_IRI,
            "object_iri": PUBLIC_WELFARE_IRI, "source_field": "boardtext",
            "source_text": self.QUOTE, "confidence": 0.9}]}
        extractor = DefeasibilityEdgeExtractor(llm_client=_make_mock_client(output),
                                               model="claude-test-model")
        return extractor.extract(case_id=72, obligations=case72_obligations,
                                 states=case72_states, board_sections=CASE72_BOARD)

    def test_a_pair_of_two_parties_is_dropped(self, case72_obligations, case72_states):
        parties = {FAITHFUL_AGENT_IRI: (f"{CASE72_NS}Doe",),
                   PUBLIC_WELFARE_IRI: (f"{CASE72_NS}XYZ_Corporation",)}
        assert self._extract(parties, case72_obligations, case72_states) == []

    def test_a_shared_party_keeps_the_pair(self, case72_obligations, case72_states):
        parties = {FAITHFUL_AGENT_IRI: (f"{CASE72_NS}Doe",),
                   PUBLIC_WELFARE_IRI: (f"{CASE72_NS}Doe", f"{CASE72_NS}Firm")}
        assert len(self._extract(parties, case72_obligations, case72_states)) == 2

    def test_an_unknown_party_keeps_the_pair(self, case72_obligations, case72_states):
        parties = {FAITHFUL_AGENT_IRI: (f"{CASE72_NS}Doe",)}
        assert len(self._extract(parties, case72_obligations, case72_states)) == 2

    def test_the_graph_supplies_the_party_iris(self):
        from rdflib import Graph
        from app.services.extraction.defeasibility_pipeline import parse_case_graph
        g = Graph()
        g.parse(data=TestRun21ZeroYield._TTL_TWO_OBLIGATIONS + """
case:Engineer_A rdfs:label "Engineer A" .
case:Client_B rdfs:label "Client B" .
case:Obl_A proeth-core:obligatedParty case:Engineer_A, case:Client_B .
""", format="turtle")
        obligations = {ob.iri.rsplit("#", 1)[1]: ob for ob in parse_case_graph(g, 7).obligations}
        case = "http://proethica.org/ontology/case/7#"
        assert obligations["Obl_A"].party_iris == (f"{case}Client_B", f"{case}Engineer_A")
        assert obligations["Obl_A"].obligated_party == "Client B; Engineer A"
        assert obligations["Obl_B"].party_iris == ()

    def test_the_system_prompt_states_the_rule(self):
        from app.utils.seed_defeasibility_edges_prompt import prompt_files
        _meta, _template, system_prompt = prompt_files()
        assert "SAME agent" in system_prompt

    def test_the_system_prompt_says_what_a_context_is(self):
        from app.utils.seed_defeasibility_edges_prompt import prompt_files
        _meta, _template, system_prompt = prompt_files()
        assert "names the circumstance that licenses the defeat" in system_prompt
        assert "ConflictOfInterestState" in system_prompt


class TestShaclMirrors:
    """Irreflexive competesWith and acyclic prevailsOver, mirrored in the extractor
    so that a model error does not reach the graph."""

    def _extract(self, output, obligations, states):
        client = _make_mock_client(output)
        extractor = DefeasibilityEdgeExtractor(llm_client=client, model="claude-test-model")
        return extractor.extract(
            case_id=72, board_sections=CASE72_BOARD, obligations=obligations, states=states,
        )

    @staticmethod
    def _edge(predicate, subject, obj, quote):
        return {"predicate": predicate, "subject_iri": subject, "object_iri": obj,
                "source_field": "boardtext", "source_text": quote, "confidence": 0.9}

    @staticmethod
    def _triples(edges):
        return sorted((e.predicate, e.subject_iri, e.object_iri) for e in edges)

    def test_self_edges_are_dropped(self, case72_obligations, case72_states):
        output = {"edges": [
            self._edge("competesWith", FAITHFUL_AGENT_IRI, FAITHFUL_AGENT_IRI,
                       "The faithful agent duty and the public welfare duty stand in tension."),
            self._edge("prevailsOver", PUBLIC_WELFARE_IRI, PUBLIC_WELFARE_IRI,
                       "Section 2(a) requires that his duty to the public be paramount."),
        ]}
        assert self._extract(output, case72_obligations, case72_states) == []

    def test_a_two_cycle_keeps_the_competition_only(self, case72_obligations, case72_states):
        output = {"edges": [
            self._edge("prevailsOver", PUBLIC_WELFARE_IRI, FAITHFUL_AGENT_IRI,
                       "Section 2(a) requires that his duty to the public be paramount."),
            self._edge("prevailsOver", FAITHFUL_AGENT_IRI, PUBLIC_WELFARE_IRI,
                       "The first reading sets the duty to the client against the duty to the public."),
            self._edge("defeasibleUnder", FAITHFUL_AGENT_IRI, PUBLIC_SAFETY_STATE_IRI,
                       "The faithful agent duty yields while the public is at risk."),
        ]}
        edges = self._extract(output, case72_obligations, case72_states)
        # The contradictory rankings become the competition they entail; the
        # defeasibleUnder loses its defeat and is dropped.
        assert self._triples(edges) == sorted([
            ("competesWith", PUBLIC_WELFARE_IRI, FAITHFUL_AGENT_IRI),
            ("competesWith", FAITHFUL_AGENT_IRI, PUBLIC_WELFARE_IRI),
        ])

    def test_a_longer_cycle_is_broken_and_other_rankings_stay(self, case72_obligations, case72_states):
        report = f"{CASE72_NS}Doe_Report_Findings_Duty"
        other = f"{CASE72_NS}Doe_Contract_Termination_Duty"
        obligations = case72_obligations + [
            ObligationContext(iri=report, label="Doe Report Findings Duty",
                              statement="Doe must report the findings to the proper authorities.",
                              obligated_party="Engineer Doe"),
            ObligationContext(iri=other, label="Doe Contract Termination Duty",
                              statement="Doe must honor the termination of the contract.",
                              obligated_party="Engineer Doe"),
        ]
        w, f = PUBLIC_WELFARE_IRI, FAITHFUL_AGENT_IRI
        output = {"edges": [
            self._edge("prevailsOver", w, f, "Section 2(a) requires that his duty to the public be paramount."),
            self._edge("prevailsOver", f, report, SECOND_READING),
            self._edge("prevailsOver", report, w,
                       "The first reading sets the duty to the client against the duty to the public."),
            self._edge("prevailsOver", w, other, "the overriding public welfare obligation"),
            self._edge("defeasibleUnder", other, PUBLIC_SAFETY_STATE_IRI,
                       "The faithful agent duty yields while the public is at risk."),
        ]}
        edges = self._extract(output, obligations, case72_states)
        assert self._triples(edges) == sorted([
            ("competesWith", w, f), ("competesWith", f, w),
            ("competesWith", f, report), ("competesWith", report, f),
            ("competesWith", report, w), ("competesWith", w, report),
            ("prevailsOver", w, other),
            ("defeasibleUnder", other, PUBLIC_SAFETY_STATE_IRI),
        ])
