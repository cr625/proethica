"""
Event Extractor for Enhanced Temporal Dynamics Pass

Extracts occurrences (non-volitional events) aligned to the Event (E) field set:
- Origin classification (event_type: outcome / exogenous / automatic, the
  Berreby et al. 2017 agent-caused vs external vs automatic origin axis)
- Fluent transitions (initiates / terminates State labels) plus the OWL-Time extent
- Causal context (the action that caused the event)
"""

from typing import Dict, List, Optional
import logging
from datetime import datetime

from app.services.prompt_style import STYLE_FORMATTING_LINE


logger = logging.getLogger(__name__)


def extract_events_with_classification(
    narrative: Dict,
    temporal_markers: Dict,
    actions: List[Dict],
    case_id: int,
    llm_trace: List[Dict],
    facts_text: str = '',
    discussion_text: str = '',
    state_labels: Optional[List[str]] = None,
) -> List[Dict]:
    """
    Extract events (occurrences, outcomes) with origin classification.

    Args:
        narrative: Unified narrative from Stage 1
        temporal_markers: Temporal markers from Stage 2
        actions: Actions extracted in Stage 3
        case_id: Case ID for logging
        llm_trace: List to append LLM interactions to
        facts_text: Raw facts section text (grounding for verbatim text_references)
        discussion_text: Raw discussion section text (grounding for verbatim text_references)
        state_labels: The case's State individual labels (the closed list for initiates /
            terminates; empty disables the closed-list check)

    Returns:
        List of event dictionaries with classification
    """
    logger.info(f"[Stage 4] Extracting events for case {case_id}")

    # Provider from the powerful tier (LLM_POWERFUL_REF or the legacy
    # Anthropic tier); construction is context-free for LangGraph use.
    try:
        from app.services.llm.factory import get_tier_provider

        provider = get_tier_provider('powerful')
        model_name = provider.model
        logger.info(f"[Stage 4] Initialized {provider.name} provider with model {model_name}")
    except Exception as e:
        logger.error(f"[Stage 4] Failed to initialize LLM provider: {e}")
        raise RuntimeError(f"No LLM provider available: {e}")

    # Build prompt with action context + raw case text (verbatim-quote grounding)
    prompt = _build_event_extraction_prompt(narrative, temporal_markers, actions,
                                            facts_text=facts_text,
                                            discussion_text=discussion_text,
                                            state_labels=state_labels)

    # Record prompt in trace
    trace_entry = {
        'stage': 'event_extraction',
        'timestamp': datetime.utcnow().isoformat(),
        'prompt': prompt,
        'model': model_name,
    }

    try:
        # Stream through the provider protocol (WSL2 idle-timeout
        # avoidance stays in the adapters). temperature=None preserves
        # the Anthropic budget floor / temperature gates in the adapter;
        # 8000 stays the requested budget for non-thinking models.
        logger.info("[Stage 4] Calling LLM for event extraction (streaming)")
        response = provider.stream_complete(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=8000, temperature=None, model=model_name,
        )
        response_text = response.text

        # Record response in trace
        trace_entry['response'] = response_text

        # Parse JSON response, then validate initiates / terminates against the case State
        # labels and the action / event labels.
        events = _parse_event_response(response_text)
        from app.services.temporal_dynamics.utils.happening_checks import finalize_events
        events, check_report = finalize_events(events, actions, state_labels)

        trace_entry['parsed_output'] = {
            'event_count': len(events),
            'fluent_links_dropped': check_report,
        }

        # Add token usage if available
        if hasattr(response, 'usage'):
            trace_entry['tokens'] = {
                'input_tokens': response.usage.input_tokens,
                'output_tokens': response.usage.output_tokens,
                'total_tokens': response.usage.input_tokens + response.usage.output_tokens
            }

        logger.info(f"[Stage 4] Extracted {len(events)} events")

        return events

    except Exception as e:
        logger.error(f"[Stage 4] Error extracting events: {e}")
        trace_entry['error'] = str(e)
        return []

    finally:
        # Always append trace entry
        trace_entry['end_timestamp'] = datetime.utcnow().isoformat()
        llm_trace.append(trace_entry)


