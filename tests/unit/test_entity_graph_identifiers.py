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


def test_party_and_role_can_have_the_same_title(monkeypatch):
    from rdflib import RDF

    case = Namespace('http://proethica.org/ontology/case/12#')
    core = Namespace('http://proethica.org/ontology/core#')
    graph = Graph()
    title = 'County Commission'
    agent, role = case.Agent_County_Commission, case.County_Commission_Decision_Maker
    graph.add((agent, RDF.type, core.Agent))
    graph.add((agent, core.hasRole, role))
    for uri in (agent, role):
        graph.add((uri, RDFS.label, Literal(title)))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [dict(id='role', label=title, entity_uri=str(role))]
    edges = []
    lookup = {title.lower(): 'role'}
    assert _add_committed_graph_edges(12, nodes, edges, lookup) == 1
    assert len(nodes) == 2
    assert lookup[title.lower()] == 'role'
    assert nodes[1]['entity_uri'] == str(agent)
    assert nodes[1]['definition'] == 'Case participant'
    assert (edges[0]['source'], edges[0]['type'], edges[0]['target']) == (
        nodes[1]['id'], 'hasRole', 'role')
    assert _add_committed_graph_edges(12, nodes, edges, lookup) == 0
    assert len(nodes) == 2


@pytest.mark.parametrize('also_agent', [False, True])
def test_public_is_the_party_owed_protection(monkeypatch, also_agent):
    from rdflib import RDF, SKOS

    case = Namespace('http://proethica.org/ontology/case/8#')
    core = Namespace('http://proethica.org/ontology/core#')
    intermediate = Namespace('http://proethica.org/ontology/intermediate#')
    graph = Graph()
    graph.add((case.Community, RDF.type, intermediate.PublicInterest))
    if also_agent:
        graph.add((case.Community, RDF.type, core.Agent))
    graph.add((case.Community, SKOS.definition, Literal('Residents who rely on the watershed.')))
    graph.add((case.Community, core.hasRole, case.AffectedPublic))
    graph.add((case.EngineerRole, intermediate.owesDutyToward, case.Community))
    for uri, label in [(case.Community, 'Community'), (case.AffectedPublic, 'Affected public'),
                       (case.EngineerRole, 'Public responsibility')]:
        graph.add((uri, RDFS.label, Literal(label)))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [dict(id='role', label='Affected public', entity_uri=str(case.AffectedPublic)),
             dict(id='engineer', label='Public responsibility', entity_uri=str(case.EngineerRole))]
    edges = []
    assert _add_committed_graph_edges(8, nodes, edges, {}) == 2
    assert len(nodes) == 3
    assert nodes[-1]['definition'] == 'Residents who rely on the watershed.'
    assert {(e['source'], e['type'], e['target']) for e in edges} == {
        ('engineer', 'owesDutyToward', 'agent_Community'),
        ('agent_Community', 'hasRole', 'role'),
    }


@pytest.mark.parametrize('reverse', [False, True])
def test_resource_uri_takes_priority_over_same_title_citation(monkeypatch, reverse):
    case = Namespace('http://proethica.org/ontology/case/8#')
    core = Namespace('http://proethica.org/ontology/core#')
    graph = Graph()
    resource, board = case['BER_Case_22-5'], case.Agent_Board
    title = 'BER Case 22-5'
    graph.add((resource, RDFS.label, Literal(title)))
    graph.add((board, RDFS.label, Literal('Board')))
    graph.add((resource, core.citedByAgent, board))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [
        dict(id='resource', label=title, entity_uri=str(resource)),
        dict(id='citation', label=title, entity_uri=''),
        dict(id='board', label='Board', entity_uri=str(board)),
    ]
    if reverse:
        nodes.reverse()
    lookup = {n['label'].lower(): n['id'] for n in nodes}
    edges = []
    assert _add_committed_graph_edges(8, nodes, edges, lookup) == 1
    assert (edges[0]['source'], edges[0]['target']) == ('resource', 'board')


