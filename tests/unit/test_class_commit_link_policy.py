"""Class-channel rules.

class_commit does not mint a shared class from a row linked at or above the
match-link threshold (for example PublicSafetyObligation, matched to
SafetyObligation at 0.95, or UnbuildableDesignState, matched to
ProjectFailureRiskState at 0.85). A class committed under a reference-sheet
IRI takes the sheet definition, not the case text. No commit writes a scope
note on a class: the alternates of a row are not committed, and a
re-discovery from another case adds its case record only. The accumulate path does
not append case context onto a class the extraction declined to match (such
as RegulatoryComplianceObligation), and a state class keeps one
state-archetype parent (RegulatoryViolationState could otherwise accumulate
four).

DB-free: the service is built with __new__ against a tmp ontologies dir, the
immutable-base map is planted empty, and the reference sheet is a tmp YAML.
"""
import types
import textwrap

import pytest
from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, URIRef, XSD
from rdflib.namespace import DCTERMS, SKOS

from app.services.commit.match_policy import (
    DEFAULT_MATCH_LINK_THRESHOLD, linked_existing_class, match_link_threshold,
)
from app.services.commit.ontserve_commit_service import OntServeCommitService
from app.services.extraction.entity_matcher import HIGH_BAND_MIN

INT = Namespace("http://proethica.org/ontology/intermediate#")
CORE = Namespace("http://proethica.org/ontology/core#")
PROV_NS = Namespace("http://proethica.org/provenance#")


def _svc(tmp_path, sheet=None):
    svc = OntServeCommitService.__new__(OntServeCommitService)
    svc.ontologies_dir = tmp_path
    svc._base_ontology_index._base_cat_cache = {}   # nothing reserved in the immutable base
    if sheet is None:
        svc._reference_sheet_definition = lambda local, label: None
    else:
        svc.reference_sheet_dir = str(sheet)
    return svc


def _entity(label, extraction_type='obligations', definition='Row definition.'):
    return types.SimpleNamespace(
        extraction_type=extraction_type, entity_type=extraction_type, entity_label=label,
        entity_definition=definition, iao_document_uri=None, iao_document_label=None,
        cited_by_role=None, available_to_role=None, extraction_model=None,
    )


def _match(matched_local, confidence, matches_existing=True):
    return {'matches_existing': matches_existing, 'matched_uri': str(INT[matched_local]),
            'matched_label': matched_local, 'confidence': confidence, 'reasoning': 'test'}


