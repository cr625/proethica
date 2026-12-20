"""A missing question link cannot establish that the opinion omitted a ruling."""
import pytest

from app.services.validation.synthesis_view_builder.qc_view import (
    _add_numbered_facts, _is_board_conclusion, _order_board_answers, _place_board_conclusions, _source_facts,
)


def test_board_answer_order_keeps_complete_records_within_one_question():
    first = dict(conclusion_type='board', label='Conclusion_2', text='No duty in Q.', resolution={'id': 5})
    last = dict(conclusion_type='board', label='Conclusion_10', text='Duty in Z.', resolution={'id': 4})
    extra = dict(conclusion_type='analytical', label='Conclusion_101')
    question = dict(linked_conclusions=[last, extra, first])
    _order_board_answers(question)
    assert question['linked_conclusions'] == [first, extra, last]


@pytest.mark.parametrize('label', [None, 'Unknown', 'Conclusion_2'])
def test_ambiguous_board_order_leaves_every_record_in_place(label):
    records = [dict(conclusion_type='board', label=l, id=i)
               for i, l in enumerate(['Conclusion_2', label, 'Conclusion_1'])]
    question = dict(linked_conclusions=records.copy())
    _order_board_answers(question)
    assert question['linked_conclusions'] == records


def test_sole_unlinked_conclusion_keeps_all_findings_and_analysis():
    answer = {'conclusion_type': 'board', 'text': 'Situation 1. A. Situation 2. B. Situation 3. C. Situation 4. D.'}
    analysis = {'conclusion_type': 'analytical', 'text': 'Additional interpretation.'}
    question = {'linked_conclusions': [analysis]}
    assert not _place_board_conclusions([question], [answer])
    assert question['linked_conclusions'] == [analysis, dict(answer, resolution=None)]


def test_missing_target_does_not_reassign_the_opinion_to_a_different_question():
    question = {'linked_conclusions': []}
    answer = {'conclusion_type': 'board', 'text': 'Original holding', 'has_target': True}
    assert _place_board_conclusions([question], [answer]) == [answer]
    assert not question['linked_conclusions']


@pytest.mark.parametrize('questions,answers', [(0, 1), (2, 1), (1, 2), (2, 2)])
def test_ambiguous_findings_remain_visible_without_guessing_links(questions, answers):
    items = [{'linked_conclusions': []} for _ in range(questions)]
    other = [{'conclusion_type': 'board', 'text': str(i)} for i in range(answers)]
    assert _place_board_conclusions(items, other) == other
    assert not any(q['linked_conclusions'] for q in items)


def test_existing_answer_survives_additional_unlinked_conclusion():
    actual = {'conclusion_type': 'board', 'text': 'First finding'}
    extra = {'conclusion_type': 'board', 'text': 'Second finding'}
    question = {'linked_conclusions': [actual]}
    assert _place_board_conclusions([question], [extra]) == [extra]
    assert question['linked_conclusions'] == [actual]


def test_origin_beats_number_when_identifying_a_board_answer():
    assert not _is_board_conclusion('Conclusion_1', {'conclusionType': 'analytical_extension'})
    assert _is_board_conclusion('Conclusion_101', {'conclusionType': 'board_explicit'})
    assert _is_board_conclusion('Conclusion_1', {})
    assert not _is_board_conclusion('Conclusion_101', {})
    assert not _is_board_conclusion('Unknown', {})


def test_each_joined_finding_gets_only_its_own_facts():
    text = 'Situation 1. No.Situation 2. Yes.Situation 3. Yes.Situation 4. Yes'
    answer = {'text': text}
    question = {}
    _add_numbered_facts(question, answer, 'Situation 1. P.E. card.Situation 2. Address. '
                                        'Situation 3. Office. Situation 4. Visit.')
    assert not question and answer['text'] == text
    parts = answer['numbered_findings']
    assert [p['facts'] for p in parts] == ['P.E. card.', 'Address.', 'Office.', 'Visit.']
    assert ''.join(p['heading'] + ' ' + p['body'] for p in parts) == text


@pytest.mark.parametrize('facts', [
    '', None, 'Intro. Situation 1. A. Situation 2. B.',
    'Situation 1. A.', 'Situation 1. A. Situation 1. B.',
    'Situation 1. A. Situation 3. B.', 'Situation 2. A. Situation 1. B.',
    'Situation 1. A. Situation 2.', 'Situation 1. A. Situation 2. B. Situation 3. C.',
    'Example 1. A. Example 2. B.', 'Situation 1. A. Example 2. B.',
])
def test_ambiguous_context_never_changes_or_splits_a_ruling(facts):
    text = 'Situation 1. No. Situation 2. Yes.'
    answer = {'text': text}
    question = {}
    _add_numbered_facts(question, answer, facts)
    assert answer == {'text': text} and not question


def test_one_ruling_for_multiple_examples_keeps_the_original_list_once():
    facts = _source_facts({'sections_dual': {
        'facts': {'html': '<p>Example 1—Theft.</p><p>Example 2—Fraud.</p>',
                  'text': 'Example 1—Theft. Example 2—Fraud. 1. Example 1—Theft. 2. Example 2—Fraud.'},
        'discussion': {'html': 'Separate analysis.'},
    }})
    answer = {'text': 'The conduct described violates the Code.'}
    question = {}
    _add_numbered_facts(question, answer, facts)
    assert [p['body'] for p in question['numbered_examples']] == ['Theft.', 'Fraud.']
    assert answer == {'text': 'The conduct described violates the Code.'}


def test_source_facts_never_falls_back_to_the_entire_opinion():
    assert _source_facts({'sections_dual': {'discussion': {'text': 'Discussion'}}}) == ''
    assert _source_facts({'sections_dual': {'facts': {'text': 'Plain facts.'}}}) == 'Plain facts.'