def _build_event_extraction_prompt(
    narrative: Dict,
    temporal_markers: Dict,
    actions: List[Dict],
    facts_text: str = '',
    discussion_text: str = '',
    state_labels: Optional[List[str]] = None,
) -> str:
    """Build the LLM prompt for event extraction."""
    from app.services.temporal_dynamics.utils.happening_checks import state_label_block
    state_block = state_label_block(state_labels)

    # Format action context
    action_summary = []
    for action in actions[:10]:  # Limit to first 10 actions to avoid token overflow
        action_summary.append(f"- {action.get('label', 'Unknown')} (by {action.get('agent', 'Unknown')})")

    # Raw case text: required for verbatim text_references (the fidelity directive demands
    # exact contiguous spans, which the narrative summary alone cannot supply). Mirrors the
    # action extractor's grounding section.
    source_text_section = ""
    if facts_text or discussion_text:
        source_text_section = f"""
CASE FACTS:
{facts_text}

CASE DISCUSSION:
{discussion_text}
"""

    # Ontology-sourced definition anchor + typing boundary (disjointness + scope-note individuation),
    # single-sourced from the ontology via concept_ontology_slots so the live Step-4 typing matches the
    # other components. concept_ontology_slots reads the ontology TTL/SHACL files, so it works without a
    # Flask app context (this extractor runs inside the context-free LangGraph pipeline). event_definition
    # is the same {{ event_definition }} block the seeded events prompt renders (iao:0000115 + the 116
    # extraction framing, citation-trimmed at injection).
    from app.services.prompt_variable_resolver import concept_ontology_slots
    _slots = concept_ontology_slots('events', 'all')
    definition_block = (_slots.get('event_definition') or '').strip()
    typing_block = "\n".join(s for s in (_slots.get('event_boundary'), _slots.get('event_individuation')) if s).strip()
    # Shared cross-component extraction directives (no-fabrication, actor-scope, quote fidelity),
    # the same {{ pass_directive }} block every other component prompt renders, so events
    # receive them too.
    directives_block = (_slots.get('pass_directive') or '').strip()

    prompt = f"""You are analyzing an engineering ethics case to extract EVENTS (occurrences, not volitional decisions).
{source_text_section}
CASE NARRATIVE:
{narrative.get('unified_timeline_summary', '')}

ACTIONS ALREADY IDENTIFIED:
{chr(10).join(action_summary)}

---

Extract all EVENTS (occurrences, outcomes, automatic occurrences - NOT volitional decisions).

{definition_block}

TYPING (rules the ontology enforces):
{typing_block}

EXTRACTION DIRECTIVES (shared across components):
{directives_block}

{state_block}

For each event, identify:

1. BASIC INFO:
   - Event label: a SHORT, GENERAL name of AT MOST 4 words naming the KIND of event,
     NOT the case scenario: write "Structural Failure", NOT "Single-Client Conflict
     Mitigation Recognized"; write "Permit Denial", NOT "City Council Permit Denial
     After Accelerated Review". The label becomes the event's entity URI, so keep it
     terse and reusable; put all case-specific detail in the description.
   - Event description (1-2 sentences; put the case-specific detail HERE)
   - Temporal marker (when it occurred)
   - Modality: "occurred" when the case narrates the event as having happened by the time
     the case is put to the Board; "projected" when it did not happen but the case or the
     Board anticipates it, makes it conditional on something that has not happened, or
     imagines it (a scenario weighed in a risk assessment, a possible consequence, the
     outcome of a decision not yet taken); "context" when it happened outside the story of
     the case (background the Board mentions, such as an amendment of the code or a trend
     in the profession, or the Board's own finding). Only occurred events are events of
     the case timeline: never record as occurred what the case does not narrate as having
     happened. A projected or context event initiates and terminates nothing (leave both
     lists empty).

2. ORIGIN CLASSIFICATION:
   - Event type: "outcome" (result of a case agent's action) | "exogenous" (external,
     not caused by a case agent) | "automatic" (fires automatically once its triggering
     conditions hold). This is the Event Calculus origin distinction between agent-caused
     and exogenous / automatic occurrences (Berreby et al. 2017); it carries weight for
     responsibility attribution (an exogenous event is no agent's doing; an outcome traces
     to an action).
   - Origin tie-break: when the proximate producer of a happening is a system executing
     set rules, type it "automatic" (AutomaticEvent) even if an agent action supplied the
     preconditions, and record that enabling action via the caused_by_action link;
     AgentCausedEvent ("outcome") is reserved for consequences not mediated by automated
     rule-following.

3. FLUENT TRANSITIONS (Event Calculus; Kowalski & Sergot 1986, Berreby et al. 2017):
   - initiates: list of STATES (fluents) this event brings into holding. An event does not
     create an obligation directly; it initiates a STATE (fluent) that then makes
     obligations or constraints apply. Name the conditions/states that become true (for
     example "Public Safety Risk", "Project Suspended"), using the same state names used
     elsewhere in the case. The downstream obligation and constraint links are recovered
     from these initiated states, not from free-text names. Empty list if the event changes
     no state.
   - terminates: list of STATES (fluents) this event ends (conditions that stop holding).
     An event must not terminate a state it initiates: never list the same state in both
     initiates and terminates; if a state would appear in both, keep it only in initiates.
   - temporal_extent: "instant" if the event is a point occurrence, "interval" if it
     extends over a period (anchors the event in OWL-Time; temporal_marker stays the textual when).

4. CAUSAL CONTEXT:
   - Caused by action (reference action label if applicable)

5. GROUNDING:
   - text_references: verbatim quotes from the CASE FACTS / CASE DISCUSSION text grounding
     this event. Each must be an EXACT contiguous span copied from the case text (not the
     narrative summary); never paraphrase, summarize, or stitch fragments together.
   - confidence: extraction confidence 0.0-1.0

{STYLE_FORMATTING_LINE}

Return your analysis as a JSON array:

```json
{{
  "events": [
    {{
      "label": "Design Structural Failure",
      "description": "Critical structural flaw discovered during independent review of intern's design work",
      "temporal_marker": "Month 5",
      "modality": "occurred",
      "source_section": "facts",

      "classification": {{
        "event_type": "outcome"
      }},

      "initiates": ["Public Safety Risk", "Project Halted State"],
      "terminates": [],
      "temporal_extent": "instant",

      "causal_context": {{
        "caused_by_action": "Task Assignment Decision"
      }},

      "text_references": ["a critical structural flaw was found in the detailed review"],
      "confidence": 0.92
    }}
  ]
}}
```

IMPORTANT:
- Only extract occurrences (events), not volitional decisions (those are actions)
- Only an event the case narrates as having happened is "occurred"; mark the others
  "projected" or "context" (section 1), never "occurred"
- Use the identified actions to infer causal relationships
- Capture what changes as the STATES the event initiates / terminates (section 3), not as
  free-text obligation or constraint names

JSON Response:"""

    return prompt


def _parse_event_response(response_text: str) -> List[Dict]:
    """Parse LLM response to extract events using shared JSON parser."""
    from app.utils.llm_json_utils import parse_json_object

    if not response_text or not response_text.strip():
        logger.error("[Stage 4] Empty response text received")
        return []

    logger.info(f"[Stage 4] Parsing response of {len(response_text)} characters")

    result = parse_json_object(response_text, context="event_extraction")
    if result is None:
        logger.error(f"[Stage 4] All JSON parsing strategies failed")
        logger.error(f"[Stage 4] Response preview (first 500 chars): {response_text[:500]}")
        return []

    events = result.get('events', [])
    logger.info(f"[Stage 4] Parsed {len(events)} events")
    return events
