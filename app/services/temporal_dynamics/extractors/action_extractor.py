"""
Action Extractor for Enhanced Temporal Dynamics Pass

Single-pass extraction of core action data: intentions (DCEC double-effect), ethical
context (obligations fulfilled/violated, principles, constraints),
professional context, and the Event-Calculus fluent transitions (initiates/terminates).

Scenario metadata (character motivation, dramatic tension, stakes, alternatives, learning
moments) is not extracted here: that content is narrative gloss derivable on demand from
the committed entities at scenario/lesson-generation time (competing obligations -> ethical
tension, intention + role -> motivation, decision points + options -> alternatives).
"""

from typing import Dict, List, Optional
import logging

from app.services.prompt_style import STYLE_FORMATTING_LINE
from datetime import datetime

logger = logging.getLogger(__name__)


def extract_actions_with_metadata(
    narrative: Dict,
    temporal_markers: Dict,
    case_id: int,
    llm_trace: List[Dict],
    facts_text: str = '',
    discussion_text: str = '',
    state_labels: Optional[List[str]] = None,
    document_labels: Optional[List[str]] = None,
) -> List[Dict]:
    """
    Extract actions (volitional professional decisions) with their core metadata
    (intentions, ethics, professional context, fluent transitions).

    Args:
        narrative: Unified narrative from Stage 1
        temporal_markers: Temporal markers from Stage 2
        case_id: Case ID for logging
        llm_trace: List to append LLM interactions to
        facts_text: Raw facts section text (grounding context)
        discussion_text: Raw discussion section text (grounding context)
        state_labels: The case's State individual labels (the closed list for initiates /
            terminates; empty disables the closed-list check)
        document_labels: The case's CaseDocument labels (the closed list for uses_documents;
            empty leaves the field out of the prompt)

    Returns:
        List of action dictionaries with full metadata
    """
    logger.info(f"[Stage 3] Extracting actions for case {case_id}")

    # Provider from the powerful tier (LLM_POWERFUL_REF or legacy tier).
    try:
        from app.services.llm.factory import get_tier_provider

        provider = get_tier_provider('powerful')
        model_name = provider.model
        logger.info(f"[Stage 3] Initialized {provider.name} provider with model {model_name}")
    except Exception as e:
        logger.error(f"[Stage 3] Failed to initialize LLM provider: {e}")
        raise RuntimeError(f"No LLM provider available: {e}")

    actions = _extract_core_actions(
        narrative, temporal_markers, case_id, provider, model_name, llm_trace,
        facts_text=facts_text, discussion_text=discussion_text, state_labels=state_labels,
        document_labels=document_labels,
    )
    logger.info(f"[Stage 3] Extracted {len(actions)} actions")
    return actions


def _call_llm_with_streaming(
    llm_client,
    model_name: str,
    prompt: str,
    phase: str,
    case_id: int
) -> Optional[str]:
    """
    Call LLM with streaming to prevent WSL2 TCP idle timeout (60s).

    Streaming keeps the connection alive with continuous data flow,
    preventing the network layer from killing idle connections.

    Returns (response_text, response_message) tuple.
    """
    logger.info(f"[Stage 3] {phase} - LLM streaming call")

    # stream_complete keeps the adapter budget floor / temperature gates;
    # 8000 stays the requested budget for non-thinking models. A raw
    # vendor client is still accepted and wrapped, for injected fakes.
    from app.services.llm.anthropic_provider import AnthropicProvider
    from app.services.llm.protocol import BaseLLMProvider

    provider = llm_client if isinstance(llm_client, BaseLLMProvider) else (
        AnthropicProvider(model=model_name, client=llm_client))
    response = provider.stream_complete(
        messages=[{"role": "user", "content": prompt}],
        max_tokens=8000, temperature=None, model=model_name,
    )
    return response.text, response