@pytest.mark.parametrize("reverse", [False, True])
def test_decision_focus_uses_identifiers_and_distinguishes_categories(reverse):
    from types import SimpleNamespace
    from app.services.entity.entity_graph_service import _add_analysis_product_edges

    base = 'http://proethica.org/ontology/case/9#'

    def row(i, kind, label, uri, **data):
        return SimpleNamespace(id=i, extraction_type=kind, entity_label=label,
                               entity_uri=base + uri, rdf_json_ld=data)

    def decision(i, **data):
        return row(i, 'canonical_decision_point', str(i), f'DP{i}', **data)

    rows = [
        row(1, 'obligations', 'Safety', 'Duty'),
        row(2, 'principles', 'Safety', 'Principle'),
        row(3, 'constraints', 'Disclosure limit', 'Limit'),
        row(4, 'states', 'No waiting period', 'State'),
        row(5, 'obligations', 'Competence', 'Competence'),
        decision(6, obligation_label='Safety and competence', obligation_uri=base + 'Duty'),
        decision(7, obligation_label='Competence'),
        decision(8, obligation_label='Safety'),
        decision(9, obligation_label='Competence', obligation_uri=base + 'Missing'),
        decision(10, focus_references=[
            dict(type='principle', uri=base + 'Principle'),
            dict(type='constraint', uri=base + 'Limit'),
            dict(type='constraint', uri=base + 'Limit'),
            dict(type='obligation', uri=base + 'State'),
        ]),
        decision(11, focus_references=[dict(type='state', uri=base + 'State')]),
        row(12, 'roles', 'Lead reviewer', 'LeadReviewer'),
        decision(13, focus_references=[dict(type='role', uri=base + 'LeadReviewer')]),
        decision(14, obligation_label='Lead reviewer'),
        decision(15, obligation_uri=base + 'LeadReviewer'),
        row(16, 'roles', 'Competence', 'OtherRole'),
        decision(17, focus_references=[dict(type='role', uri=base + 'Duty')]),
    ]
    if reverse:
        rows.reverse()
    edges = []
    assert _add_analysis_product_edges(9, rows, edges, {}) == 6
    assert {(e['source'], e['target']) for e in edges if e['type'] == 'focuses_on'} == {
        ('canonical_decision_point_6', 'obligations_1'),
        ('canonical_decision_point_7', 'obligations_5'),
        ('canonical_decision_point_10', 'principles_2'),
        ('canonical_decision_point_10', 'constraints_3'),
        ('canonical_decision_point_11', 'states_4'),
        ('canonical_decision_point_13', 'roles_12'),
    }


@pytest.mark.parametrize('existing_type', [None, 'focuses_on', 'involves_constraint', 'involvesConstraint'])
def test_committed_constraint_uses_case_uris_once(monkeypatch, existing_type):
    case = Namespace('http://proethica.org/ontology/case/20#')
    predicates = Namespace('http://proethica.org/ontology/cases#')
    graph = Graph()
    graph.add((case.DP3, RDFS.label, Literal('DP3')))
    graph.add((case.Limit, RDFS.label, Literal('Limit')))
    graph.add((case.DP3, predicates.involvesConstraint, case.Limit))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [
        dict(id='decision', type='canonical_decision_point', label='Competition', entity_uri=str(case.DP3)),
        dict(id='other', type='canonical_decision_point', label='DP3', entity_uri=str(case.DP4)),
        dict(id='constraint', type='constraints', label='Limit', entity_uri=str(case.Limit)),
        dict(id='duty', type='obligations', label='Limit', entity_uri=str(case.Other)),
    ]
    lookup = {n['label'].lower(): n['id'] for n in nodes}
    edges = []
    if existing_type:
        edges.append(dict(source='decision', target='constraint', type=existing_type))
    assert _add_committed_graph_edges(20, nodes, edges, lookup) == int(existing_type is None)
    assert [(e['source'], e['target'], e['type']) for e in edges] == [
        ('decision', 'constraint', existing_type or 'involves_constraint')
    ]


