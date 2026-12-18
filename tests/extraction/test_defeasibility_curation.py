"""Curated defeasibility layers (defeasibility_curation).

A curated layer is replayed instead of a model call: the payload checks hold
the layer invariants, the replay writes the added individuals and the reviewed
edges with Board-text provenance, a name that no longer resolves writes
nothing, and apply_defeasibility_edges never reaches the extractor while the
active record is curated.

DB-free: graphs are built in the tests and the record lookup is stubbed.
"""
import copy

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, SKOS

from app.services.extraction import defeasibility_curation as cur
from app.services.extraction.defeasibility_edges import DefeasibilityEdgeExtractor
from app.services.extraction.defeasibility_pipeline import (
    PROETH, PROETH_CORE, add_edges_to_graph, apply_defeasibility_edges, derivation_iri,
    extraction_record_iri, layer_derivations,
)
from app.services.extraction.schemas import DefeasibilityEdge

NS = "http://proethica.org/ontology/case/86#"
REPORT = "Engineer_A_Report_Duty"
CLIENT = "Engineer_A_Client_Notification_Duty"
FILL = "Unpermitted_Wetland_Fill_Violation"
AGENT = "Agent_Engineer_A"
NEW_DUTY = "Engineer_A_Faithful_Agent_Duty_to_Client"
NEW_STATE = "Client_Remediation_Failure"
QUOTE = "the engineer has an obligation to report the violation to the appropriate authorities"


def _payload(edges=None, new=None):
    return {
        "schema": cur.SCHEMA,
        "review": "test-review",
        "basis": "Settled against the Board text in a test.",
        "edges": edges if edges is not None else [
            {"predicate": "competesWith", "subject": REPORT, "object": NEW_DUTY,
             "section": "discussion", "quote": QUOTE},
            {"predicate": "prevailsOver", "subject": REPORT, "object": NEW_DUTY,
             "section": "discussion", "quote": QUOTE},
            {"predicate": "defeasibleUnder", "subject": NEW_DUTY, "object": NEW_STATE,
             "section": "conclusions", "quote": "the client failed to remedy the violation"},
        ],
        "new_individuals": new if new is not None else [
            {"local_name": NEW_DUTY, "category": "Obligation",
             "label": "Engineer A Faithful Agent Duty to Client",
             "types": ["FaithfulAgentObligation"],
             "statement": "Engineer A must act for the client as a faithful agent.",
             "case_context": "Engineer A is retained by the client.",
             "temporal_scope": "Throughout the engagement.",
             "compliance_status": "unmet",
             "obligated_party": AGENT,
             "board_quotes": [{"section": "discussion", "quote": "faithful agent or trustee"}]},
            {"local_name": NEW_STATE, "category": "State",
             "label": "Client Remediation Failure",
             "types": ["CorrectiveActionRefusalState"],
             "definition": "The client has not remedied the violation after notice.",
             "activates": [REPORT],
             "board_quotes": [{"section": "conclusions", "quote": "the client failed to act"}]},
        ],
    }


def _graph():
    g = Graph()
    for local, label in ((REPORT, "Engineer A Report Duty"),
                         (CLIENT, "Engineer A Client Notification Duty")):
        g.add((URIRef(NS + local), RDF.type, PROETH_CORE.Obligation))
        g.add((URIRef(NS + local), RDFS.label, Literal(label)))
        g.add((URIRef(NS + local), PROV.wasGeneratedBy, Literal("ProEthica Case 86 Extraction")))
    g.add((URIRef(NS + FILL), RDF.type, PROETH_CORE.State))
    g.add((URIRef(NS + AGENT), RDF.type, PROETH_CORE.Agent))
    # A layer from an earlier model record.
    old = [DefeasibilityEdge(predicate=p, subject_iri=NS + s, object_iri=NS + o,
                             source_field="casecontext", source_text="old", confidence=0.8)
           for p, s, o in (("competesWith", CLIENT, REPORT), ("competesWith", REPORT, CLIENT),
                           ("defeasibleUnder", CLIENT, FILL))]
    add_edges_to_graph(g, old, 86, record_iri=extraction_record_iri(10296))
    return g


def _ttl(tmp_path, g=None):
    path = tmp_path / "proethica-case-86.ttl"
    (g or _graph()).serialize(destination=str(path), format="turtle")
    return path


class _NoModel:
    """An extractor that fails the test if the applier calls it."""

    def extract(self, **_kw):
        raise AssertionError("the extractor was called for a curated case")

    def _resolve_model(self):
        return "none"


# --- payload checks ---------------------------------------------------------

def test_valid_payload_passes():
    assert cur.validate_payload(_payload())["review"] == "test-review"


