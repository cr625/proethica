"""Multiple principle references from the working duty through the case graph."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from flask import Flask
from rdflib import Graph, RDF, URIRef

from app.models import temporary_rdf_storage
from app.models.extraction_prompt_template import ExtractionPromptTemplate
from app.services.extraction import rpo_edges as rpo
from app.services.extraction.extraction_graph import pydantic_to_rdf_data
from app.services.extraction.schemas import (
    CandidateObligationClass, ObligationIndividual, ObligationExtractionResult,
    to_structured_output_schema,
)


CASE_NS = "http://proethica.org/ontology/case/8#"
ROLE = f"{CASE_NS}Engineer_L_Design_Engineer"
OBL = f"{CASE_NS}Engineer_L_Disclosure_Duty"
P_FACTS = f"{CASE_NS}Transparency_Principle"
P_BOARD = f"{CASE_NS}Transparency_Principle_Discussion"
FACTS = "Engineer L agreed to disclose the test results."
DISCUSSION = "Engineer L must also explain the increased risk to the client."
SECTIONS = [("facts", FACTS), ("discussion", DISCUSSION)]
PROMPTS = Path(__file__).resolve().parents[2] / "app/utils/prompts"

_TTL = """
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix proeth: <http://proethica.org/ontology/intermediate#> .
@prefix proeth-core: <http://proethica.org/ontology/core#> .
@prefix case: <http://proethica.org/ontology/case/8#> .

case:Engineer_L_Design_Engineer a proeth-core:Role .
case:Engineer_L_Disclosure_Duty a owl:NamedIndividual, proeth-core:Obligation ;
    rdfs:label "Engineer L Disclosure Duty" ;
    proeth:obligationStatement "Disclose the increased risk." .
case:Transparency_Principle a owl:NamedIndividual, proeth-core:Principle, proeth:TransparencyPrinciple ;
    rdfs:label "Transparency" ;
    proeth-core:invokedBy case:Agent_Engineer_L .
case:Transparency_Principle_Discussion a owl:NamedIndividual, proeth-core:Principle,
        proeth:TransparencyPrinciple ;
    rdfs:label "Transparency toward the client" ;
    proeth-core:invokedBy case:Agent_NSPE_Board .
