"""Facts and chronology corrections must leave the source and Board findings intact."""
from hashlib import sha256
import json
from types import SimpleNamespace

from app.models import TemporaryRDFStorage
from app.services.reviewed_choices import narrative_for_display


def test_only_exact_unpublished_relation_is_withdrawn():
    row = TemporaryRDFStorage(
        id=10, case_id=28, extraction_type='temporal_dynamics_enhanced',
        is_published=False, is_selected=False,
        rdf_json_ld={'@type': 'proeth:CausalChain', 'proeth:cause': 'Sentence', 'proeth:effect': 'Act'})
    assert not row.withdrawn_temporal_relation
    row.provenance_metadata = {'withdrawn_relation': {
        'case_id': 28, 'row': 10, 'endpoints': ['Sentence', 'Act'], 'evidence': ['During probation']}}
    assert row.withdrawn_temporal_relation
    row.is_published = True
    assert not row.withdrawn_temporal_relation
    row.is_published = False
    row.rdf_json_ld['proeth:cause'] = 'Other'
    assert not row.withdrawn_temporal_relation
    row.rdf_json_ld['@type'] = 'proeth:Action'
    assert not row.withdrawn_temporal_relation
    row.rdf_json_ld = {'@type': 'proeth:TemporalRelation',
                       'proeth:fromEntity': 'Sentence', 'proeth:toEntity': 'Act'}
    assert row.withdrawn_temporal_relation
    row.case_id = 29
    assert not row.withdrawn_temporal_relation


def test_narrative_review_binds_profile_state_and_summary_to_saved_response():
    states = [{'uri': 'first'}, {'uri': 'later'}]
    data = {'narrative_elements': {
        'characters': [{'uri': 'a', 'label': 'A'}, {'uri': 'b', 'label': 'B', 'motivations': ['speculation']}],
        'setting': {'initial_states': states}, 'resolution': {'summary': 'Board text'}},
        'timeline': {'initial_fluents': states}, 'insights': {'key_takeaways': ['old']}}
    raw = json.dumps(data)
    edit = {'case_id': 28, 'id': 12, 'sha256': sha256(raw.encode()).hexdigest(),
            'character_facts': {'b': {'label': 'A', 'professional_position': 'Engineer', 'motivations': []}},
            'key_takeaways': ['new'], 'exclude_opening_states': ['later']}
    prompt = SimpleNamespace(id=12, case_id=28, raw_response=raw, results_summary={'reviewed_narrative': edit})
    view = narrative_for_display(prompt)
    assert view['narrative_elements']['characters'] == [
        {'uri': 'a', 'label': 'A'}, {'uri': 'b', 'label': 'B', 'professional_position': 'Engineer', 'motivations': []}]
    assert view['narrative_elements']['resolution'] == data['narrative_elements']['resolution']
    assert view['narrative_elements']['setting']['initial_states'] == states[:1]
    assert view['timeline']['initial_fluents'] == states[:1]
    assert view['insights']['key_takeaways'] == ['new']
    assert json.loads(prompt.raw_response) == data
    prompt.raw_response = raw + ' '
    assert narrative_for_display(prompt) == data


def test_reviewed_character_title_requires_exact_label_and_unique_uri():
    person = {'uri': 'case#owner', 'label': 'Owner with Both Improvements'}
    correction = {'original': person['label'], 'text': 'Owner of the Driveway Culvert'}

    def labels(characters, title, case=11):
        raw = json.dumps({'narrative_elements': {'characters': characters}})
        review = {'case_id': case, 'id': 12, 'sha256': sha256(raw.encode()).hexdigest(),
                  'character_facts': {person['uri']: {'reviewed_label': title}}}
        prompt = SimpleNamespace(id=12, case_id=11, raw_response=raw,
                                 results_summary={'reviewed_narrative': review})
        result = narrative_for_display(prompt)['narrative_elements']['characters']
        assert prompt.raw_response == raw
        assert [c['uri'] for c in result] == [c['uri'] for c in characters]
        return [c['label'] for c in result]

    assert labels([person], correction) == [correction['text']]
    assert labels([person], correction, case=12) == [person['label']]
    assert labels([person, person], correction) == [person['label']] * 2
    for invalid in (None, {}, dict(correction, original='Other'), dict(correction, text='  ')):
        assert labels([person], invalid) == [person['label']]


def test_temporal_label_requires_matching_record_and_identifiers():
    from app.services.entity.temporal_labels import temporal_labels

    row = TemporaryRDFStorage(id=12, case_id=18, extraction_type='temporal_dynamics_enhanced',
                              entity_label='Discovery', rdf_json_ld={'@id': 'case-18#Discovery'})
    assert temporal_labels([row]) == {}
    edit = dict(row=12, case_id=18, original='Discovery', iri='case-18#Discovery',
                text='Discovery of a Possible Violation', evidence=['may violate'])
    row.provenance_metadata = {'temporal_label': edit}
    assert temporal_labels([row]) == {'Discovery': edit['text']}
    assert temporal_labels([row, row]) == {}
    assert row.entity_label == 'Discovery'
    for key, other in [('case_id', 19), ('row', 16), ('original', 'Other'), ('iri', 'other'),
                       ('evidence', []), ('text', ' ')]:
        row.provenance_metadata = {'temporal_label': dict(edit, **{key: other})}
        assert temporal_labels([row]) == {}
