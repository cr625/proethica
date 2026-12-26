"""Evidence for reviewed or explicitly empty tasks with no extraction rows."""

import json
import logging

from sqlalchemy import text

from app.utils.provision_references import historical_references

logger = logging.getLogger(__name__)


def _empty_result(concept, response, summary):
    """Require the actual empty output and a matching successful count."""
    try:
        result = json.loads(response)
        # Older Step 4 writers stored a JSON string in the JSON column.
        if isinstance(summary, str):
            summary = json.loads(summary)
    except (TypeError, ValueError):
        return False
    if (not isinstance(summary, dict) or summary.get('error')
            or summary.get('success') is False or summary.get('status') in ('error', 'failed')):
        return False

    def zero(name):
        count = summary.get(name)
        return type(count) is int and count == 0

    if concept == 'precedent_case_reference':
        return result == [] and zero('total_precedents')
    return (
        concept == 'constraints'
        and result == {'new_constraint_classes': [], 'constraint_individuals': []}
        and zero('classes') and zero('individuals')
    )


def completion_evidence(session, case_ids):
    """Return {case: {substep: task}} for alternatives to a positive row count.

    Use only the most recent response for the relevant section. Filtering out
    invalid runs before choosing the latest could revive an older empty result.
    """
    if not case_ids:
        return {}
    result = {}
    try:
        rows = session.execute(text("""
            WITH latest AS (
                SELECT DISTINCT ON (case_id, concept_type, section_type)
                    case_id, concept_type, section_type, raw_response, results_summary, is_active
                FROM extraction_prompts
                WHERE case_id = ANY(:ids) AND (
                    (concept_type = 'constraints' AND step_number = 2
                        AND section_type IN ('facts', 'discussion'))
                    OR (concept_type = 'precedent_case_reference' AND step_number = 4
                        AND section_type = 'synthesis')
                )
                ORDER BY case_id, concept_type, section_type, created_at DESC, id DESC
            )
            SELECT case_id, concept_type, section_type, raw_response, results_summary
            FROM latest WHERE is_active AND raw_response IS NOT NULL
            UNION ALL
            SELECT id, 'historical', NULL, content, CAST(doc_metadata->'provision_references' AS json)
            FROM documents
            WHERE id = ANY(:ids)
                AND doc_metadata->'provision_references'->0->>'code' LIKE 'Former %'
        """), {'ids': list(case_ids)}).fetchall()
        for case_id, concept, section, response, summary in rows:
            if concept == 'historical':
                if historical_references(summary) and all(ref['text'] in (response or '') for ref in summary):
                    result.setdefault(case_id, {})['step4_provisions'] = 'provisions'
            elif _empty_result(concept, response, summary):
                if concept == 'constraints':
                    result.setdefault(case_id, {})[f'pass2_{section}'] = 'constraints'
                else:
                    result.setdefault(case_id, {})['step4_precedents'] = 'precedents'
    except Exception:
        logger.exception("Could not verify completion without extraction rows")
        return {}
    return result