def test_constraint_skips_missing_ambiguous_and_mistyped_targets(monkeypatch):
    case = Namespace('http://proethica.org/ontology/case/9#')
    predicates = Namespace('http://proethica.org/ontology/cases#')
    graph = Graph()
    graph.add((case.DP4, RDFS.label, Literal('DP4')))
    for target in [case.Absent, case.Duplicate, case.Standard]:
        graph.add((target, RDFS.label, Literal('Limit')))
        graph.add((case.DP4, predicates.involvesConstraint, target))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [
        dict(id='dp', type='canonical_decision_point', label='DP4', entity_uri=str(case.DP4)),
        dict(id='state', type='states', label='Limit', entity_uri=str(case.Standard)),
        dict(id='c1', type='constraints', label='Limit', entity_uri=str(case.Duplicate)),
        dict(id='c2', type='constraints', label='Limit', entity_uri=str(case.Duplicate)),
    ]
    edges = []
    assert _add_committed_graph_edges(9, nodes, edges, {'dp4': 'dp', 'limit': 'c1'}) == 0
    assert not edges


def test_joint_decision_requires_both_sources_for_each_party(monkeypatch):
    from types import SimpleNamespace
    from rdflib import RDF

    graph = Graph()
    case = Namespace('http://proethica.org/ontology/case/118#')
    core = Namespace('http://proethica.org/ontology/core#')
    cases = Namespace('http://proethica.org/ontology/cases#')
    for who in (case.Agent_Firm_A, case.Agent_Firm_B, case.Agent_Firm_C, case.Agency):
        graph.add((who, RDF.type, core.Agent))
        if who != case.Agency:
            graph.add((case.DP2, cases.decidedByAgent, who))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [dict(id='decision', type='canonical_decision_point',
                  label='Protest and Hearing Request', entity_uri=str(case.DP2))]
    record = SimpleNamespace(extraction_type='canonical_decision_point', entity_uri=str(case.DP2),
                             rdf_json_ld={'decision_maker_uris': [
                                 str(case.Agent_Firm_B), str(case.Agent_Firm_C), str(case.Agency)]})
    edges = []
    _add_committed_graph_edges(118, nodes, edges, {}, [record])
    assert {(e['source'], e['type'], e['target']) for e in edges} == {
        ('decision', 'decided_by', 'agent_Agent_Firm_B'),
        ('decision', 'decided_by', 'agent_Agent_Firm_C'),
    }


@pytest.mark.parametrize("has_working_duty", [False, True])
def test_committed_condition_with_or_without_working_duty(monkeypatch, has_working_duty):
    from rdflib import RDF, SKOS

    graph = Graph()
    case = Namespace('http://proethica.org/ontology/case/86#')
    core = Namespace('http://proethica.org/ontology/core#')
    other = Namespace('http://proethica.org/ontology/case/100#')
    for subject in (case.Loyalty, case.Report, other.Loyalty):
        graph.add((subject, RDF.type, core.Obligation))
        graph.add((subject, core.obligatedParty, case.A))
        graph.add((subject, RDFS.label, Literal('Duty')))
        graph.add((subject, SKOS.definition, Literal('Protect client information')))
    graph.add((case.A, RDF.type, core.Agent))
    graph.add((case.A, RDFS.label, Literal('Engineer A')))
    graph.add((case.Loyalty, core.defeasibleUnder, case.NoRemedy))
    graph.add((other.Loyalty, core.defeasibleUnder, case.Unrelated))
    graph.add((case.Unrelated, RDF.type, core.State))
    graph.add((case.Unrelated, RDFS.label, Literal('Other')))
    graph.add((case.Unrelated, RDFS.comment, Literal('Outside this case')))
    graph.add((case.NoRemedy, RDF.type, core.State))
    graph.add((case.NoRemedy, RDFS.label, Literal('No corrective action')))
    graph.add((case.NoRemedy, RDFS.comment, Literal('If the client fails to act')))
    graph.add((case.NoRemedy, core.activatesObligation, case.Report))
    graph.add((case.Report, core.prevailsOver, case.Loyalty))
    nodes = [dict(id='report', db_id=1, type='obligations', label='Duty', entity_uri=str(case.Report))]
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    edges = []
    if has_working_duty:
        nodes.append(dict(id='loyalty', db_id=2, type='obligations', label='Duty',
                          entity_uri=str(case.Loyalty)))
    _add_committed_graph_edges(86, nodes, edges, {'duty': 'report'})
    ids = {node['entity_uri']: node['id'] for node in nodes}
    assert len(nodes) == len(ids) == 4
    duty, condition, party = (ids[str(u)] for u in (case.Loyalty, case.NoRemedy, case.A))
    assert {(e['source'], e['target'], e['type']) for e in edges} == {
        ('report', party, 'obligatedParty'), (duty, party, 'obligatedParty'),
        ('report', duty, 'prevailsOver'), (duty, condition, 'defeasibleUnder'),
        (condition, 'report', 'activatesObligation'),
    }