@pytest.mark.parametrize("mutate, message", [
    (lambda p: p["edges"].pop(0), "has no competesWith entry"),
    (lambda p: p["edges"].append({"predicate": "defeasibleUnder", "subject": REPORT,
                                  "object": FILL, "section": "discussion", "quote": QUOTE}),
     "does not yield"),
    (lambda p: p["edges"].append({"predicate": "prevailsOver", "subject": NEW_DUTY,
                                  "object": REPORT, "section": "discussion", "quote": QUOTE}),
     "each prevail over the other"),
    (lambda p: p["edges"][0].update(section="references"), "is not a Board section"),
    (lambda p: p["edges"][0].update(object=REPORT), "itself"),
    (lambda p: p["new_individuals"][0].pop("obligated_party"), "obligated_party is missing"),
    (lambda p: p["new_individuals"][1].update(board_quotes=[]), "board_quotes are missing"),
    (lambda p: p.update(schema="other"), "schema"),
])
def test_payload_problems_are_reported(mutate, message):
    payload = _payload()
    mutate(payload)
    with pytest.raises(cur.CuratedPayloadError, match=message):
        cur.validate_payload(payload)


def test_a_prevailsover_cycle_is_rejected():
    a, b, c = (f"{REPORT}_{i}" for i in range(3))
    edges = []
    for s, o in ((a, b), (b, c), (c, a)):
        edges.append({"predicate": "competesWith", "subject": s, "object": o,
                      "section": "discussion", "quote": QUOTE})
        edges.append({"predicate": "prevailsOver", "subject": s, "object": o,
                      "section": "discussion", "quote": QUOTE})
    with pytest.raises(cur.CuratedPayloadError, match="cycle"):
        cur.validate_payload(_payload(edges=edges, new=[]))


# --- replay -----------------------------------------------------------------

def test_replay_writes_added_individuals_and_board_text_edges(tmp_path):
    ttl = _ttl(tmp_path)
    g = Graph()
    g.parse(str(ttl), format="turtle")
    res = cur.replay_curated_layer(g, 86, ttl, cur.CuratedRecord(20001, _payload()))

    assert res["status"] == "curated"
    assert res["edges_emitted"] == 4 and res["new_individuals"] == 2
    assert res["prior_layer_removed"] == {"triples_removed": 3, "derivations_removed": 3}
    assert res["post_counts"] == {"competesWith": 2, "prevailsOver": 1, "defeasibleUnder": 1}

    g = Graph()
    g.parse(str(ttl), format="turtle")
    duty, state = URIRef(NS + NEW_DUTY), URIRef(NS + NEW_STATE)
    assert {(duty, RDF.type, PROETH_CORE.Obligation), (duty, RDF.type, OWL.NamedIndividual),
            (duty, RDF.type, PROETH.FaithfulAgentObligation),
            (duty, PROETH_CORE.obligatedParty, URIRef(NS + AGENT)),
            (state, RDF.type, PROETH_CORE.State),
            (state, PROETH_CORE.activatesObligation, URIRef(NS + REPORT))} <= set(g)
    # Type classes are declared the way the commit declares them.
    assert (PROETH.CorrectiveActionRefusalState, RDFS.subClassOf, PROETH_CORE.State) in g
    assert g.value(duty, SKOS.definition) == Literal("Engineer A must act for the client as a faithful agent.")
    assert (duty, PROV.wasGeneratedBy, extraction_record_iri(20001)) in g
    # The old layer is gone; every derivation names the curated record.
    assert (URIRef(NS + CLIENT), PROETH_CORE.competesWith, URIRef(NS + REPORT)) not in g
    nodes = layer_derivations(g, 86)
    assert len(nodes) == 4
    for node in nodes:
        assert set(g.objects(node, PROV.wasGeneratedBy)) == {extraction_record_iri(20001)}
    edge = DefeasibilityEdge(predicate="defeasibleUnder", subject_iri=NS + NEW_DUTY,
                             object_iri=NS + NEW_STATE, source_field="boardtext",
                             source_text="x")
    node = derivation_iri(86, edge)
    assert str(g.value(node, RDFS.comment)) == \
        "source_field=boardtext; confidence=1.0; section=conclusions"
    assert g.value(node, PROV.value) == Literal("the client failed to remedy the violation")


def test_replaying_twice_leaves_the_same_graph(tmp_path):
    ttl = _ttl(tmp_path)
    record = cur.CuratedRecord(20001, _payload())
    g = Graph()
    g.parse(str(ttl), format="turtle")
    cur.replay_curated_layer(g, 86, ttl, record)
    first = Graph()
    first.parse(str(ttl), format="turtle")
    second = Graph()
    second.parse(str(ttl), format="turtle")
    res = cur.replay_curated_layer(second, 86, ttl, record)
    assert res["status"] == "curated"
    strip = lambda gr: {t for t in gr if t[1] != PROV.generatedAtTime}  # noqa: E731
    assert strip(first) == strip(second)


