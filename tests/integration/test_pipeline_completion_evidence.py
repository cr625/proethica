"""Completion can have direct evidence even when a task made no ontology rows."""

import json

import pytest

from app import db
from app.models import Document, ExtractionPrompt, TemporaryRDFStorage
from app.models.world import World
from app.services.pipeline_state_manager import PipelineStateManager, get_bulk_progress
from app.services.pipeline_state_manager.completion import _empty_result
from app.utils.provision_codes import normalize_provision_code
from app.utils.provision_references import historical_references


@pytest.mark.parametrize('response,summary', [
    (None, {'total_precedents': 0}),
    ('[', {'total_precedents': 0}),
    ('[]', 'invalid'),
    ('[]', {'total_precedents': 0, 'error': 'failed'}),
    ('[]', {'total_precedents': 0, 'success': False}),
    ('[]', {'total_precedents': False}),
    ('[]', {'total_precedents': 1}),
    ('[{"case": "12-3"}]', {'total_precedents': 0}),
    ('{}', {'total_precedents': 0}),
])
def test_missing_failed_or_inconsistent_is_not_an_empty_result(response, summary):
    assert not _empty_result('precedent_case_reference', response, summary)


def test_constraints_need_both_empty_lists_and_both_counts():
    result = '{"new_constraint_classes":[],"constraint_individuals":[]}'
    count = {'classes': 0, 'individuals': 0}
    assert _empty_result('constraints', result, count)
    assert not _empty_result('constraints', result, {'classes': 0})
    assert not _empty_result('constraints', '{}', count)
    assert not _empty_result('constraints', result, dict(count, individuals=1))
    assert not _empty_result('ethical_conclusion', '[]', count)


def test_only_historical_quotations_are_eligible():
    refs = [{'code': code, 'text': 'Quoted text.'} for code in
            ('Former rule 10', 'Former Canon 7', 'Former section 11b', 'Former section 2(b)')]
    assert all(normalize_provision_code(r['code']) is None for r in refs)
    assert historical_references(refs)
    assert not historical_references(refs + [{'code': 'I.1', 'text': 'A modern provision.'}])
    assert not historical_references([{'code': 'Former section 1', 'text': ''}])
    assert not historical_references([])
    assert not historical_references([None])


def test_single_case_and_bulk_use_the_same_evidence(app_context):
    world = World(name='Historical opinion test', world_metadata={})
    db.session.add(world)
    db.session.flush()
    doc = Document(world_id=world.id, title='Earlier opinion', document_type='case', content='Quote from an earlier Code.',
                   doc_metadata={'provision_references': [
                       {'code': 'Former section 6', 'text': 'Quote from an earlier Code.'}]})
    db.session.add(doc)
    db.session.flush()
    case = doc.id
    db.session.add(TemporaryRDFStorage(case_id=case, extraction_type='ethical_question',
                                      storage_type='individual', extraction_session_id='review'))
    db.session.flush()
    manager = PipelineStateManager()

    def save(concept, section, step, response, summary, active=True):
        db.session.add(ExtractionPrompt(case_id=case, concept_type=concept, section_type=section,
                                        step_number=step, prompt_text='test', raw_response=response,
                                        results_summary=summary, is_active=active))
        db.session.flush()
        manager.invalidate_cache(case)

    def check(total, precedent):
        assert manager.check_step_complete(case, 'step4_precedents') is precedent
        assert get_bulk_progress([case])[case]['complete'] == total

    try:
        assert manager.check_step_complete(case, 'step4_provisions')
        assert not manager.check_step_complete(case, 'step4_qc')
        check(1, False)
        save('precedent_case_reference', 'synthesis', 4, '[]', json.dumps({'total_precedents': 0}))
        check(2, True)
        save('precedent_case_reference', 'synthesis', 4, '[]', {'total_precedents': 0}, active=False)
        check(1, False)
        save('precedent_case_reference', 'synthesis', 4, '[]', {'total_precedents': 0})
        check(2, True)
        save('precedent_case_reference', 'synthesis', 4, None, {'total_precedents': 0})
        check(1, False)
        doc.content = 'The original quotation is absent.'
        db.session.flush()
        manager.invalidate_cache()
        assert not manager.check_step_complete(case, 'step4_provisions')
        check(0, False)
        for task in ('principles', 'obligations', 'capabilities'):
            db.session.add(TemporaryRDFStorage(case_id=case, extraction_type=task,
                                              storage_type='individual', extraction_session_id='review'))
            for section in ('facts', 'discussion'):
                save(task, section, 2, '{}', {})
        save('constraints', 'facts', 2, '{"new_constraint_classes":[],"constraint_individuals":[]}',
             {'classes': 0, 'individuals': 0})
        assert manager.check_step_complete(case, 'pass2_facts')
        assert not manager.check_step_complete(case, 'pass2_discussion')
        check(1, False)
    finally:
        db.session.rollback()