@pytest.mark.parametrize("reverse", [False, True])
def test_revocation_event_and_license_state_keep_distinct_edges(monkeypatch, reverse):
    from rdflib import RDF

    case = Namespace("http://proethica.org/ontology/case/148#")
    core = Namespace("http://proethica.org/ontology/core#")
    graph = Graph()
    title = "Contractor License Revocation"
    event = case.Contractor_License_Revocation_Event
    state = case.Contractor_License_Revocation
    for term, kind in [(state, core.State), (event, core.Event)]:
        graph.add((term, RDF.type, kind))
        graph.add((term, RDFS.label, Literal(title)))
    graph.add((state, core.activatedByEvent, event))
    graph.add((event, core.initiates, state))
    monkeypatch.setattr(committed_case_graph, 'load_case_graph', lambda _: graph)
    nodes = [
        dict(id='event', entity_uri='', label=title, entity_type='events'),
        dict(id='state', entity_uri=str(state), label=title, entity_type='States'),
    ]
    if reverse:
        nodes.reverse()
    lookup = {n['label'].lower(): n['id'] for n in nodes}
    edges = []
    _add_committed_graph_edges(148, nodes, edges, lookup)
    assert {(e['source'], e['type'], e['target']) for e in edges} == {
        ('event', 'initiates', 'state'),
        ('state', 'activatedByEvent', 'event'),
    }


def test_opinion_author_distinct_from_organization_board(monkeypatch):
    from rdflib import RDF

    g = Graph()
    case = Namespace("http://proethica.org/ontology/case/73#")
    core = Namespace("http://proethica.org/ontology/core#")
    cases = Namespace("http://proethica.org/ontology/cases#")
    for agent in (case.Author, case.Board):
        g.add((agent, RDF.type, core.Agent))
        g.add((agent, RDFS.label, Literal("Board")))
    g.add((case.Author, RDF.type, cases.DeliberativeBody))
    monkeypatch.setattr(committed_case_graph, "load_case_graph", lambda _: g)
    nodes = []
    _add_committed_graph_edges(73, nodes, [], {})
    assert len(nodes) == 2
    descriptions = {n["entity_uri"]: n["definition"] for n in nodes}
    assert "issues the ethics opinion" in descriptions[str(case.Author)]
    assert descriptions[str(case.Board)] == "Case participant"


def test_graph_uses_each_boards_own_committed_description(monkeypatch):
    from rdflib import RDF, SKOS

    case = Namespace("http://proethica.org/ontology/case/73#")
    core = Namespace("http://proethica.org/ontology/core#")
    cases = Namespace("http://proethica.org/ontology/cases#")
    graph = Graph()
    graph.add((case.Author, RDF.type, cases.DeliberativeBody))
    expected = {
        case.Author: "The Board advised A to disclose the risk of outages.",
        case.Board: "The organization’s board will consider A’s report.",
    }
    for agent, text in expected.items():
        graph.add((agent, RDF.type, core.Agent))
        graph.add((agent, RDFS.label, Literal("Board")))
        graph.add((agent, RDFS.comment, Literal("Internal processing note")))
        graph.add((agent, SKOS.definition, Literal(text)))
    monkeypatch.setattr(committed_case_graph, "load_case_graph", lambda _: graph)
    nodes = []
    _add_committed_graph_edges(73, nodes, [], {})
    assert len(nodes) == 2
    assert {n["entity_uri"]: n["definition"] for n in nodes} == {
        str(agent): text for agent, text in expected.items()
    }
