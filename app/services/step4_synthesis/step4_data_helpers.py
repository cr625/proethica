"""
Step 4 Data Helpers

Shared data-access and classification functions used by both Step 4 route
modules and service-layer callers (entity_graph_service, etc.).

Moved from app/routes/scenario_pipeline/step4/helpers.py to fix the
service-imports-from-routes layering violation.  The route helpers module
re-exports these symbols for backward compatibility.

Transaction policy: does NOT commit. Callers own the transaction boundary.
"""

import json
import logging
import re
import uuid
from datetime import datetime
from typing import Dict, List

from app.models import Document, TemporaryRDFStorage, ExtractionPrompt, db
from app.services.step4_synthesis.config import STEP4_SECTION_TYPE

logger = logging.getLogger(__name__)


# ============================================================================
# ENTITY QUERIES
# ============================================================================

def get_all_case_entities(case_id: int) -> Dict[str, List]:
    """
    Query ALL extracted entities from Passes 1-3.

    Returns:
        Dict with entities by type (lowercase keys):
        {
            'roles': [...],
            'states': [...],
            ...
        }

    Note: Database stores entity_type with capitalized names (Roles, States, etc.)
    but we return lowercase keys for consistency with analyzers.
    """
    # Map lowercase keys to database capitalization
    entity_type_map = {
        'roles': 'Roles',
        'states': 'States',
        'resources': 'Resources',
        'principles': 'Principles',
        'obligations': 'Obligations',
        'constraints': 'Constraints',
        'capabilities': 'Capabilities',
        'actions': 'actions',  # lowercase in DB
        'events': 'events'     # lowercase in DB
    }

    entities = {}
    for key, db_type in entity_type_map.items():
        entities[key] = TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            entity_type=db_type,
            storage_type='individual'
        ).all()

    total_count = sum(len(v) for v in entities.values())
    logger.info(f"Loaded entities for case {case_id}: {total_count} total")

    return entities


# ============================================================================
# CONCLUSION CLASSIFICATION
# ============================================================================

def _classify_conclusion_type(text: str) -> str:
    """
    Classify conclusion type based on text content.

    Returns 'ethical', 'unethical', 'mixed', 'recommendation' or 'unclear'.
    """
    text_lower = text.strip().lower()

    # Check for mixed/partial conclusions
    if 'partly ethical' in text_lower or 'partly unethical' in text_lower:
        return 'mixed'
    if 'was not unethical' in text_lower and 'was unethical' in text_lower:
        return 'mixed'
    if re.search(r'(?:^|,\s+)the answer is mixed\b', text_lower):
        return 'mixed'

    # Direct rulings can follow a clause giving the basis for the finding.
    # Count negation in both the verb and the adjective.
    if '?' not in text_lower:
        rulings = re.findall(
            r'(?:^|[.,]\s+)it ((?:is|was) (?:not )?|would (?:not )?be )(unethical|ethical) for\b',
            text_lower,
        )
        outcomes = set()
        for verb, finding in rulings:
            if 'not ' in verb:
                finding = 'ethical' if finding == 'unethical' else 'unethical'
            outcomes.add(finding)
        # Permission under stated conditions can accompany a finding that
        # the actual conduct failed to satisfy those conditions.
        if 'ethical' in outcomes and 'conduct was unethical' in text_lower:
            return 'mixed'
        if outcomes:
            return 'mixed' if len(outcomes) > 1 else outcomes.pop()

    # Check for clear ethical determination
    if 'was not unethical' in text_lower or 'was ethical' in text_lower:
        if 'was unethical' in text_lower and 'was not unethical' not in text_lower:
            return 'unethical'
        return 'ethical'

    if 'was unethical' in text_lower or 'violated' in text_lower:
        return 'unethical'

    # Check for recommendations
    if 'should' in text_lower or 'obligation to' in text_lower or 'no professional or ethical obligation' in text_lower:
        return 'recommendation'

    return 'unclear'


def _classify_board_ruling(text: str) -> str:
    """Read express findings across all parts of a Board answer in the flow."""
    statement = ' '.join(text.lower().split())
    if '?' in statement:
        return 'unclear'
    if re.search(r'\bviolated the spirit\b.*\bevidence does not prove\b', statement):
        return 'mixed'

    # A ruling can address several situations in a single answer. Keep both
    # outcomes even when the first finding contains a double negative.
    allowed = re.search(
        r'\b(?:was|were|is|are|would be) (?:not unethical|consistent with the (?:nspe )?code'
        r'|not in violation of the code)\b'
        r'|\b(?:acted ethically|did not violate the code|imprudent but not unethical'
        r'|fulfilled (?:his |her |their )?ethical obligations?|is free to pursue'
        r'|there does not appear to be a conflict|should not present any clear or apparent conflict'
        r'|does not believe there is any clear ethical prohibition'
        r'|satisfies [^.;]+ obligation to protect)\b',
        statement,
    )
    disallowed = re.search(
        r'\b(?:was|were|is|are|became|would be|would have been) '
        r'(?:(?:therefore |consequently )?unethical|not ethical|not consistent with the (?:nspe )?code'
        r'|(?:a |in )violation of the code)\b'
        r'|\b(?:acted unethically|did not act ethically|would not have been ethical'
        r'|did not fulfill (?:his |her |their )?ethical obligations?|therefore not ethical'
        r'|would unethical for)\b',
        statement,
    )
    if allowed and disallowed:
        return 'mixed'
    result = _classify_conclusion_type(text)
    if result == 'mixed':
        return result
    if allowed:
        return 'ethical'
    if disallowed:
        return 'unethical'
    return result


