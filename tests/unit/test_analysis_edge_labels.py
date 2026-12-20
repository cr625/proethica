"""Decision-point links resolved by label.

A decision point of an extraction that stored the label of its duty or of the
deciding party without a reference is linked by that label when it is the
exact rdfs:label of one committed individual of the category. A reference the
store carries stays the stronger source; a label that names nothing is free
text of the synthesis, and a label two individuals carry is a recorded miss.
"""
from types import SimpleNamespace

from rdflib import Graph, Literal, Namespace, RDF, RDFS

import app.services.extraction.analysis_edges as ae

CASE = Namespace("http://proethica.org/ontology/case/57#")
CORE = Namespace("http://proethica.org/ontology/core#")
PROV = Namespace("http://www.w3.org/ns/prov#")

REPORTING = "Engineer Intern A Material Facts Reporting Duty"
OMISSION = "Intern A Material Fact Omission"
INTERN = "Engineer Intern A"


def _graph(*extra):
    g = Graph()
    dp = CASE["DP1"]
    g.add((dp, RDF.type, ae.CASES.DecisionPoint))
    g.add((dp, ae.PROETH.decisionPointId, Literal("DP1")))
    for frag, cat, label in (
            ("Engineer_Intern_A_Material_Facts_Reporting_Duty", "Obligation", REPORTING),
            ("Intern_A_Material_Fact_Omission", "Constraint", OMISSION),
            ("Agent_Engineer_Intern_A", "Agent", INTERN)) + extra:
        g.add((CASE[frag], RDF.type, CORE[cat]))
        g.add((CASE[frag], RDFS.label, Literal(label)))
    return g


def _expect(monkeypatch, g, **slots):
    row = SimpleNamespace(rdf_json_ld={"focus_id": "DP1", **slots}, entity_label="DP1")
    monkeypatch.setattr(ae, "_rows", lambda case_id, etype:
                        [row] if etype == "canonical_decision_point" else [])
    edges, misses = ae.build_expectations(57, g)
    return {(p, str(o).rsplit("#", 1)[-1]): src for _, p, o, src in edges}, misses


def test_labels_link_a_point_that_stores_no_reference(monkeypatch):
    edges, misses = _expect(monkeypatch, _graph(), obligation_label=REPORTING, obligation_uri="",
                            constraint_label=OMISSION, constraint_uri="",
                            role_label=INTERN, role_uri=None)
    assert set(edges) == {
        ("involvesObligation", "Engineer_Intern_A_Material_Facts_Reporting_Duty"),
        ("involvesConstraint", "Intern_A_Material_Fact_Omission"),
        ("decidedByAgent", "Agent_Engineer_Intern_A"),
    }
    assert all(isinstance(src, ae.LabelSource) for src in edges.values())
    assert edges[("decidedByAgent", "Agent_Engineer_Intern_A")] == INTERN
    assert misses == []


def test_label_match_is_exact_apart_from_whitespace(monkeypatch):
    g = _graph()
    spaced, _ = _expect(monkeypatch, g, obligation_label=f"  {REPORTING.replace(' ', '  ', 1)} ")
    assert ("involvesObligation", "Engineer_Intern_A_Material_Facts_Reporting_Duty") in spaced
    lowered, misses = _expect(monkeypatch, g, obligation_label=REPORTING.lower())
    assert lowered == {} and misses == []


def test_free_text_label_is_no_edge_and_no_miss(monkeypatch):
    edges, misses = _expect(monkeypatch, _graph(),
                            obligation_label="the duty to report all material facts",
                            role_label="Engineers A and B")
    assert edges == {} and misses == []


def test_label_of_two_individuals_is_a_miss(monkeypatch):
    g = _graph(("Engineer_Intern_A_Reporting_Duty_Discussion", "Obligation", REPORTING))
    edges, misses = _expect(monkeypatch, g, obligation_label=REPORTING)
    assert edges == {}
    assert len(misses) == 1 and "carried by 2 committed Obligation individuals" in misses[0]


def test_obligation_named_in_the_constraint_slot_is_a_second_obligation(monkeypatch):
    g = _graph(("Engineer_Intern_A_Candor_Duty", "Obligation", "Engineer Intern A Candor Duty"))
    edges, misses = _expect(monkeypatch, g, obligation_label=REPORTING,
                            constraint_label="Engineer Intern A Candor Duty")
    assert set(edges) == {("involvesObligation", "Engineer_Intern_A_Material_Facts_Reporting_Duty"),
                          ("involvesObligation", "Engineer_Intern_A_Candor_Duty")}
    assert misses == []