def _extract_core_actions(
    narrative: Dict,
    temporal_markers: Dict,
    case_id: int,
    llm_client,
    model_name: str,
    llm_trace: List[Dict],
    facts_text: str = '',
    discussion_text: str = '',
    state_labels: Optional[List[str]] = None,
    document_labels: Optional[List[str]] = None,
) -> List[Dict]:
    """
    Phase 1: Extract core action data (no scenario metadata).

    Includes raw case text for grounding when narrative summary is available,
    and as primary source when narrative summary is missing or degraded.
    """
    prompt = _build_phase1_prompt(narrative, temporal_markers, facts_text, discussion_text,
                                  state_labels=state_labels, document_labels=document_labels)
    logger.info(f"[Stage 3] Phase 1 prompt length: {len(prompt)} chars")

    trace_entry = {
        'stage': 'action_extraction',
        'phase': 'phase1_core',
        'timestamp': datetime.utcnow().isoformat(),
        'prompt': prompt,
        'model': model_name,
    }

    try:
        response_text, response = _call_llm_with_streaming(
            llm_client, model_name, prompt, "Phase 1", case_id
        )

        trace_entry['response'] = response_text

        # Parse response, then the post-parse checks: a Board normative sentence
        # routes an action to modality "prescribed"; initiates / terminates are validated
        # against the case State labels and may not name another happening.
        actions = _parse_action_response(response_text)
        from app.services.temporal_dynamics.utils.happening_checks import finalize_actions
        actions, check_report = finalize_actions(actions, discussion_text, state_labels)
        trace_entry['parsed_output'] = {'action_count': len(actions),
                                        'fluent_links_dropped': check_report}

        # Token usage
        if hasattr(response, 'usage'):
            trace_entry['tokens'] = {
                'input_tokens': response.usage.input_tokens,
                'output_tokens': response.usage.output_tokens,
                'total_tokens': response.usage.input_tokens + response.usage.output_tokens
            }

        if len(actions) == 0:
            logger.warning(f"[Stage 3] Phase 1: 0 actions extracted for case {case_id}")
            logger.warning(f"[Stage 3] Response preview: {response_text[:500]}...")
            trace_entry['warning'] = 'Zero actions extracted'

        return actions

    except Exception as e:
        logger.error(f"[Stage 3] Phase 1 error: {e}")
        trace_entry['error'] = str(e)
        return []

    finally:
        trace_entry['end_timestamp'] = datetime.utcnow().isoformat()
        llm_trace.append(trace_entry)


