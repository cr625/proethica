"""
Step 4 Precedent Case Reference Extraction (Part A2)

Identifies prior BER cases, decisions, or rulings cited by the board in
their discussion.  Each cited case is stored as a precedent_case_reference
entity with citation type (supporting, distinguishing, analogizing,
overruling) and the principle the cited case establishes.

Resolved case numbers are cross-referenced against internal Document
records so downstream tools can link to the full case text.
"""

import json as json_mod
import logging

from app.utils.client_errors import stream_event as sse_msg, stream_failure
import uuid
from datetime import datetime

from flask import jsonify, Response, stream_with_context

from app.models import Document, TemporaryRDFStorage, ExtractionPrompt, db
from app.utils.llm_utils import get_llm_client
from app.utils.llm_json_utils import parse_json_response
from app.utils.environment_auth import auth_required_for_llm
from app.services.step4_synthesis.config import (
    STEP4_SECTION_TYPE, STEP4_DEFAULT_MODEL,
)

from app.services.step4_synthesis.precedents import (
    CITATION_TREATMENTS as CITATION_TREATMENTS, _treatments_block as _treatments_block,
    _precedent_llm_text, _update_cited_cases, build_precedent_prompt, normalize_precedents,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def register_precedent_routes(bp):
    """Register precedent case reference extraction routes on the blueprint.

    Args:
        bp: The Flask Blueprint to register routes on
    """

    @bp.route('/case/<int:case_id>/extract_precedents_stream', methods=['POST'])
    @auth_required_for_llm
    def extract_precedents_streaming(case_id):
        """Extract precedent case references with SSE streaming for real-time progress."""

        def generate():
            try:
                case = Document.query.get_or_404(case_id)
                llm_client = get_llm_client()

                # Clear existing precedent references
                TemporaryRDFStorage.query.filter_by(
                    case_id=case_id,
                    extraction_type='precedent_case_reference'
                ).delete(synchronize_session=False)
                db.session.commit()

                yield sse_msg({'stage': 'START', 'progress': 5, 'messages': ['Starting precedent case extraction...']})

                # Gather case text from all sections
                sections_dual = case.doc_metadata.get('sections_dual', {}) if case.doc_metadata else {}
                case_text_parts = []
                for section_key in ['facts', 'discussion', 'question', 'conclusion']:
                    section_data = sections_dual.get(section_key, {})
                    text = section_data.get('text', '') if isinstance(section_data, dict) else str(section_data)
                    if text:
                        case_text_parts.append(f"=== {section_key.upper()} ===\n{text}")

                if not case_text_parts:
                    yield sse_msg({'stage': 'ERROR', 'progress': 100, 'messages': ['No case sections found'], 'error': True})
                    return

                case_text = '\n\n'.join(case_text_parts)
                yield sse_msg({'stage': 'PREPARED', 'progress': 15, 'messages': [f'Prepared {len(case_text_parts)} case sections for analysis']})

                # Build prompt
                prompt = build_precedent_prompt(case_text)
                yield sse_msg({'stage': 'PROMPTING', 'progress': 25, 'messages': ['Sending to LLM for precedent analysis...']})

                # Call LLM
                raw_response = _precedent_llm_text(llm_client, prompt)
                yield sse_msg({'stage': 'RECEIVED', 'progress': 60, 'messages': ['LLM response received, parsing...']})

                # Parse JSON response
                precedents = parse_json_response(raw_response, context="precedent_extraction")
                if precedents is None:
                    logger.error(f"Failed to parse precedent extraction response: {raw_response[:500]}")
                    yield sse_msg({'stage': 'ERROR', 'progress': 100,
                                   'messages': ['Failed to parse LLM response as JSON'], 'error': True})
                    return

                precedents = normalize_precedents(precedents)
                yield sse_msg({'stage': 'PARSED', 'progress': 70,
                               'messages': [f'Found {len(precedents)} cited precedent cases']})

                # Attempt to resolve case numbers to internal document IDs
                for p in precedents:
                    case_number = p.get('caseNumber', '')
                    if case_number:
                        try:
                            resolved = Document.query.filter(
                                Document.doc_metadata['case_number'].astext == case_number,
                                # Shadow-gate clones share the gold's case_number; a
                                # precedent must never bind to a shadow document
                                # (deleted at shadow-cleanup -> dangling internalCaseId).
                                Document.doc_metadata['shadow_of'].astext.is_(None)
                            ).first()
                            if resolved:
                                p['internalCaseId'] = resolved.id
                                p['resolved'] = True
                            else:
                                p['internalCaseId'] = None
                                p['resolved'] = False
                        except Exception:
                            p['internalCaseId'] = None
                            p['resolved'] = False

                yield sse_msg({'stage': 'RESOLVED', 'progress': 80,
                               'messages': [f'Resolved {sum(1 for p in precedents if p.get("resolved"))} of {len(precedents)} to internal cases']})

                # Store precedent entities
                session_id = str(uuid.uuid4())
                for p in precedents:
                    rdf_entity = TemporaryRDFStorage(
                        case_id=case_id,
                        extraction_session_id=session_id,
                        extraction_type='precedent_case_reference',
                        storage_type='individual',
                        entity_type='precedent_references',
                        entity_label=p.get('caseCitation', 'Unknown Case'),
                        entity_definition=p.get('citationContext', ''),
                        extraction_model=STEP4_DEFAULT_MODEL,
                        rdf_json_ld={
                            '@type': 'proeth-case:PrecedentCaseReference',
                            'caseCitation': p.get('caseCitation', ''),
                            'caseNumber': p.get('caseNumber', ''),
                            'citationContext': p.get('citationContext', ''),
                            'citationType': p.get('citationType', 'supporting'),
                            'principleEstablished': p.get('principleEstablished', ''),
                            'relevantExcerpts': p.get('relevantExcerpts', []),
                            'internalCaseId': p.get('internalCaseId'),
                            'resolved': p.get('resolved', False)
                        },
                        is_selected=True
                    )
                    db.session.add(rdf_entity)

                # Save extraction prompt record
                extraction_prompt = ExtractionPrompt(
                    case_id=case_id,
                    concept_type='precedent_case_reference',
                    step_number=4,
                    section_type=STEP4_SECTION_TYPE,
                    prompt_text=prompt,
                    llm_model=STEP4_DEFAULT_MODEL,
                    extraction_session_id=session_id,
                    raw_response=raw_response,
                    results_summary={'total_precedents': len(precedents)},
                    is_active=True,
                    times_used=1,
                    created_at=datetime.utcnow(),
                    last_used_at=datetime.utcnow()
                )
                db.session.add(extraction_prompt)
                db.session.commit()

                # Update case_precedent_features with cited case numbers
                _update_cited_cases(case_id, precedents)

                yield sse_msg({'stage': 'STORED', 'progress': 90,
                               'messages': [f'Stored {len(precedents)} precedent references']})

                # Build results text for display
                results_text = f"Extracted {len(precedents)} Precedent Case References\n"
                results_text += "=" * 40 + "\n\n"
                for p in precedents:
                    citation = p.get('caseCitation', 'Unknown')
                    ctype = p.get('citationType', 'unknown')
                    principle = p.get('principleEstablished', '')[:120]
                    resolved_str = ' [resolved]' if p.get('resolved') else ''
                    results_text += f"{citation} ({ctype}){resolved_str}\n"
                    results_text += f"  Principle: {principle}\n"
                    results_text += f"  Context: {p.get('citationContext', '')[:150]}\n\n"

                yield sse_msg({
                    'stage': 'COMPLETE',
                    'progress': 100,
                    'messages': [f'Extraction complete: {len(precedents)} precedent cases'],
                    'prompt': prompt[:500] + '...',
                    'raw_llm_response': results_text,
                    'result': {
                        'count': len(precedents),
                        'precedents': [
                            {
                                'citation': p.get('caseCitation', ''),
                                'type': p.get('citationType', ''),
                                'resolved': p.get('resolved', False)
                            }
                            for p in precedents
                        ]
                    }
                })

            except Exception as e:
                logger.error(f"Streaming precedents error: {e}")
                import traceback
                traceback.print_exc()
                yield sse_msg(stream_failure(e))

        return Response(stream_with_context(generate()), mimetype='text/event-stream')

    @bp.route('/case/<int:case_id>/extract_precedents', methods=['POST'])
    @auth_required_for_llm
    def extract_precedents_individual(case_id):
        """Extract precedent case references (non-streaming fallback)."""
        try:
            case = Document.query.get_or_404(case_id)
            llm_client = get_llm_client()

            # Clear existing
            TemporaryRDFStorage.query.filter_by(
                case_id=case_id,
                extraction_type='precedent_case_reference'
            ).delete(synchronize_session=False)
            db.session.commit()

            # Gather case text
            sections_dual = case.doc_metadata.get('sections_dual', {}) if case.doc_metadata else {}
            case_text_parts = []
            for section_key in ['facts', 'discussion', 'question', 'conclusion']:
                section_data = sections_dual.get(section_key, {})
                text = section_data.get('text', '') if isinstance(section_data, dict) else str(section_data)
                if text:
                    case_text_parts.append(f"=== {section_key.upper()} ===\n{text}")

            if not case_text_parts:
                return jsonify({'success': False, 'error': 'No case sections found'}), 400

            case_text = '\n\n'.join(case_text_parts)
            prompt = build_precedent_prompt(case_text)

            # Call LLM
            raw_response = _precedent_llm_text(llm_client, prompt)

            # Parse
            precedents = parse_json_response(raw_response, context="precedent_extraction")
            if precedents is None:
                precedents = []
            precedents = normalize_precedents(precedents)

            # Resolve + store
            session_id = str(uuid.uuid4())
            for p in precedents:
                case_number = p.get('caseNumber', '')
                if case_number:
                    try:
                        resolved = Document.query.filter(
                            Document.doc_metadata['case_number'].astext == case_number,
                            # Shadow-gate clones share the gold's case_number; a
                            # precedent must never bind to a shadow document
                            # (deleted at shadow-cleanup -> dangling internalCaseId).
                            Document.doc_metadata['shadow_of'].astext.is_(None)
                        ).first()
                        p['internalCaseId'] = resolved.id if resolved else None
                        p['resolved'] = resolved is not None
                    except Exception:
                        p['internalCaseId'] = None
                        p['resolved'] = False

                rdf_entity = TemporaryRDFStorage(
                    case_id=case_id,
                    extraction_session_id=session_id,
                    extraction_type='precedent_case_reference',
                    storage_type='individual',
                    entity_type='precedent_references',
                    entity_label=p.get('caseCitation', 'Unknown Case'),
                    entity_definition=p.get('citationContext', ''),
                    extraction_model=STEP4_DEFAULT_MODEL,
                    rdf_json_ld={
                        '@type': 'proeth-case:PrecedentCaseReference',
                        'caseCitation': p.get('caseCitation', ''),
                        'caseNumber': p.get('caseNumber', ''),
                        'citationContext': p.get('citationContext', ''),
                        'citationType': p.get('citationType', 'supporting'),
                        'principleEstablished': p.get('principleEstablished', ''),
                        'relevantExcerpts': p.get('relevantExcerpts', []),
                        'internalCaseId': p.get('internalCaseId'),
                        'resolved': p.get('resolved', False)
                    },
                    is_selected=True
                )
                db.session.add(rdf_entity)

            extraction_prompt = ExtractionPrompt(
                case_id=case_id,
                concept_type='precedent_case_reference',
                step_number=4,
                section_type=STEP4_SECTION_TYPE,
                prompt_text=prompt,
                llm_model=STEP4_DEFAULT_MODEL,
                extraction_session_id=session_id,
                raw_response=raw_response,
                results_summary={'total_precedents': len(precedents)},
                is_active=True,
                times_used=1,
                created_at=datetime.utcnow(),
                last_used_at=datetime.utcnow()
            )
            db.session.add(extraction_prompt)
            db.session.commit()

            _update_cited_cases(case_id, precedents)

            return jsonify({
                'success': True,
                'prompt': prompt[:500] + '...',
                'raw_llm_response': raw_response,
                'result': {'count': len(precedents)}
            })

        except Exception as e:
            logger.error(f"Error extracting precedents for case {case_id}: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({'success': False, 'error': str(e)}), 500
