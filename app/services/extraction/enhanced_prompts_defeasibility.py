"""
Defeasibility edge extraction prompt builder.

Generates the LLM prompt for the proethica-core object properties
(competesWith, prevailsOver, defeasibleUnder) over already-extracted
Obligation and State individuals. The prompt:

  - Quotes the property axioms verbatim from proethica-core.ttl so the LLM
    cannot invent variants or misuse domain/range.
  - Passes full IRIs (not fragments) so the LLM echoes them back unchanged
    even when fragments contain non-ASCII characters (em-dashes etc.).
  - Forbids invented IRIs: subject_iri and object_iri must appear in the
    supplied entity lists.
  - Asks for one direction of competesWith only; symmetric closure is
    added in DefeasibilityEdgeExtractor.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Caller-side input dataclasses
# ---------------------------------------------------------------------------
# Decoupled from the Pydantic schemas so callers in both the live pipeline
# (Pydantic Obligation/State Individuals) and the backfill script (parsed
# rdflib graphs) can populate the same shape.

@dataclass
class ObligationContext:
    iri: str
    label: str
    statement: Optional[str] = None
    case_context: Optional[str] = None
    obligated_party: Optional[str] = None
    temporal_scope: Optional[str] = None
    # The adjudicated outcome ("met" / "unmet" / "unclear"). Surfaced to the LLM
    # because a duty the board found SATISFIED is presumptively not a prevailsOver
    # loser: that pattern is scope-specification, not defeat.
    compliance_status: Optional[str] = None
    # IRIs of the obligatedParty agents. competesWith and prevailsOver relate two
    # obligations of the same agent; the extractor drops a pair whose known
    # parties share none (the test of the SHACL rule CompetingObligationsSameAgentShape).
    party_iris: Tuple[str, ...] = ()


@dataclass
class StateContext:
    iri: str
    label: str
    state_class: Optional[str] = None
    triggering_event: Optional[str] = None
    subject: Optional[str] = None


@dataclass
class NarrativeContext:
    """Narrative datatype fragment from a related entity (Principle,
    Constraint, etc.) that may justify a defeasibility edge between
    obligations.
    """
    source_iri: str
    source_label: str
    source_field: str  # e.g. tensionresolution, balancingwith, interpretation
    text: str


# ---------------------------------------------------------------------------
# Property axioms, parsed live from proethica-core.ttl at render time, so the
# prompt cannot drift from the ontology (a hard-coded block can omit, for
# example, the prevailsOver owl:AsymmetricProperty / owl:IrreflexiveProperty
# characteristics, whose absence permits a bidirectional prevailsOver pair).
# ---------------------------------------------------------------------------

_DEFEASIBILITY_PROPERTIES = ("competesWith", "prevailsOver", "defeasibleUnder")


def property_axioms_block(core_ttl=None) -> str:
    """The three defeasibility property axiom blocks rendered live from core
    (types including characteristics, domain, range, label, comment)."""
    from app.services.extraction.rpo_edges import property_axioms_block as _base
    return _base(core_ttl, properties=_DEFEASIBILITY_PROPERTIES)


def _load_defeasibility_template():
    """Load the editable 'defeasibility_edges' prompt template (prompt editor -> Shared prompts ->
    Ontology edges -> Defeasibility edges). A separate function so a test can inject a stub without a
    DB / app context. Raises (no fallback) if unseeded."""
    from app.models.extraction_prompt_template import ExtractionPromptTemplate
    tmpl = ExtractionPromptTemplate.get_active_template(0, 'defeasibility_edges')
    if tmpl is None:
        raise RuntimeError(
            "No 'defeasibility_edges' prompt template in extraction_prompt_templates: "
            "the template is not seeded.")
    return tmpl


def defeasibility_system_prompt() -> str:
    """Render the defeasibility system prompt from the editable template. The property axioms are
    injected from property_axioms_block() (parsed live from proethica-core.ttl), keeping the ontology as
    the canonical source rather than baking the axioms into the editable text."""
    return _load_defeasibility_template().render_system(property_axioms_block=property_axioms_block())


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def _format_obligations(obligations: List[ObligationContext]) -> str:
    if not obligations:
        return "(none)"
    lines = []
    for ob in obligations:
        block = [f"- IRI: <{ob.iri}>", f"  label: {ob.label}"]
        if ob.statement:
            block.append(f"  obligationstatement: {ob.statement}")
        if ob.case_context:
            block.append(f"  casecontext: {ob.case_context}")
        if ob.obligated_party:
            block.append(f"  obligatedparty: {ob.obligated_party}")
        if ob.temporal_scope:
            block.append(f"  temporalscope: {ob.temporal_scope}")
        if ob.compliance_status:
            block.append(f"  compliancestatus: {ob.compliance_status}")
        lines.append("\n".join(block))
    return "\n\n".join(lines)


def _format_states(states: List[StateContext]) -> str:
    if not states:
        return "(none)"
    lines = []
    for st in states:
        block = [f"- IRI: <{st.iri}>", f"  label: {st.label}"]
        if st.state_class:
            block.append(f"  stateClass: {st.state_class}")
        if st.triggering_event:
            block.append(f"  triggeringEvent: {st.triggering_event}")
        if st.subject:
            block.append(f"  subject: {st.subject}")
        lines.append("\n".join(block))
    return "\n\n".join(lines)


def _format_narratives(narratives: List[NarrativeContext]) -> str:
    if not narratives:
        return "(no additional narrative context supplied)"
    lines = []
    for n in narratives:
        lines.append(
            f"- source: <{n.source_iri}> ({n.source_label})\n"
            f"  field: {n.source_field}\n"
            f"  text: {n.text}"
        )
    return "\n\n".join(lines)


BOARD_SECTION_HEADINGS = {"discussion": "DISCUSSION", "conclusion": "CONCLUSIONS"}


def _format_board_text(board_sections: Optional[List[tuple]]) -> str:
    """The Board opinion as (section type, text) pairs, each under its heading. The
    model quotes this text as the evidence of an edge; the quote is checked against it."""
    if not board_sections:
        return "(no Board text supplied)"
    return "\n\n".join(
        f"{BOARD_SECTION_HEADINGS.get(kind, kind.upper())}:\n{(text or '').strip()}"
        for kind, text in board_sections
    )


def create_defeasibility_prompt(
    obligations: List[ObligationContext],
    states: List[StateContext],
    additional_narratives: Optional[List[NarrativeContext]] = None,
    case_id: Optional[int] = None,
    board_sections: Optional[List[tuple]] = None,
) -> str:
    """Render the defeasibility user prompt from the editable DB template.

    The per-entity blocks are assembled here (via _format_obligations / _format_states /
    _format_narratives, and _format_board_text for the Board opinion, the only evidence an
    edge may quote) and passed as template variables; the static framing and the JSON output
    example live in the editable template. The system prompt (with the property axioms) is rendered
    separately by ``defeasibility_system_prompt()``.
    """
    case_tag = f"case {case_id}" if case_id is not None else "this case"
    additional_narratives = additional_narratives or []
    return _load_defeasibility_template().render(
        case_tag=case_tag,
        obligations_block=_format_obligations(obligations),
        states_block=_format_states(states),
        narratives_block=_format_narratives(additional_narratives),
        board_text_block=_format_board_text(board_sections),
    )
