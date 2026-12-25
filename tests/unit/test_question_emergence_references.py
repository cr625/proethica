"""Question evidence must resolve within its own entity category."""

from types import SimpleNamespace

from app.services.step4_synthesis.rich_analysis import RichAnalyzer


def resolve(fields):
    entities = {
        'roles': [
            SimpleNamespace(label='Licensing Board', uri='case#board'),
            {'label': 'Consultant', 'uri': 'case#a'},
            {'label': 'Consultant', 'uri': 'case#b'},
        ],
        'obligations': [
            {'entity_label': 'Report', 'entity_uri': 'case#must-report'},
            {'label': 'Confidentiality', 'uri': 'case#privacy'},
            {'label': 'Unassigned', 'uri': ''},
        ],
        'actions': [{'label': 'Report', 'uri': 'case#reported'}],
        'events': [{'label': 'Inspection', 'uri': 'case#visit'}],
    }
    questions = [{'uri': 'case#q', 'text': 'What should A do?'}]
    # Exercise only the response parser. No model client or extraction is needed.
    analyzer = RichAnalyzer.__new__(RichAnalyzer)
    result, = analyzer._resolve_question_emergence(
        [{'question_index': 1, **fields}], questions, entities)
    return result


def test_question_links_resolve_by_type_without_empty_or_ambiguous_roles():
    result = resolve({
        'involves_roles': ['Consultant', '', None, 'Licensing_Board', 'Report', 'Licensing Board'],
        'data_events': ['Report', 'Inspection'],
        'data_actions': ['Report', 'Inspection'],
        'competing_warrants': [['Report', 'Confidentiality']],
    })
    assert (result.question_uri, result.question_text) == ('case#q', 'What should A do?')
    assert result.involves_roles == ['case#board']
    assert result.data_events == ['case#visit']
    assert result.data_actions == ['case#reported']
    assert result.competing_warrants == [('case#must-report', 'case#privacy')]


def test_unresolved_duties_do_not_create_pairs_or_shift_other_endpoints():
    result = resolve({
        'involves_roles': None,
        'competing_warrants': [
            ['Report', 'Unassigned'], ['Unknown', 'Confidentiality'],
            ['Report', 'report'], ['Inspection', 'Report'], ['Report'], None,
        ],
        'emergence_narrative': 'The question concerns a report.',
    })
    assert result.involves_roles == []
    assert result.competing_warrants == []
    assert result.emergence_narrative == 'The question concerns a report.'