case:Agent_Engineer_L rdfs:label "Engineer L" .
case:Agent_NSPE_Board rdfs:label "NSPE Board of Ethical Review" .
"""


@pytest.fixture
def graph():
    return Graph().parse(data=_TTL, format="turtle")


@pytest.fixture
def rows(monkeypatch):
    table = MagicMock()
    monkeypatch.setattr(temporary_rdf_storage, "TemporaryRDFStorage", table)
    records = []
    table.query.filter_by.return_value.all.return_value = records
    template = ExtractionPromptTemplate(
        template_text=(PROMPTS / "rpo_edges.md").read_text(),
        system_prompt=(PROMPTS / "rpo_edges_system.md").read_text(),
    )
    monkeypatch.setattr(rpo, "_load_rpo_template", lambda: template)
    with Flask(__name__).app_context():
        yield records


@pytest.mark.parametrize("value,expected", [
    (None, []), ("  ", []), ("Transparency", ["Transparency"]),
    (["First", "  ", None, "First", "Second"], ["First", "Second"]),
])
def test_legacy_and_current_inputs(value, expected):
    candidate = CandidateObligationClass(
        label="A", definition="A duty", derived_from_principle=value)
    duty = ObligationIndividual(derivedFromPrinciple=value)
    assert candidate.derived_from_principle == duty.derived_from_principle == expected


def test_schema_and_prompt_agree_on_arrays():
    schema = to_structured_output_schema(ObligationExtractionResult)
    metadata = json.loads((PROMPTS / "obligations_meta.json").read_text())
    for key, model in [("new_obligation_classes", "CandidateObligationClass"),
                       ("obligation_individuals", "ObligationIndividual")]:
        assert metadata["output_schema"][key]["fields"]["derived_from_principle"]["type"] == "array"
        field = schema["$defs"][model]["properties"]["derived_from_principle"]
        assert field["type"] == "array" and field["items"]["type"] == "string"


def _row(values, iri=OBL, key="derivedFromPrinciple"):
    return SimpleNamespace(entity_label="Engineer L Disclosure Duty", entity_uri=iri,
                           rdf_json_ld={"properties": {key: values}})


def test_storage_to_prompt_is_order_independent(graph, rows):
    labels = ["Transparency toward the client", "Transparency"]
    prompts = []
    for values in (labels, labels[::-1]):
        duty = ObligationIndividual(identifier="Engineer L Disclosure Duty",
                                    derived_from_principle=values)
        data = pydantic_to_rdf_data([], [duty], "obligations", 8)
        record, = data["new_individuals"]
        assert record["properties"]["derivedFromPrinciple"] == values
        rows[:] = [SimpleNamespace(entity_label=record["label"], entity_uri=record["uri"],
                                   rdf_json_ld=record),
                   _row("Transparency", key="derived_from_principle"),
                   _row("Another duty", iri=CASE_NS + "Other")]
        roles, principles, duties = rpo.gather(graph, 8)
        assert [h.iri for h in duties[0].principle_hints] == [P_FACTS, P_BOARD]
        prompts.append(rpo.build_prompt(roles, principles, duties, 8, case_sections=SECTIONS))
    assert prompts[0] == prompts[1]
    assert FACTS in prompts[0] and DISCUSSION in prompts[0]
    assert prompts[0].count("Principle candidate:") == 2
    assert prompts[0].count(f"<{P_FACTS}>") == prompts[0].count(f"<{P_BOARD}>") == 2


def test_ambiguous_class_and_unknown_hint_cannot_displace_exact_matches(graph, rows):
    rows.extend([_row(["Transparency Principle", "Unknown", P_FACTS], iri=None),
                 _row("Transparency toward the client", key="derived_from_principle")])
    _, principles, duties = rpo.gather(graph, 8)
    hints = {h.label: h for h in duties[0].principle_hints}
    assert hints["Transparency Principle"].resolution == "ambiguous"
    assert hints["Transparency Principle"].iri is None
    assert hints["Unknown"].resolution == "unresolved"
    assert hints[P_FACTS].iri == P_FACTS
    assert hints["Transparency toward the client"].iri == P_BOARD
    assert rpo.resolve_principle_hint("Transparency Principle", principles[:1]) == (None, "class only")
    assert rpo.resolve_principle_hint("http://elsewhere/Transparency", principles)[0] is None


def test_label_only_fallback_requires_one_duty(graph, rows):
    other = URIRef(CASE_NS + "Other")
    graph.add((other, RDF.type, rpo.PROETH_CORE.Obligation))
    graph.add((other, rpo.RDFS.label, graph.value(URIRef(OBL), rpo.RDFS.label)))
    rows.extend([_row("Transparency", iri=None), _row(P_BOARD)])
    _, _, duties = rpo.gather(graph, 8)
    assert {d.iri: [h.iri for h in d.principle_hints] for d in duties} == {OBL: [P_BOARD], str(other): []}


def _edge(predicate, subject, target, quote):
    return dict(predicate=predicate, subject_iri=subject, object_iri=target, source_text=quote)


def test_distinct_applications_survive_with_their_own_evidence(graph, rows):
    rows.append(_row("Transparency"))
    valid = [_edge(pred, subj, target, quote)
             for pred, subj in [("derivedFromPrinciple", OBL), ("adheresToPrinciple", ROLE)]
             for target, quote in [(P_FACTS, FACTS), (P_BOARD, DISCUSSION)]]
    bad = _edge("derivedFromPrinciple", OBL, P_BOARD, "A passage invented by the extractor.")
    extractor = rpo.RPOEdgeExtractor(llm_client=MagicMock(), model="test")
    inputs = rpo.gather(graph, 8)
    for proposals in (valid, valid[::-1]):
        extractor._stream_llm = MagicMock(return_value=json.dumps({"edges": [bad, *proposals, *valid]}))
        result = extractor.extract(8, *inputs, case_sections=SECTIONS)
        assert [{k: e[k] for k in bad} for e in result] == proposals
    assert rpo.add_edges_to_graph(graph, result, 8) == 4
    assert rpo.add_edges_to_graph(graph, result, 8) == 0
    nodes = list(graph.subjects(RDF.type, rpo.PROV.Derivation))
    assert len(nodes) == 4
    for node in nodes:
        targets = set(graph.objects(node, rpo.PROV.wasDerivedFrom))
        assert str(graph.value(node, rpo.PROV.value)) == (FACTS if URIRef(P_FACTS) in targets else DISCUSSION)


def test_hints_and_unverified_quotes_never_create_links(graph, rows):
    rows.append(_row([P_FACTS, P_BOARD]))
    extractor = rpo.RPOEdgeExtractor(llm_client=MagicMock(), model="test")
    invented = "Only a generated description says this."
    proposals = [_edge("derivedFromPrinciple", OBL, P_FACTS, quote)
                 for quote in ("", None, "Engineer L", invented, FACTS + " " + DISCUSSION)]
    extractor._stream_llm = MagicMock(return_value=json.dumps({"edges": proposals}))
    inputs = rpo.gather(graph, 8)
    assert extractor.extract(8, *inputs, case_sections=[]) == []
    extractor._stream_llm.assert_not_called()
    assert extractor.extract(8, *inputs, case_sections=SECTIONS + [("question", invented)]) == []
    assert invented not in extractor._stream_llm.call_args.args[0]


def test_same_quote_for_different_targets_gets_review_without_deletion(graph, rows, caplog):
    proposals = [_edge("derivedFromPrinciple", OBL, target, FACTS) for target in (P_FACTS, P_BOARD)]
    extractor = rpo.RPOEdgeExtractor(llm_client=MagicMock(), model="test")
    extractor._stream_llm = MagicMock(return_value=json.dumps({"edges": proposals}))
    result = extractor.extract(8, *rpo.gather(graph, 8), case_sections=SECTIONS)
    assert {e["object_iri"] for e in result} == {P_FACTS, P_BOARD}
    assert "review derivedFromPrinciple" in caplog.text


def test_all_applications_reach_prompt_even_after_a_long_description(graph):
    from rdflib import Literal
    for text in ("A" * 250, "Second application"):
        graph.add((URIRef(P_FACTS), rpo.PROETH.appliedTo, Literal(text)))
    _, principles, _ = rpo.gather(graph)
    assert "Second application" in rpo._fmt(principles)


def test_old_template_cannot_silently_omit_the_opinion(graph, rows, monkeypatch):
    old = ExtractionPromptTemplate(template_text="Only the entities: {{ obligations_block }}")
    monkeypatch.setattr(rpo, "_load_rpo_template", lambda: old)
    extractor = rpo.RPOEdgeExtractor(llm_client=MagicMock(), model="test")
    extractor._stream_llm = MagicMock()
    with pytest.raises(RuntimeError, match="omitted the opinion"):
        extractor.extract(8, *rpo.gather(graph, 8), case_sections=SECTIONS)
    extractor._stream_llm.assert_not_called()


def test_editor_preview_includes_source_and_multiple_candidates():
    from app.services.extraction.shared_prompt_samples import shared_prompt_sample
    from app.utils.seed_rpo_edges_prompt import prompt_files

    meta, body, system = prompt_files()
    sample = shared_prompt_sample("rpo_edges")
    assert set(sample) == set(meta["variable_builders"])
    template = ExtractionPromptTemplate(template_text=body, system_prompt=system)
    preview = template.render(**sample)
    assert sample["case_text_block"] in preview
    assert preview.count("Principle candidate:") == 2
    assert "derivedFromPrinciple" in template.render_system(**sample)
