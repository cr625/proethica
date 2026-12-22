"""Check shared actions against the performers in the committed case graph."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from rdflib import Graph, Literal, Namespace, RDF, RDFS

from app.services.entity import committed_case_graph
from app.services.validation.synthesis_view_builder import timeline_view


def test_both_engineers_requires_two_engineers_on_the_same_action(monkeypatch):
    case = Namespace('http://proethica.org/ontology/case/23#')
    core = Namespace('http://proethica.org/ontology/core#')
    proeth = Namespace('http://proethica.org/ontology/intermediate#')
    graph = Graph()
    for actor, role in [(case.A, case.WitnessA), (case.B, case.WitnessB)]:
        graph.add((actor, RDF.type, core.Agent))
        graph.add((actor, core.hasRole, role))
        graph.add((role, RDF.type, proeth.EngineerRole))
        graph.add((case.Testimony, core.isPerformedBy, actor))
    graph.add((case.A, RDFS.label, Literal('Engineer A')))
    graph.add((case.Review, core.isPerformedBy, case.A))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    storage = MagicMock()
    monkeypatch.setattr(timeline_view, 'TemporaryRDFStorage', storage)
    rows = [
        SimpleNamespace(id=i, entity_label=name, rdf_json_ld={
            '@id': str(case[f'Action_{name}']), '@type': 'proeth:Action',
            'proeth:hasAgent': agent,
        })
        for i, (name, agent) in enumerate([
            ('Testimony', 'Both Engineers'), ('Review', 'Both Engineers'),
            ('Design', 'Engineer A'), ('Report', 'Unknown witness'),
        ])
    ]

    def flags():
        storage.query.filter_by.return_value.order_by.return_value.all.side_effect = [rows, [], []]
        timeline = timeline_view.TimelineViewMixin().get_timeline_view(23)
        return [entry['agent_in_model'] for entry in timeline['entries']]

    assert flags() == [True, False, True, False]
    graph.remove((case.B, RDF.type, core.Agent))
    assert flags()[0] is False
    graph.add((case.B, RDF.type, core.Agent))
    graph.remove((case.WitnessB, RDF.type, proeth.EngineerRole))
    assert flags()[0] is False
    graph.add((case.WitnessB, RDF.type, proeth.EngineerRole))
    graph.add((case.Testimony, core.isPerformedBy, case.Company))
    assert flags()[0] is False
