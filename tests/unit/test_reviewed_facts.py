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


def test_provision_titles_require_the_reviewed_action_or_event_and_preserve_source():
    from bs4 import BeautifulSoup
    from flask import Flask, render_template
    from app.services.validation.synthesis_view_builder.source_views import _provision_mapper

    name = 'Project Withdrawal'
    title = 'Withdrawal if the client rejects both options'
    iri = 'case-88#Project_Withdrawal'
    row = TemporaryRDFStorage(
        id=8, case_id=88, extraction_type='temporal_dynamics_enhanced', entity_label=name,
        rdf_json_ld={'@id': iri, '@type': 'proeth:Action'},
        provenance_metadata={'temporal_label': dict(
            row=8, case_id=88, original=name, iri=iri, text=title, evidence=['if the client refuses'])})
    mapping = dict(entity_type='action', entity_label=name, reasoning='The refusal is conditional.')
    display = _provision_mapper([row])
    item = display(mapping)
    assert item == dict(mapping, display_label=title)
    assert 'display_label' not in mapping and item['entity_label'] == name
    for other in (dict(mapping, entity_type='state'), dict(mapping, entity_type='event'),
                  dict(mapping, entity_label='Withdrawal'), name):
        assert display(other) == other
    assert _provision_mapper([row, row])(mapping) == mapping
    row.rdf_json_ld['@type'] = 'proeth:Event'
    event = dict(mapping, entity_type='Event')
    assert _provision_mapper([row])(event)['display_label'] == title
    row.provenance_metadata['temporal_label']['case_id'] = 87
    assert _provision_mapper([row])(event) == event

    view = dict(provisions=[dict(code_section='II.1.', top_mappings=[item],
                                 applies_to=[item, dict(mapping, entity_type='state')])])
    with Flask('app').app_context():
        html = render_template('shared/synthviews/_provisions.html', view=view)
    page = BeautifulSoup(html, 'html.parser')
    assert page.select_one('.provision-mapping-label').text == title
    assert [a.text for a in page.select('.provision-all-label')] == [title, name]
    assert page.select_one('.provision-mapping-reasoning').text == mapping['reasoning']


def test_evidence_caption_qualifies_event_without_retargeting_passage(monkeypatch):
    from rdflib import Graph, Literal, Namespace, RDF, RDFS, SKOS
    from rdflib.namespace import OWL
    from app.services.entity import board_links

    graph = Graph()
    case = Namespace("http://proethica.org/ontology/case/12#")
    graph.add((case.Pattern, board_links.RESOLVES, case.Conclusion_1))
    graph.add((case.Discovery, RDF.type, OWL.NamedIndividual))
    graph.add((case.Discovery, RDFS.label, Literal("Violation")))
    graph.add((case.Discovery, SKOS.prefLabel, Literal("Possible Violation")))
    item = dict(fragment="Discovery", label="Violation", anchor="fact-" + "c" * 16)
    record = dict(basis=sha256(b"Answer\nAnalysis").hexdigest(), resolution="Pattern",
                  facts={"A identified a risk.": item})
    monkeypatch.setattr(board_links, "load_case_graph", lambda _: graph)
    monkeypatch.setattr(board_links, "_review", lambda _: {"Conclusion_1": record})
    res = dict(resolution_narrative="Analysis", determinative_facts=list(record["facts"]),
               determinative_principles=[])
    conclusion = dict(conclusion_type="board", label="Conclusion_1", text="Answer", resolution=res)
    view = dict(board_questions=[dict(linked_conclusions=[conclusion])])

    def link():
        return board_links.board_links(12, view)[0]["links"][0]

    assert link() == dict(text="A identified a risk.", target="Possible Violation", case_link=False,
                          path="/entity/proethica-case-12/Discovery?view=case#" + item["anchor"])
    graph.add((case.Discovery, SKOS.prefLabel, Literal("Other")))
    assert link()["target"] == "Violation"
    item["label"] = "Possible Violation"
    assert link()["case_link"] and not link()["target"]


def test_reasoning_title_requires_a_unique_reviewed_action_in_the_same_case():
    from app.services.entity.temporal_labels import reviewed_display_labels

    name = 'Unanalyzed Material Removal'
    title = 'The Client Contacts Another Firm'
    iri = 'http://proethica.org/ontology/case/149#Action_Unanalyzed_Material_Removal'
    action = TemporaryRDFStorage(
        id=101, case_id=149, extraction_type='temporal_dynamics_enhanced', entity_label=name,
        rdf_json_ld={'@id': iri, '@type': 'proeth:Action'},
        provenance_metadata={'temporal_label': dict(row=101, case_id=149, original=name, iri=iri,
                                                   text=title, evidence=['contacts another firm'])},
    )
    source = dict(action_id='case-149#Unanalyzed_Material_Removal', action_label=name)
    link = TemporaryRDFStorage(
        id=201, case_id=149, extraction_type='causal_normative_link',
        entity_label='CausalLink_' + name, rdf_json_ld=source.copy(),
    )
    assert reviewed_display_labels([link, action]) == {101: title, 201: title + ' (Reasoning)'}
    assert link.entity_label == 'CausalLink_' + name and link.rdf_json_ld == source
    assert reviewed_display_labels([link, action, action]) == {}
    assert reviewed_display_labels([link]) == {}
    for bad in [None, {}, {'action_label': []}, dict(source, action_id='case-149#Other'),
                dict(source, action_label='Other'), dict(source, action_id='case-7#Unanalyzed_Material_Removal')]:
        link.rdf_json_ld = bad
        assert reviewed_display_labels([action, link]) == {101: title}
    link.rdf_json_ld = source
    link.entity_label = 'Independent title'
    assert reviewed_display_labels([action, link]) == {101: title}
    link.entity_label = 'CausalLink_' + name
    action.rdf_json_ld = {'@id': iri, '@type': 'proeth:Event'}
    assert reviewed_display_labels([action, link]) == {101: title}


