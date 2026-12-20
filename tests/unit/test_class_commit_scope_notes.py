"""The class commit adds no scope note to the extended ontology.

A class carries its definition and no scope note. The rule is held where the
extended ontology is saved, so it does not depend on the step that would add a
note. A note the file held before the commit is not touched.
"""
import types

from rdflib import Graph, Literal, Namespace, OWL, RDF
from rdflib.namespace import SKOS

from app.services.commit.ontserve_commit_service import OntServeCommitService

INT = Namespace("http://proethica.org/ontology/intermediate#")


def _svc(tmp_path):
    svc = OntServeCommitService.__new__(OntServeCommitService)
    svc.ontologies_dir = tmp_path
    svc._base_ontology_index._base_cat_cache = {}   # nothing reserved in the immutable base
    svc._reference_sheet_definition = lambda local, label: None
    return svc


def _entity(label, definition, extraction_type='obligations'):
    return types.SimpleNamespace(
        extraction_type=extraction_type, entity_type=extraction_type, entity_label=label,
        entity_definition=definition, iao_document_uri=None, iao_document_label=None,
        cited_by_role=None, available_to_role=None, extraction_model=None)


def _row(label, definition, case_id):
    return (_entity(label, definition),
            {'properties': {'obligation_type': ['disclosure'], 'discoveredInCase': [case_id]},
             'definitions': [{'text': definition, 'is_primary': True, 'source_section': 'facts'}]})


def _extended(tmp_path):
    g = Graph()
    g.parse(tmp_path / "proethica-intermediate-extended.ttl", format='turtle')
    return g


def test_withhold_removes_only_the_notes_added_since_the_graph_was_read():
    g = Graph()
    kept = (INT.KeptObligation, SKOS.scopeNote, Literal("A note the file held."))
    g.add(kept)
    on_load = set(g.triples((None, SKOS.scopeNote, None)))
    g.add((INT.KeptObligation, SKOS.scopeNote, Literal("[Case 9] The wording of one case.")))
    g.add((INT.OtherObligation, SKOS.scopeNote, Literal("[Case 9] Another.")))
    assert OntServeCommitService._withhold_added_scope_notes(g, on_load) == 2
    assert set(g.triples((None, SKOS.scopeNote, None))) == {kept}
    assert OntServeCommitService._withhold_added_scope_notes(g, on_load) == 0


def test_a_step_that_adds_a_scope_note_cannot_save_it(tmp_path, monkeypatch):
    """Whatever a step of the commit adds, the saved file gains no scope note."""
    svc = _svc(tmp_path)
    assert svc._commit_classes_to_intermediate(
        [_row('Client Notification Obligation', 'The duty to notify the client of a risk.', 3)])['count'] == 1
    cls = INT.ClientNotificationObligation
    assert (cls, RDF.type, OWL.Class) in _extended(tmp_path)

    original = OntServeCommitService._accumulate_class_context
    noted = []

    def noisy(self, g, class_uri, *args, **kwargs):
        g.add((class_uri, SKOS.scopeNote, Literal("[Case 8] The wording of case 8.")))
        noted.append(class_uri)
        return original(self, g, class_uri, *args, **kwargs)

    monkeypatch.setattr(OntServeCommitService, '_accumulate_class_context', noisy)
    svc._commit_classes_to_intermediate(
        [_row('Client Notification Obligation', 'The duty to tell the client of case 8.', 8)])
    assert noted == [cls]
    assert not list(_extended(tmp_path).triples((None, SKOS.scopeNote, None)))


def test_a_note_the_file_held_before_the_commit_stays(tmp_path):
    svc = _svc(tmp_path)
    assert svc._commit_classes_to_intermediate(
        [_row('Client Notification Obligation', 'The duty to notify the client of a risk.', 3)])['count'] == 1
    path = tmp_path / "proethica-intermediate-extended.ttl"
    g = _extended(tmp_path)
    held = (INT.ClientNotificationObligation, SKOS.scopeNote, Literal("A note set by a curator."))
    g.add(held)
    g.serialize(destination=path, format='turtle')
    svc._commit_classes_to_intermediate(
        [_row('Peer Review Cooperation Obligation', 'The duty to cooperate with a peer review.', 5)])
    assert set(_extended(tmp_path).triples((None, SKOS.scopeNote, None))) == {held}