def _count_conclusion_types(conclusions: list) -> dict:
    """Count conclusions by type (from dict format)."""
    counts = {}
    for c in conclusions:
        t = c.get('type', 'unclear')
        counts[t] = counts.get(t, 0) + 1
    return counts


def _count_conclusion_types_from_list(conclusions: list) -> dict:
    """Count conclusions by type (handles both dicts and dataclass objects)."""
    counts = {}
    for c in conclusions:
        t = c.get('conclusion_type', 'unclear') if isinstance(c, dict) else getattr(c, 'conclusion_type', 'unclear')
        counts[t] = counts.get(t, 0) + 1
    return counts


# ============================================================================
# SYNTHESIS RESULTS STORAGE
# ============================================================================

def _store_synthesis_results(case_id: int, synthesis) -> None:
    """
    Store synthesis results for later viewing.

    Creates a special extraction prompt entry with synthesis results.
    """
    session_id = str(uuid.uuid4())

    # Serialize synthesis results
    synthesis_data = {
        'entity_graph': {
            'total_nodes': len(synthesis.entity_graph.nodes),
            'by_type': {k: len(v) for k, v in synthesis.entity_graph.by_type.items()},
            'by_section': {k: len(v) for k, v in synthesis.entity_graph.by_section.items()}
        },
        'causal_normative_links': [
            {
                'action_id': link.action_id,
                'action_label': link.action_label,
                'fulfills_obligations': link.fulfills_obligations,
                'violates_obligations': link.violates_obligations,
                'guided_by_principles': link.guided_by_principles,
                'constrained_by': link.constrained_by,
                'enabled_by_capabilities': link.enabled_by_capabilities,
                'agent_role': link.agent_role,
                'agent_state': link.agent_state,
                'used_resources': link.used_resources,
                'reasoning': link.reasoning,
                'confidence': link.confidence
            }
            for link in synthesis.causal_normative_links
        ],
        'question_emergence': [
            {
                'question_id': qe.question_id,
                'question_text': qe.question_text,
                'question_number': qe.question_number,
                'triggered_by_events': qe.triggered_by_events,
                'triggered_by_actions': qe.triggered_by_actions,
                'involves_states': qe.involves_states,
                'involves_roles': qe.involves_roles,
                'competing_obligations': qe.competing_obligations,
                'competing_principles': qe.competing_principles,
                'emergence_narrative': qe.emergence_narrative,
                'confidence': qe.confidence
            }
            for qe in synthesis.question_emergence
        ],
        'resolution_patterns': [
            {
                'conclusion_id': rp.conclusion_id,
                'conclusion_text': rp.conclusion_text,
                'conclusion_number': rp.conclusion_number,
                'answers_questions': rp.answers_questions,
                'determinative_principles': rp.determinative_principles,
                'determinative_facts': rp.determinative_facts,
                'cited_provisions': rp.cited_provisions,
                'pattern_type': rp.pattern_type,
                'resolution_narrative': rp.resolution_narrative,
                'confidence': rp.confidence
            }
            for rp in synthesis.resolution_patterns
        ]
    }

    # Delete old synthesis results
    ExtractionPrompt.query.filter_by(
        case_id=case_id,
        concept_type='whole_case_synthesis'
    ).delete(synchronize_session=False)

    # Store as extraction prompt
    extraction_prompt = ExtractionPrompt(
        case_id=case_id,
        concept_type='whole_case_synthesis',
        step_number=4,
        section_type=STEP4_SECTION_TYPE,
        prompt_text='Whole-case synthesis integrating all passes',
        llm_model='case_synthesis_service',
        extraction_session_id=session_id,
        raw_response=json.dumps(synthesis_data, indent=2),
        results_summary={
            'total_nodes': synthesis.total_nodes,
            'total_links': len(synthesis.causal_normative_links),
            'questions_analyzed': len(synthesis.question_emergence),
            'patterns_extracted': len(synthesis.resolution_patterns)
        },
        is_active=True,
        times_used=1,
        created_at=datetime.utcnow(),
        last_used_at=datetime.utcnow()
    )

    db.session.add(extraction_prompt)

    logger.info(f"Stored synthesis results for case {case_id}")


def get_entities_summary(case_id: int) -> Dict:
    """Get summary of all extracted entities from Steps 1-3.

    Counts by extraction_type (classes + individuals) so totals match
    the commit counts on the entities page.
    """
    summary = {}

    # Steps 1-2 concepts: count all entities per extraction_type
    for concept in ['roles', 'states', 'resources', 'principles',
                    'obligations', 'constraints', 'capabilities']:
        summary[concept] = TemporaryRDFStorage.query.filter_by(
            case_id=case_id, extraction_type=concept
        ).count()

    # Step 3: temporal_dynamics_enhanced covers all sub-types
    # (actions, events, allen_relations, causal_chains, timeline)
    summary['temporal_dynamics'] = TemporaryRDFStorage.query.filter_by(
        case_id=case_id, extraction_type='temporal_dynamics_enhanced'
    ).count()

    # Calculate totals
    summary['pass1_total'] = (
        summary['roles'] + summary['states'] + summary['resources']
    )
    summary['pass2_total'] = (
        summary['principles'] + summary['obligations']
        + summary['constraints'] + summary['capabilities']
    )
    summary['pass3_total'] = summary['temporal_dynamics']
    summary['total'] = (
        summary['pass1_total'] + summary['pass2_total'] + summary['pass3_total']
    )

    return summary