def _extended(tmp_path):
    g = Graph()
    g.parse(tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    return g


def test_default_link_threshold_is_the_auto_link_band(monkeypatch):
    monkeypatch.delenv('PROETHICA_MATCH_LINK_THRESHOLD', raising=False)
    assert DEFAULT_MATCH_LINK_THRESHOLD == HIGH_BAND_MIN == 0.85
    assert match_link_threshold() == 0.85
    assert match_link_threshold(0.7) == 0.7
    monkeypatch.setenv('PROETHICA_MATCH_LINK_THRESHOLD', '0.9')
    assert match_link_threshold() == 0.9
    assert linked_existing_class({'match_decision': _match('SafetyObligation', 0.95)}, 0.85) == 'SafetyObligation'
    assert linked_existing_class({'match_decision': _match('SafetyObligation', 0.75)}, 0.85) is None
    assert linked_existing_class({'match_decision': _match('SafetyObligation', 0.95, False)}, 0.85) is None
    assert linked_existing_class({}, 0.85) is None


def test_row_linked_at_or_above_threshold_is_not_minted(tmp_path):
    svc = _svc(tmp_path)
    rows = [(_entity('Public Safety Obligation'),
             {'properties': {'obligation_type': ['safety'], 'discoveredInCase': [8]},
              'match_decision': _match('SafetyObligation', 0.95)})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    assert result['count'] == 0 and result['linked_existing'] == 1
    assert (INT.PublicSafetyObligation, RDF.type, OWL.Class) not in _extended(tmp_path)


def test_link_honoring_cannot_follow_is_minted(tmp_path):
    """Honoring keeps the minted type when the matched local name is not URI-safe, so the
    class channel declares it instead of treating the match as reuse."""
    svc = _svc(tmp_path)
    md = {'matches_existing': True,
          'matched_uri': 'http://proethica.org/ontology/concepts#Conflict_of_Interest_Avoidance',
          'matched_label': 'Conflict of Interest Avoidance (Constraint)', 'confidence': 0.9,
          'reasoning': 'test'}
    rows = [(_entity('Conflict of Interest Avoidance Constraint', extraction_type='constraints'),
             {'properties': {'discoveredInCase': [144]}, 'match_decision': md})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    assert result['count'] == 1 and result['linked_existing'] == 0
    assert (INT.ConflictofInterestAvoidanceConstraint, RDF.type, OWL.Class) in _extended(tmp_path)


def test_row_below_threshold_is_minted(tmp_path):
    svc = _svc(tmp_path)
    rows = [(_entity('Public Safety Obligation'),
             {'properties': {'obligation_type': ['safety'], 'discoveredInCase': [8]},
              'match_decision': _match('SafetyObligation', 0.75)})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result['count'] == 1 and result['linked_existing'] == 0
    g = _extended(tmp_path)
    assert (INT.PublicSafetyObligation, RDF.type, OWL.Class) in g
    assert (INT.PublicSafetyObligation, RDFS.subClassOf, INT.SafetyObligation) in g


def test_threshold_is_configurable(tmp_path, monkeypatch):
    svc = _svc(tmp_path)
    svc.match_link_threshold = 0.7
    rows = [(_entity('Public Safety Obligation'),
             {'properties': {'obligation_type': ['safety']},
              'match_decision': _match('SafetyObligation', 0.75)})]
    assert svc._commit_classes_to_intermediate(rows)['count'] == 0

    svc2 = _svc(tmp_path)
    monkeypatch.setenv('PROETHICA_MATCH_LINK_THRESHOLD', '0.97')
    rows2 = [(_entity('Watershed Safety Obligation'),
              {'properties': {'obligation_type': ['safety']},
               'match_decision': _match('SafetyObligation', 0.95)})]
    assert svc2._commit_classes_to_intermediate(rows2)['count'] == 1


def test_self_match_rediscovery_still_accumulates(tmp_path):
    """A row matched to ITS OWN IRI is a re-discovery of the same class."""
    svc = _svc(tmp_path)
    g = Graph()
    g.add((INT.ProactiveDisclosureObligation, RDF.type, OWL.Class))
    g.add((INT.ProactiveDisclosureObligation, RDFS.subClassOf, INT.DisclosureObligation))
    g.add((INT.ProactiveDisclosureObligation, PROV_NS.discoveredInCase, Literal(3, datatype=XSD.integer)))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    rows = [(_entity('Proactive Disclosure Obligation'),
             {'properties': {'obligation_type': ['disclosure'], 'discoveredInCase': [8]},
              'match_decision': _match('ProactiveDisclosureObligation', 0.95)})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result['count'] == 0 and result['linked_existing'] == 0
    g2 = _extended(tmp_path)
    assert (INT.ProactiveDisclosureObligation, PROV_NS.discoveredInCase, Literal(8, datatype=XSD.integer)) in g2


def test_declined_match_does_not_accumulate_onto_the_existing_class(tmp_path):
    svc = _svc(tmp_path)
    g = Graph()
    g.add((INT.RegulatoryComplianceObligation, RDF.type, OWL.Class))
    g.add((INT.RegulatoryComplianceObligation, RDFS.subClassOf, INT.LegalObligation))
    g.add((INT.RegulatoryComplianceObligation, SKOS.definition, Literal('Procurement compliance duty.')))
    g.add((INT.RegulatoryComplianceObligation, PROV_NS.discoveredInCase, Literal(3, datatype=XSD.integer)))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    rows = [(_entity('Regulatory Compliance Obligation', definition='Environmental compliance in case 8.'),
             {'properties': {'obligation_type': ['legal'], 'discoveredInCase': [8]},
              'match_decision': _match('RegulatoryComplianceObligation', 0.6, matches_existing=False)})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result['count'] == 0 and result['declined_accumulations'] == 1
    g2 = _extended(tmp_path)
    assert (INT.RegulatoryComplianceObligation, PROV_NS.discoveredInCase, Literal(8, datatype=XSD.integer)) not in g2
    assert not list(g2.objects(INT.RegulatoryComplianceObligation, SKOS.scopeNote))


def test_one_archetype_parent_per_state_class(tmp_path):
    svc = _svc(tmp_path)
    g = Graph()
    g.add((INT.RegulatoryViolationState, RDF.type, OWL.Class))
    g.add((INT.RegulatoryViolationState, RDFS.subClassOf, INT.RegulatoryState))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    # Re-discovered under three other state archetypes: every incoming archetype is vetoed.
    rows = [(_entity('Regulatory Violation State', extraction_type='states'),
             {'properties': {'state_category': [cat], 'discoveredInCase': [8]}})
            for cat in ('competence', 'disclosure', 'epistemic')]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    g2 = _extended(tmp_path)
    assert set(g2.objects(INT.RegulatoryViolationState, RDFS.subClassOf)) == {INT.RegulatoryState}
    # The same archetype is admissible (already present), and a non-archetype parent passes the gate.
    assert svc._archetype_axis_conflict(str(INT.RegulatoryState), {INT.RegulatoryState}) is None
    assert svc._archetype_axis_conflict(str(INT.CompetenceState), {INT.RegulatoryState}) == str(INT.RegulatoryState)
    assert svc._archetype_axis_conflict(str(CORE.State), {INT.RegulatoryState}) is None
    assert svc._archetype_axis_conflict(str(INT.RiskState), set()) is None


def test_one_content_kind_and_one_source_parent_per_obligation_class(tmp_path):
    svc = _svc(tmp_path)
    g = Graph()
    g.add((INT.ObjectivityObligation, RDF.type, OWL.Class))
    g.add((INT.ObjectivityObligation, RDFS.subClassOf, INT.DisclosureObligation))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    # Re-discovered under three other content kinds and both sources of bindingness: the
    # content kinds are vetoed, and the first source of bindingness is admitted.
    rows = [(_entity('Objectivity Obligation', extraction_type='obligations'),
             {'properties': {'obligation_type': [cat], 'discoveredInCase': [8]}})
            for cat in ('safety', 'collegial', 'reporting', 'ethical', 'legal')]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    g2 = _extended(tmp_path)
    assert set(g2.objects(INT.ObjectivityObligation, RDFS.subClassOf)) == {
        INT.DisclosureObligation, INT.EthicalObligation}
    assert svc._archetype_axis_conflict(str(INT.SafetyObligation), {INT.DisclosureObligation}) \
        == str(INT.DisclosureObligation)
    assert svc._archetype_axis_conflict(str(INT.LegalObligation), {INT.DisclosureObligation}) is None
    assert svc._archetype_axis_conflict(str(INT.LegalObligation), {INT.EthicalObligation}) \
        == str(INT.EthicalObligation)
    assert svc._archetype_axis_conflict(str(CORE.Obligation), {INT.DisclosureObligation}) is None


def test_one_kind_per_principle_and_one_boundary_type_per_constraint(tmp_path):
    svc = _svc(tmp_path)
    g = Graph()
    g.add((INT.PrivacyPrinciple, RDF.type, OWL.Class))
    g.add((INT.PrivacyPrinciple, RDFS.subClassOf, INT.FundamentalEthicalPrinciple))
    g.add((INT.ReportingDutyLimitConstraint, RDF.type, OWL.Class))
    g.add((INT.ReportingDutyLimitConstraint, RDFS.subClassOf, INT.EthicalConstraint))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    rows = [(_entity('Privacy Principle', extraction_type='principles'),
             {'properties': {'principle_category': ['relational'], 'discoveredInCase': [8]}}),
            (_entity('Reporting Duty Limit Constraint', extraction_type='constraints'),
             {'properties': {'constraint_type': ['temporal'], 'discoveredInCase': [8]}})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    g2 = _extended(tmp_path)
    assert set(g2.objects(INT.PrivacyPrinciple, RDFS.subClassOf)) == {INT.FundamentalEthicalPrinciple}
    assert set(g2.objects(INT.ReportingDutyLimitConstraint, RDFS.subClassOf)) == {INT.EthicalConstraint}
    # One of the four relational archetypes per role class.
    assert svc._archetype_axis_conflict(str(INT.EmployerRelationshipRole), {INT.ProviderClientRole}) \
        == str(INT.ProviderClientRole)


def _role_base(tmp_path):
    base = Graph()
    for cls, parent in ((INT.ProfessionalRole, CORE.Role), (INT.ParticipantRole, CORE.Role),
                        (INT.RelationalRole, CORE.Role), (INT.EngineerRole, INT.ProfessionalRole),
                        (INT.PublicResponsibilityRole, INT.ProfessionalRole),
                        (INT.ProviderClientRole, INT.RelationalRole),
                        (INT.RegulatoryAuthorityRole, INT.ParticipantRole)):
        base.add((cls, RDF.type, OWL.Class))
        base.add((cls, RDFS.subClassOf, parent))
    base.add((INT.PublicResponsibilityRole, RDFS.subClassOf, INT.RelationalRole))
    base.serialize(destination=tmp_path / 'proethica-intermediate.ttl', format='turtle')


def test_role_class_keeps_one_side_of_the_occupational_disjointness(tmp_path):
    _role_base(tmp_path)
    svc = _svc(tmp_path)
    conflict = svc._occupational_axis_conflict
    # Across the ProfessionalRole/ParticipantRole disjointness (ExpertWitnessRole, AdvocacyRole).
    assert conflict(str(INT.ParticipantRole), {INT.ProfessionalRole}) == str(INT.ProfessionalRole)
    assert conflict(str(INT.PublicResponsibilityRole), {INT.ParticipantRole}) == str(INT.ParticipantRole)
    assert conflict(str(INT.RegulatoryAuthorityRole), {INT.EngineerRole}) == str(INT.EngineerRole)
    # A second occupational parent on the same side.
    assert conflict(str(INT.EngineerRole), {INT.ProfessionalRole}) == str(INT.ProfessionalRole)
    # Admissible: a professional-side relational archetype, an axis-neutral one, the same parent.
    assert conflict(str(INT.PublicResponsibilityRole), {INT.EngineerRole}) is None
    assert conflict(str(INT.ProviderClientRole), {INT.ParticipantRole}) is None
    assert conflict(str(INT.ProfessionalRole), {INT.ProfessionalRole}) is None
    assert conflict(str(INT.ParticipantRole), set()) is None
    # Through the commit path: a public-responsibility re-discovery of a participant-side class.
    g = Graph()
    g.add((INT.AdvocacyRole, RDF.type, OWL.Class))
    g.add((INT.AdvocacyRole, RDFS.subClassOf, INT.ParticipantRole))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    rows = [(_entity('Advocacy Role', extraction_type='roles'),
             {'properties': {'role_category': ['public_responsibility'], 'discoveredInCase': [8]}})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    assert set(_extended(tmp_path).objects(INT.AdvocacyRole, RDFS.subClassOf)) == {INT.ParticipantRole}


def test_bare_core_parent_is_not_added_beside_a_chain_to_it(tmp_path):
    svc = _svc(tmp_path)
    svc._base_ontology_index._base_cat_cache = {'ParticipantRole': 'Role'}
    g = Graph()
    g.add((INT.EthicsReviewBoardRole, RDF.type, OWL.Class))
    g.add((INT.EthicsReviewBoardRole, RDFS.subClassOf, INT.ParticipantRole))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    # No role_category and no occupational signal: the resolver falls back to core:Role.
    rows = [(_entity('Ethics Review Board Role', extraction_type='roles'),
             {'properties': {'discoveredInCase': [8]}})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    assert set(_extended(tmp_path).objects(INT.EthicsReviewBoardRole, RDFS.subClassOf)) \
        == {INT.ParticipantRole}


def test_curated_parents_are_not_reconciled(tmp_path):
    svc = _svc(tmp_path)
    g = Graph()
    g.add((INT.CorrectiveActionMonitoringObligation, RDF.type, OWL.Class))
    g.add((INT.CorrectiveActionMonitoringObligation, RDFS.subClassOf, INT.EthicalObligation))
    g.add((INT.CorrectiveActionMonitoringObligation, PROV_NS.parentsCurated,
           Literal('curated 2026-12-18')))
    g.serialize(destination=tmp_path / 'proethica-intermediate-extended.ttl', format='turtle')
    # The topic axis is empty, so without the marker 'safety' would be admitted.
    rows = [(_entity('Corrective Action Monitoring Obligation', extraction_type='obligations'),
             {'properties': {'obligation_type': ['safety'], 'discoveredInCase': [8]}})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    g2 = _extended(tmp_path)
    assert set(g2.objects(INT.CorrectiveActionMonitoringObligation, RDFS.subClassOf)) \
        == {INT.EthicalObligation}
    # The case context still accumulates.
    assert (INT.CorrectiveActionMonitoringObligation, PROV_NS.discoveredInCase,
            Literal(8, datatype=XSD.integer)) in g2


def _sheet(tmp_path):
    sheet = tmp_path / 'sheet'
    sheet.mkdir()
    (sheet / 'manifest.yaml').write_text('{}\n', encoding='utf-8')
    (sheet / 'state.yaml').write_text(textwrap.dedent('''\
        component: State
        canonical:
          - iri: UnbuildableDesignState
            label: Unbuildable Design State
            parent: RiskState
            definition: >-
              A condition in which a design cannot be constructed as specified,
              independent of which project exposed it.
            status: canonical
    '''), encoding='utf-8')
    return sheet


def test_reference_sheet_iri_takes_the_sheet_definition(tmp_path):
    svc = _svc(tmp_path, sheet=_sheet(tmp_path))
    rows = [(_entity('Unbuildable Design State', extraction_type='states',
                     definition='The case-8 design could not be built after the rainfall.'),
             {'properties': {'state_category': ['risk'], 'discoveredInCase': [8]},
              'definitions': [{'text': 'The case-8 design could not be built after the rainfall.',
                               'is_primary': True, 'source_section': 'facts'}]})]
    result = svc._commit_classes_to_intermediate(rows)
    assert result.get('error') is None, result
    assert result['count'] == 1
    g = _extended(tmp_path)
    cls = INT.UnbuildableDesignState
    sheet_text = ('A condition in which a design cannot be constructed as specified, '
                  'independent of which project exposed it.')
    assert str(g.value(cls, SKOS.definition)) == sheet_text
    assert str(g.value(cls, RDFS.comment)) == sheet_text
    # The case text of the row is not kept on the class as a scope note.
    assert not list(g.objects(cls, SKOS.scopeNote))


def test_class_outside_the_sheet_keeps_the_row_definition(tmp_path):
    svc = _svc(tmp_path, sheet=_sheet(tmp_path))
    rows = [(_entity('Novel Site Condition State', extraction_type='states',
                     definition='A site condition first seen in case 8.'),
             {'properties': {'state_category': ['risk']}})]
    assert svc._commit_classes_to_intermediate(rows)['count'] == 1
    g = _extended(tmp_path)
    assert str(g.value(INT.NovelSiteConditionState, SKOS.definition)) == 'A site condition first seen in case 8.'


def test_sheet_minted_class_with_an_alternate_definition_has_no_scope_note(tmp_path):
    svc = _svc(tmp_path, sheet=_sheet(tmp_path))
    rows = [(_entity('Unbuildable Design State', extraction_type='states',
                     definition='The case-8 design could not be built after the rainfall.'),
             {'properties': {'state_category': ['risk'], 'discoveredInCase': [8]},
              'definitions': [
                  {'text': 'The case-8 design could not be built after the rainfall.',
                   'is_primary': True, 'source_section': 'facts'},
                  {'text': 'A state in which a project faces a risk of failure.',
                   'is_primary': False, 'source_type': 'ontology',
                   'source_uri': str(INT.ProjectFailureRiskState),
                   'source_ontology': 'proethica-intermediate'},
              ]})]
    assert svc._commit_classes_to_intermediate(rows)['count'] == 1
    g = _extended(tmp_path)
    cls = INT.UnbuildableDesignState
    sheet_text = ('A condition in which a design cannot be constructed as specified, '
                  'independent of which project exposed it.')
    assert [str(o) for o in g.objects(cls, SKOS.definition)] == [sheet_text]
    assert [str(o) for o in g.objects(cls, RDFS.comment)] == [sheet_text]
    assert not list(g.objects(cls, SKOS.scopeNote))


def test_class_row_with_an_alternate_definition_has_no_scope_note(tmp_path):
    svc = _svc(tmp_path)
    primary = 'A site condition first seen in case 8.'
    alternate = 'A state in which a project faces a risk of failure.'
    rows = [(_entity('Novel Site Condition State', extraction_type='states', definition=primary),
             {'properties': {'state_category': ['risk'], 'discoveredInCase': [8]},
              'definitions': [
                  {'text': primary, 'is_primary': True, 'source_section': 'facts'},
                  {'text': alternate, 'is_primary': False, 'source_type': 'ontology',
                   'source_uri': str(INT.ProjectFailureRiskState),
                   'source_ontology': 'proethica-intermediate'},
                  {'text': 'A site condition the Board discussed.', 'is_primary': False,
                   'source_type': 'extraction', 'source_section': 'discussion'},
              ]})]
    assert svc._commit_classes_to_intermediate(rows)['count'] == 1
    g = _extended(tmp_path)
    cls = INT.NovelSiteConditionState
    assert [str(o) for o in g.objects(cls, SKOS.definition)] == [primary]
    assert [str(o) for o in g.objects(cls, RDFS.comment)] == [primary]
    assert not list(g.objects(cls, SKOS.scopeNote))
    assert not [o for o in g.objects(cls, None) if alternate in str(o)]


def test_rediscovery_from_another_case_adds_the_case_record_only(tmp_path):
    svc = _svc(tmp_path)
    first = [(_entity('Client Notification Obligation',
                      definition='The duty to notify the client of a quantified risk.'),
              {'properties': {'obligation_type': ['disclosure'], 'discoveredInCase': [3]},
               'definitions': [{'text': 'The duty to notify the client of a quantified risk.',
                                'is_primary': True, 'source_section': 'facts'}]})]
    assert svc._commit_classes_to_intermediate(first)['count'] == 1
    cls = INT.ClientNotificationObligation
    g1 = _extended(tmp_path)
    definition_before = set(g1.objects(cls, SKOS.definition))
    comment_before = set(g1.objects(cls, RDFS.comment))
    assert definition_before and comment_before

    second = [(_entity('Client Notification Obligation',
                       definition='In case 8, the duty to tell Client X about runoff.'),
               {'properties': {'obligation_type': ['disclosure'], 'discoveredInCase': [8]},
                'definitions': [
                    {'text': 'In case 8, the duty to tell Client X about runoff.',
                     'is_primary': True, 'source_section': 'facts'},
                    {'text': 'An obligation to disclose information.', 'is_primary': False,
                     'source_type': 'ontology', 'source_uri': str(INT.DisclosureObligation)},
                ]})]
    result = svc._commit_classes_to_intermediate(second)
    assert result.get('error') is None, result
    assert result['count'] == 0
    g2 = _extended(tmp_path)
    assert (cls, PROV_NS.discoveredInCase, Literal(3, datatype=XSD.integer)) in g2
    assert (cls, PROV_NS.discoveredInCase, Literal(8, datatype=XSD.integer)) in g2
    assert (cls, DCTERMS.source, URIRef('http://proethica.org/ontology/case/3')) in g2
    assert (cls, DCTERMS.source, URIRef('http://proethica.org/ontology/case/8')) in g2
    assert not list(g2.objects(cls, SKOS.scopeNote))
    assert set(g2.objects(cls, SKOS.definition)) == definition_before
    assert set(g2.objects(cls, RDFS.comment)) == comment_before