def test_constraint_named_in_the_obligation_slot_takes_an_empty_constraint_slot(monkeypatch):
    g = _graph(("Intern_A_Scope_Limit", "Constraint", "Intern A Scope Limit"))
    moved, _ = _expect(monkeypatch, g, obligation_label=OMISSION)
    assert set(moved) == {("involvesConstraint", "Intern_A_Material_Fact_Omission")}
    # with a constraint of its own the point keeps that one, and the mis-slotted label adds nothing
    kept, misses = _expect(monkeypatch, g, obligation_label=OMISSION, constraint_label="Intern A Scope Limit")
    assert set(kept) == {("involvesConstraint", "Intern_A_Scope_Limit")}
    assert misses == []


def test_stored_reference_is_not_replaced_by_the_label(monkeypatch):
    # the reference resolves: the label is not consulted, and the source is the reference
    ref = "case-57#Engineer_Intern_A_Material_Facts_Reporting_Duty"
    edges, _ = _expect(monkeypatch, _graph(), obligation_uri=ref, obligation_label=REPORTING)
    src = edges[("involvesObligation", "Engineer_Intern_A_Material_Facts_Reporting_Duty")]
    assert src == ref and not isinstance(src, ae.LabelSource)
    # the reference does not resolve: a miss, as before, whatever the label says
    edges, misses = _expect(monkeypatch, _graph(), obligation_uri="case-57#No_Such_Duty",
                            obligation_label=REPORTING)
    assert edges == {}
    assert any("No_Such_Duty" in m for m in misses)


def test_edge_of_a_reference_and_a_label_keeps_the_reference(monkeypatch):
    # the constraint slot names an Obligation that the additional references also hold
    g = _graph(("Engineer_Intern_A_Candor_Duty", "Obligation", "Engineer Intern A Candor Duty"))
    extra = "http://proethica.org/ontology/case/57#Engineer_Intern_A_Candor_Duty"
    row = SimpleNamespace(rdf_json_ld={
        "focus_id": "DP1",
        "obligation_uri": "case-57#Engineer_Intern_A_Material_Facts_Reporting_Duty",
        "constraint_label": "Engineer Intern A Candor Duty", "constraint_uri": "",
        "additional_obligation_uris": [extra]}, entity_label="DP1")
    monkeypatch.setattr(ae, "_rows", lambda case_id, etype:
                        [row] if etype == "canonical_decision_point" else [])
    edges, misses = ae.build_expectations(57, g)
    candor = [src for _, p, o, src in edges
              if p == "involvesObligation" and str(o).endswith("#Engineer_Intern_A_Candor_Duty")]
    assert candor == [extra] and not isinstance(candor[0], ae.LabelSource)
    assert misses == []


def test_applier_words_the_derivation_by_its_source(monkeypatch, tmp_path):
    ttl = tmp_path / "proethica-case-57.ttl"
    _graph().serialize(destination=str(ttl), format="turtle")
    row = SimpleNamespace(rdf_json_ld={
        "focus_id": "DP1", "obligation_uri": "case-57#Engineer_Intern_A_Material_Facts_Reporting_Duty",
        "role_label": INTERN, "role_uri": ""}, entity_label="DP1")
    monkeypatch.setattr(ae, "_rows", lambda case_id, etype:
                        [row] if etype == "canonical_decision_point" else [])
    first = ae.apply_analysis_record_edges(57, ttl)
    assert first["added"] == 2 and first["by_predicate"] == {"involvesObligation": 1, "decidedByAgent": 1}
    g = Graph()
    g.parse(str(ttl), format="turtle")
    dp = CASE["DP1"]
    assert (dp, ae.CASES.decidedByAgent, CASE["Agent_Engineer_Intern_A"]) in g
    by_label = CASE["analysis_edge_provenance_DP1_decidedByAgent_Agent_Engineer_Intern_A"]
    by_reference = CASE["analysis_edge_provenance_DP1_involvesObligation_"
                        "Engineer_Intern_A_Material_Facts_Reporting_Duty"]
    assert (by_label, RDF.type, PROV.Derivation) in g
    assert str(g.value(by_label, PROV.value)) == INTERN
    assert "exact rdfs:label of one committed individual" in str(g.value(by_label, RDFS.comment))
    assert "positional key" in str(g.value(by_reference, RDFS.comment))
    assert "exact rdfs:label" not in str(g.value(by_reference, RDFS.comment))
    # idempotent, and the acceptance check finds nothing missing or extra
    again = ae.apply_analysis_record_edges(57, ttl)
    assert again["added"] == 0 and again["present"] == 2
    gate = ae.check_analysis_record_edges(57, ttl)
    assert gate["missing"] == [] and gate["extra"] == []
