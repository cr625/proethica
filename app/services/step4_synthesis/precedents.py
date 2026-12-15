"""Precedent extraction prompts, citation normalization and case links."""

import logging
import re

from app.models import db

logger = logging.getLogger(__name__)


def _precedent_llm_text(llm_client, prompt: str) -> str:
    """One completion through the provider protocol (default tier)."""
    from app.services.llm.factory import complete_text

    return complete_text(llm_client, prompt, max_tokens=4096, temperature=0.1)


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------

# Citation treatment vocabulary. AUTHORITATIVE SOURCE:
# OntServe/ontologies/proethica-cases.ttl (skos:definition on the
# CitationTreatment concepts; browsable at /ontology/proethica-cases).
# tests/unit/test_precedent_vocabulary.py asserts this dict matches the
# ontology, so edits here or there fail the suite instead of drifting.
# The terms follow the treatment-signal convention of citator services
# (Shepard's); the correspondence is recorded per term in the ontology.
CITATION_TREATMENTS = {
    'supporting': 'The Board cites the prior case as authority for the position taken in the present analysis, applying its principle to reach the same result.',
    'distinguishing': 'The Board cites the prior case to show that its facts or principle do not govern the present case, explaining the material difference.',
    'analogizing': 'The Board cites the prior case as a parallel fact situation and reasons from the similarity, without treating it as controlling authority.',
    'overruling': 'The Board cites the prior case as superseded: its holding is disapproved, limited, or no longer reflects the Code as applied.',
}

def _treatments_block() -> str:
    """The indented treatment-term lines injected into the prompt template."""
    return "\n".join(
        f'   - "{term}": {defn}' for term, defn in CITATION_TREATMENTS.items())


def build_precedent_prompt(case_text: str) -> str:
    """Render the precedent-extraction prompt from the seeded template.

    Rendered at call time, so the treatments block is not baked in at
    import time. Used by both routes here and by
    step4_synthesis_service._run_precedents.
    """
    from app.services.step4_synthesis.template_loader import get_step4_template
    return get_step4_template('step4_precedents').render(
        case_text=case_text,
        citation_treatments_block=_treatments_block(),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BER_NUMBER = re.compile(r'\b\d{2}-\d{1,2}\b')


def normalize_precedents(precedents: list) -> list:
    """Split joint citations into one entry per case number.

    The board frequently cites cases jointly ("Cases 65-9 and 73-9") and the
    LLM intermittently emits ONE entry with caseNumber "65-9, 73-9" despite
    the one-number-per-entry prompt rule. A combined number can never
    resolve to an internal document, so the split is enforced
    deterministically here: entries whose caseNumber
    carries several BER numbers become one entry per number with the shared
    context duplicated. Entries with zero or one number pass through.
    """
    out = []
    for p in precedents:
        if not isinstance(p, dict):
            continue
        numbers = _BER_NUMBER.findall(str(p.get('caseNumber', '')))
        if len(numbers) <= 1:
            out.append(p)
            continue
        for n in numbers:
            split = dict(p)
            split['caseNumber'] = n
            split['caseCitation'] = f"BER Case {n}"
            out.append(split)
    return out


def _update_cited_cases(case_id: int, precedents: list):
    """Update case_precedent_features with cited case numbers from extraction."""
    from app.models import CasePrecedentFeatures

    if not precedents:
        return

    case_numbers = [p.get('caseNumber', '') for p in precedents if p.get('caseNumber')]
    case_ids = [p.get('internalCaseId') for p in precedents if p.get('internalCaseId')]

    try:
        features = CasePrecedentFeatures.query.filter_by(case_id=case_id).first()
        if features:
            features.cited_case_numbers = case_numbers
            features.cited_case_ids = case_ids if case_ids else None
        else:
            features = CasePrecedentFeatures(
                case_id=case_id,
                cited_case_numbers=case_numbers,
                cited_case_ids=case_ids if case_ids else None,
                outcome_type='unclear',
                outcome_confidence=0.0,
                outcome_reasoning='',
                extraction_method='precedent_extraction'
            )
            db.session.add(features)
        db.session.commit()
    except Exception as e:
        logger.error(f"Error updating cited cases for case {case_id}: {e}")
        db.session.rollback()