def test_an_unresolved_name_writes_nothing(tmp_path):
    ttl = _ttl(tmp_path)
    before = ttl.read_text(encoding="utf-8")
    payload = _payload()
    payload["edges"][2]["object"] = "Renamed_State"
    g = Graph()
    g.parse(str(ttl), format="turtle")
    res = cur.replay_curated_layer(g, 86, ttl, cur.CuratedRecord(20001, payload))
    assert res["status"] == "curated_unresolved"
    assert res["unresolved"] == ["Renamed_State: not a State of the case"]
    assert ttl.read_text(encoding="utf-8") == before


def test_an_added_name_may_not_take_over_an_extracted_individual(tmp_path):
    payload = _payload()
    payload["new_individuals"][0]["local_name"] = CLIENT
    for e in payload["edges"]:
        for side in ("subject", "object"):
            if e[side] == NEW_DUTY:
                e[side] = CLIENT
    g = _graph()
    res = cur.replay_curated_layer(g, 86, _ttl(tmp_path), cur.CuratedRecord(1, payload),
                                   write_back=False)
    assert res["status"] == "curated_unresolved"
    assert any("an extracted individual already has this name" in m for m in res["unresolved"])


def test_an_empty_curated_layer_strips_the_trio(tmp_path):
    ttl = _ttl(tmp_path)
    g = Graph()
    g.parse(str(ttl), format="turtle")
    res = cur.replay_curated_layer(g, 86, ttl, cur.CuratedRecord(7, _payload(edges=[], new=[])))
    assert res["status"] == "curated"
    assert res["post_counts"] == {"competesWith": 0, "prevailsOver": 0, "defeasibleUnder": 0}
    g = Graph()
    g.parse(str(ttl), format="turtle")
    assert layer_derivations(g, 86) == []


def test_remove_curated_individuals_keeps_extracted_ones(tmp_path):
    ttl = _ttl(tmp_path)
    g = Graph()
    g.parse(str(ttl), format="turtle")
    payload = _payload()
    cur.replay_curated_layer(g, 86, ttl, cur.CuratedRecord(3, payload), write_back=False)
    assert cur.remove_curated_individuals(g, 86, payload) == 2
    assert (URIRef(NS + NEW_DUTY), None, None) not in g
    assert (None, None, URIRef(NS + NEW_STATE)) not in g
    assert (URIRef(NS + REPORT), RDF.type, PROETH_CORE.Obligation) in g


# --- the applier --------------------------------------------------------------

def test_applier_replays_a_curated_record_without_the_extractor(tmp_path, monkeypatch):
    ttl = _ttl(tmp_path)
    monkeypatch.setattr(cur, "active_curated_record",
                        lambda case_id: cur.CuratedRecord(20001, _payload()))
    res = apply_defeasibility_edges(86, ttl, extractor=_NoModel())
    assert res["status"] == "curated" and res["extraction_record_id"] == 20001


def test_applier_writes_nothing_when_the_record_check_fails(tmp_path, monkeypatch):
    ttl = _ttl(tmp_path)
    before = ttl.read_text(encoding="utf-8")

    def _fail(case_id):
        raise cur.CuratedCheckFailed("database unavailable")

    monkeypatch.setattr(cur, "active_curated_record", _fail)
    res = apply_defeasibility_edges(86, ttl, extractor=_NoModel())
    assert res["status"] == "curated_check_failed"
    assert ttl.read_text(encoding="utf-8") == before


def test_override_runs_the_extractor(tmp_path, monkeypatch):
    ttl = _ttl(tmp_path)
    monkeypatch.setattr(cur, "active_curated_record",
                        lambda case_id: cur.CuratedRecord(20001, _payload()))
    monkeypatch.setattr("app.services.extraction.defeasibility_pipeline._persist_extraction_record",
                        lambda *a, **k: 20002)

    class _Model:
        last_raw_response = ""

        def extract(self, **_kw):
            return []

        def _resolve_model(self):
            return "stub"

    res = apply_defeasibility_edges(86, ttl, extractor=_Model(), respect_curated=False)
    assert res["status"] == "no_edges" and res["extraction_record_id"] == 20002


def test_outside_an_app_context_no_record_is_curated():
    assert cur.active_curated_record(86) is None


def test_model_edges_claiming_board_text_are_discarded():
    edges = [DefeasibilityEdge(predicate="competesWith", subject_iri=NS + REPORT,
                               object_iri=NS + CLIENT, source_field=field, source_text="q")
             for field in ("boardtext", "casecontext")]
    kept = DefeasibilityEdgeExtractor._drop_reserved_source_fields(copy.copy(edges), 86)
    assert [e.source_field for e in kept] == ["casecontext"]
