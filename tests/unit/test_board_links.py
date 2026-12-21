"""A reviewed sentence selects an individual in this case or the case page."""
from hashlib import sha256

import pytest
from rdflib import Graph, Literal, Namespace, RDF, RDFS
from rdflib.namespace import OWL

from app.services.entity import board_links

NS = Namespace("http://proethica.org/ontology/case/9#")


@pytest.fixture
def case(monkeypatch):
    graph = Graph()
    graph.add((NS.ResolutionPattern_1, board_links.RESOLVES, NS.Conclusion_1))
    for node, label in [(NS.Testimony, "Testimony"), (NS.Care, "Care"), (NS.Conclusion_1, "Answer")]:
        graph.add((node, RDF.type, OWL.NamedIndividual))
        graph.add((node, RDFS.label, Literal(label)))
    graph.add((NS.Care, RDF.type, board_links.PRINCIPLE))
    facts = {"A testified.": {"fragment": "Testimony", "label": "Testimony", "anchor": "fact-" + "a"*16},
             "A agreed.": {"fragment": "Testimony", "label": "Testimony", "anchor": "fact-" + "b"*16}}
    record = dict(resolution="ResolutionPattern_1", facts=facts,
                  basis=sha256(b"Answer\nAnalysis").hexdigest())
    monkeypatch.setattr(board_links, "load_case_graph", lambda case_id: graph)
    monkeypatch.setattr(board_links, "_review", lambda case_id: {"Conclusion_1": record})
    res = dict(resolution_narrative="Analysis", determinative_facts=list(reversed(facts)),
               determinative_principles=["Care"])
    item = dict(conclusion_type="board", label="Conclusion_1", text="Answer", resolution=res)
    return graph, item


def groups(item):
    return board_links.board_links(9, dict(board_questions=[dict(linked_conclusions=[item])]))


def test_exact_text_selects_the_right_passage_regardless_of_order(case):
    graph, item = case
    other = Namespace("http://proethica.org/ontology/case/10#")
    graph.add((other.Other, RDF.type, board_links.PRINCIPLE))
    graph.add((other.Other, RDFS.label, Literal("Care")))
    facts, principles = groups(item)
    assert [l["path"] for l in facts["links"]] == [
        "/entity/proethica-case-9/Testimony?view=case#fact-" + letter*16 for letter in "ba"
    ]
    assert principles["links"][0]["path"] == "/entity/proethica-case-9/Care?view=case"


def test_stale_analysis_ambiguous_principle_and_generated_question(case):
    graph, item = case
    item["resolution"]["resolution_narrative"] = "Changed"
    graph.add((NS.Second, RDF.type, board_links.PRINCIPLE))
    graph.add((NS.Second, RDFS.label, Literal("Care")))
    for group in groups(item):
        assert all(l["path"] == "/ontology/proethica-case-9#conclusion-Conclusion_1" for l in group["links"])
    assert groups(dict(item, conclusion_type="analytical")) == []


def test_missing_target_and_changed_sentence_keep_visible_text(case):
    graph, item = case
    graph.remove((NS.Testimony, RDF.type, OWL.NamedIndividual))
    item["resolution"]["determinative_facts"][0] = "A; B."
    facts = groups(item)[0]
    assert [link["text"] for link in facts["links"]] == ["A; B.", "A testified."]
    assert all(link["case_link"] for link in facts["links"])