def _build_phase1_prompt(narrative: Dict, temporal_markers: Dict,
                         facts_text: str = '', discussion_text: str = '',
                         state_labels: Optional[List[str]] = None,
                         document_labels: Optional[List[str]] = None) -> str:
    """Build Phase 1 prompt - core action extraction with source text grounding."""
    from app.services.temporal_dynamics.utils.happening_checks import state_label_block
    state_block = state_label_block(state_labels)
    # The case's documents (proeth:CaseDocument from the resources pass): the closed list
    # uses_documents names from. Without documents the field stays out of the prompt.
    documents = [d for d in (document_labels or []) if str(d).strip()]
    document_block = ""
    document_field = ""
    document_example = ""
    if documents:
        document_example = ',\n    "uses_documents": []'
        document_block = ("\n\nCASE DOCUMENTS (the reports, data, drawings, and photographs of the case "
                          "events; name them exactly as listed):\n"
                          + "\n".join(f"- {d}" for d in documents))
        document_field = ("\n14. uses_documents: the CASE DOCUMENTS above that this action consults, "
                          "produces, or relies on, named exactly as listed. Empty list if none.")

    temporal_context = ""
    if temporal_markers.get('absolute'):
        temporal_context += f"\nAbsolute markers: {len(temporal_markers['absolute'])}"
    if temporal_markers.get('relative'):
        temporal_context += f"\nRelative markers: {len(temporal_markers['relative'])}"

    # Include raw case text for grounding
    source_text_section = ""
    if facts_text or discussion_text:
        source_text_section = f"""
CASE FACTS:
{facts_text}

CASE DISCUSSION:
{discussion_text}
"""

    # Narrative summary (may be empty/degraded if Stage 1 failed)
    narrative_summary = narrative.get('unified_timeline_summary', '')
    decision_points = narrative.get('decision_points', [])
    competing = narrative.get('competing_priorities_mentioned', [])

    narrative_section = ""
    if narrative_summary and narrative_summary != 'Error analyzing timeline':
        narrative_section = f"""
NARRATIVE SUMMARY:
{narrative_summary}

DECISION POINTS:
{chr(10).join(f"- {dp}" for dp in decision_points)}

COMPETING PRIORITIES:
{chr(10).join(f"- {cp}" for cp in competing)}
"""

    # Ontology-sourced definition anchor + typing boundary (disjointness + scope-note individuation),
    # single-sourced from the ontology via concept_ontology_slots so the live Step-3 typing matches the
    # other components. concept_ontology_slots reads the ontology TTL/SHACL files, so it works without a
    # Flask app context (this extractor runs inside the context-free LangGraph pipeline). action_definition
    # is the same {{ action_definition }} block the seeded actions prompt renders (iao:0000115 + the 116
    # extraction framing, citation-trimmed at injection).
    from app.services.prompt_variable_resolver import concept_ontology_slots
    _slots = concept_ontology_slots('actions', 'all')
    definition_block = (_slots.get('action_definition') or '').strip()
    typing_block = "\n".join(s for s in (_slots.get('action_boundary'), _slots.get('action_individuation')) if s).strip()
    # The same {{ action_schema }} block the seeded actions prompt renders: the per-case field
    # contract read from the SHACL ActionPropertyShape (PropertyShape-only; Action deliberately
    # has no DefinitionShape).
    schema_block = (_slots.get('action_schema') or '').strip()
    # Shared cross-component extraction directives (no-fabrication, actor-scope, quote fidelity),
    # the same {{ pass_directive }} block every other component prompt renders, so actions
    # receive them too.
    directives_block = (_slots.get('pass_directive') or '').strip()

    return f"""Extract ACTIONS (volitional professional decisions) from this ethics case.
{source_text_section}{narrative_section}{temporal_context}

{definition_block}

TYPING (rules the ontology enforces):
{typing_block}

EXTRACTION DIRECTIVES (shared across components):
{directives_block}

{schema_block}

{state_block}{document_block}

For each ACTION, extract:
1. label: A SHORT, GENERAL action name of AT MOST 4 words. Name the KIND of action,
   not the case scenario: write "Advisory Recommendation", NOT "Advising City on
   Projects Generating Personal Commissions"; write "Task Assignment", NOT "Assigning
   Complex Bridge Analysis to Inexperienced Intern". All case-specific detail (who,
   what, where, conditions) goes in description / agent / temporal_marker below, never
   in the label. The label becomes the action's entity URI, so keep it terse and reusable.
2. description: 1-2 sentences (put the case-specific detail HERE)
3. agent: Person and role
4. temporal_marker: When it occurred
5. source_section: "facts" or "discussion"
6. intention: {{mental_state, intended_outcome, foreseen_unintended_effects}}
7. ethical_context: {{obligations_fulfilled, obligations_violated, guiding_principles}}. Name
   the obligations and principles using the SAME names they carry elsewhere in the case
   (the obligation/principle individuals already extracted), not fresh paraphrases: these
   are resolved downstream to those actual individuals (Action fulfillsObligation /
   violatesObligation / guidedByPrinciple edges). Do NOT list constraints or competing
   obligation pairs here; constraint activation is carried by the State an action
   initiates, and obligation competition by the case's defeasibility edges.
   Each guiding_principles entry must name a Principle extracted for this case (a label
   match to one of the case's principle individuals). When an extracted principle
   plausibly guided the action, name it here; most deliberate professional actions are
   guided by at least one of the case's principles. A motive, goal, or adverb such as
   "Speed", "Efficiency", or "Meeting the deadline" is NOT a principle and is invalid
   here; use an empty list only when no extracted principle applies.
8. professional_context: {{within_competence, required_capabilities}}
9. initiates: list of STATES (fluents) this action brings into holding. In the Event
   Calculus (Kowalski & Sergot 1986; Berreby et al. 2017) a happening initiates a fluent
   that then holds until terminated. Name the conditions/states that become true because
   of this action (for example "Conflict of Interest", "Public Safety Risk Disclosed"),
   using the same state names used elsewhere in the case. Empty list if it changes no state.
10. terminates: list of STATES (fluents) this action ends (conditions that stop holding).
    Empty list if none. An action must not terminate a state it initiates: never list the
    same state in both initiates and terminates; if a state would appear in both, keep it
    only in initiates.
11. temporal_extent: "instant" if the action is a point occurrence, "interval" if it
    extends over a period. This anchors the action in OWL-Time; temporal_marker stays the
    textual when.
12. text_references: verbatim quotes from the CASE FACTS / CASE DISCUSSION text grounding
    this action. Each must be an EXACT contiguous span copied from the case text (not the
    narrative summary); never paraphrase, summarize, or stitch fragments together.
13. modality: whether the act is an event of the case timeline. "performed" when the case
    narrates the agent doing (or omitting) the act; "prescribed" when the act is one the
    Board says the agent must, should, must not, or cannot ethically do and the case does
    not narrate as done (a holding stated in the discussion, e.g. "cannot ethically
    acquiesce", conditional holdings included: "if the client refuses, Engineer A should
    withdraw"); "projected" when the act did not happen and nobody prescribes it, but the
    case or the Board anticipates it, plans it for later, or imagines it (e.g. "Engineer Z
    will likely be compelled to resign"); "context" when the act happened outside the story
    of the case (background the Board mentions, such as a revision of the code, or the
    Board's own finding). Only performed actions are events of the case timeline: never
    record as performed an act the case does not narrate as done. A prescribed, projected,
    or context act initiates and terminates nothing (leave both lists empty) and carries no
    performed temporal_marker (never "present" or "ongoing"); give it the frame the text
    gives it (the holding, the condition) or leave temporal_marker empty.{document_field}

Return JSON:
```json
{{"actions": [
  {{
    "label": "Task Assignment Decision",
    "description": "Engineer assigned complex task to intern",
    "agent": "John Smith (Senior Engineer)",
    "temporal_marker": "Month 3",
    "modality": "performed",
    "source_section": "facts",
    "intention": {{
      "mental_state": "deliberate",
      "intended_outcome": "Meet deadline",
      "foreseen_unintended_effects": ["Quality risk"]
    }},
    "ethical_context": {{
      "obligations_fulfilled": [],
      "obligations_violated": ["Competence", "Supervision"],
      "guiding_principles": ["Loyalty Principle"]
    }},
    "professional_context": {{
      "within_competence": true,
      "required_capabilities": ["Engineering judgment"]
    }},
    "initiates": ["Quality Risk State"],
    "terminates": [],
    "temporal_extent": "instant",
    "text_references": ["assigned the complex bridge analysis to the intern"]{document_example}
  }}
]}}
```

Only extract volitional decisions, not occurrences/events. An omission, a required or expected act not performed, is extractable as an Action when the case treats the non-performance as the agent's conduct. Be specific with obligations and principles.

{STYLE_FORMATTING_LINE}

JSON:"""


def _parse_action_response(response_text: str) -> List[Dict]:
    """Parse LLM response to extract actions using shared JSON parser."""
    from app.utils.llm_json_utils import parse_json_object

    if not response_text or not response_text.strip():
        logger.error("[Stage 3] Empty response text")
        return []

    result = parse_json_object(response_text, context="action_extraction")
    if result is None:
        logger.error(f"[Stage 3] All parsing failed. Preview: {response_text[:500]}")
        return []

    actions = result.get('actions', [])
    logger.info(f"[Stage 3] Parsed {len(actions)} actions")
    return actions