def test_timeline_uses_only_a_unique_visible_reviewed_action_for_a_punctuated_reference(monkeypatch):
    from unittest.mock import MagicMock
    from rdflib import Graph
    from app.services.entity import committed_case_graph
    from app.services.validation.synthesis_view_builder import timeline_view

    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: Graph())
    storage = MagicMock()
    monkeypatch.setattr(timeline_view, 'TemporaryRDFStorage', storage)
    name = "Sealing Registered Engineers' Plans"
    iri = 'http://proethica.org/ontology/case/163#Action_Sealing_Registered_Engineers__Plans'
    action = TemporaryRDFStorage(
        id=10, case_id=163, extraction_type='temporal_dynamics_enhanced', entity_label=name,
        rdf_json_ld={'@id': iri, '@type': 'proeth:Action'},
        provenance_metadata={'temporal_label': dict(row=10, case_id=163, original=name, iri=iri,
                                                   text='A Seals Plans', evidence=['affixes his seal'])},
    )
    source = dict(action_id="case-163#Sealing_Registered_Engineers'_Plans",
                  action_label=name, reasoning='The Board explained who should seal each segment.')
    link = TemporaryRDFStorage(id=11, case_id=163, extraction_type='causal_normative_link',
                               entity_label='CausalLink_' + name, rdf_json_ld=source.copy())

    def explanations(*rows):
        storage.query.filter_by.return_value.order_by.return_value.all.side_effect = [rows, [], [link]]
        result = timeline_view.TimelineViewMixin().get_timeline_view(163)
        return [e['causal_reasoning'] for e in result['entries']]

    assert explanations(action) == [source['reasoning']]
    assert explanations(action, action) == ['', '']
    link.rdf_json_ld = dict(source, action_id='case-163#Different')
    assert explanations(action) == ['']
    link.case_id = 164
    link.rdf_json_ld = dict(source, action_id=source['action_id'].replace('163', '164'))
    assert explanations(action) == ['']
    link.case_id, link.rdf_json_ld = 163, source
    action.rdf_json_ld['proeth:modality'] = 'context'
    assert explanations(action) == []
    action.rdf_json_ld = {'@id': iri, '@type': 'proeth:Event'}
    assert explanations(action) == ['']
    action.rdf_json_ld['@type'] = 'proeth:Action'
    action.provenance_metadata = None
    assert explanations(action) == ['']
    link.rdf_json_ld = dict(source, action_id='case-163#Sealing_Registered_Engineers__Plans')
    assert explanations(action) == [source['reasoning']]


def test_reference_note_stays_with_the_provision_and_preserves_quoted_text(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from bs4 import BeautifulSoup
    from flask import Flask, render_template
    from app.services.validation.synthesis_view_builder import source_views

    note = 'The Board discusses notice under this number. <em>Check the discussion.</em>'
    text = 'Engineers shall conform with state registration laws in the practice of engineering.'
    rows = [
        TemporaryRDFStorage(id=1, case_id=126, extraction_type='code_provision_reference',
                            entity_label='III.8.a.', entity_definition=text,
                            rdf_json_ld={'referenceNote': note}),
        TemporaryRDFStorage(id=2, case_id=126, extraction_type='code_provision_reference',
                            entity_label='II.4.', entity_definition='Other section',
                            rdf_json_ld={}),
    ]
    storage = MagicMock()
    storage.query.filter.return_value.order_by.return_value.all.return_value = rows
    monkeypatch.setattr(source_views, 'TemporaryRDFStorage', storage)
    document = MagicMock()
    document.query.get.return_value = SimpleNamespace(doc_metadata={})
    monkeypatch.setattr(source_views, 'Document', document)
    builder = source_views.SourceViewsMixin()
    monkeypatch.setattr(builder, '_published_filter', lambda query: query, raising=False)
    monkeypatch.setattr(builder, '_fetch_class_definitions', lambda labels: {}, raising=False)
    with Flask('app').app_context():
        view = builder.get_provisions_view(126)
        html = render_template('shared/synthviews/_provisions.html', view=view)

    page = BeautifulSoup(html, 'html.parser')
    reference, = page.select('.provision-reference-note')
    assert reference.text == note and reference.find('em') is None
    card = reference.find_parent(class_='provision-card')
    assert card.select_one('.provision-code').text == 'III.8.a'
    assert card.select_one('.provision-text').text == text
