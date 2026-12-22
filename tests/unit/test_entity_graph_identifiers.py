"""Two case individuals can share a display title without sharing edges."""

import pytest
from rdflib import Graph, Literal, Namespace, RDFS

from app.services.entity import committed_case_graph
from app.services.entity.entity_graph_service import _add_committed_graph_edges


@pytest.mark.parametrize("reverse", [False, True])
def test_graph_uses_both_identifiers_when_titles_collide(monkeypatch, reverse):
    case = Namespace("http://proethica.org/ontology/case/77#")
    core = Namespace("http://proethica.org/ontology/core#")
    graph = Graph()
    title = "Engineering Titles in ENGCO’s Brochure"
    state = case.ENGCO_Brochure_Engineer_Title_Misuse
    for uri, text in [(state, title), (case.DP1, title.upper()), (case.Action, "Action"),
                      (case.Other, title), (case.Restriction, "Limit")]:
        graph.add((uri, RDFS.label, Literal(text)))
    graph.add((case.Action, core.initiates, state))
    graph.add((state, core.activatesConstraint, case.Restriction))
    graph.add((case.DP1, core.involvesConstraint, case.Restriction))
    graph.add((case.Other, core.affects, case.Restriction))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [
        dict(id='state', entity_uri=str(state), label=title),
        dict(id='decision', entity_uri=str(case.DP1), label=title.upper()),
        dict(id='act', entity_uri=str(case.Action), label='Action'),
        dict(id='limit', entity_uri='', label='Limit'),
    ]
    if reverse:
        nodes.reverse()
    lookup = {n['label'].lower(): n['id'] for n in nodes}
    edges = []
    assert _add_committed_graph_edges(77, nodes, edges, lookup) == 3
    assert {(e['source'], e['type'], e['target']) for e in edges} == {
        ('act', 'initiates', 'state'),
        ('state', 'activatesConstraint', 'limit'),
        ('decision', 'involvesConstraint', 'limit'),
    }


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('both', [False, True])
def test_state_and_capability_share_iri(monkeypatch, reverse, both):
    from types import SimpleNamespace

    graph = Graph()
    case = Namespace('http://proethica.org/ontology/case/129#')
    core = Namespace('http://proethica.org/ontology/core#')
    shared = case.Judgment
    nodes = []
    for key, kind, term, label in [
        (1, 'states', shared, 'Judgment'),
        (2, 'capabilities', shared, 'Judgment'),
        (3, 'code_provision_reference', case.Code, 'Code'),
        (4, 'obligations', case.Duty, 'Duty'),
    ]:
        nodes.append(dict(id=f'{kind}_{key}', db_id=key, type=kind, label=label, entity_uri=str(term)))
        graph.add((term, RDFS.label, Literal(label)))
    graph.add((shared, core.activatesObligation, case.Duty))
    graph.add((case.Duty, core.requiresCapability, shared))
    graph.add((case.Code, core.appliesTo, shared))
    if reverse:
        nodes.reverse()
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    refs = [{'entity_label': 'Judgment', 'entity_type': 'state'}]
    if both:
        refs.append({'entity_label': 'Judgment', 'entity_type': 'capability'})
    code = SimpleNamespace(id=3, extraction_type='code_provision_reference', rdf_json_ld={'appliesTo': refs})
    edges = []
    lookup = {n['label'].lower(): n['id'] for n in nodes}
    _add_committed_graph_edges(129, nodes, edges, lookup, [code])
    expected = {
        ('states_1', 'activatesObligation', 'obligations_4'),
        ('obligations_4', 'requiresCapability', 'capabilities_2'),
        ('code_provision_reference_3', 'appliesTo', 'states_1'),
    }
    if both:
        expected.add(('code_provision_reference_3', 'appliesTo', 'capabilities_2'))
    assert {(e['source'], e['type'], e['target']) for e in edges} == expected
