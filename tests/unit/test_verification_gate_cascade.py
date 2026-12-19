"""Verification gate and publish guard rules.

When the gate drops a class row as over-reach (for example
ProactiveRiskDisclosureObligation, 4 of 5 votes), each duty individual typed to
it is judged by the same panel on its own statement: 4 of 5 votes drop it, a
lower majority flags it, otherwise it is kept, and the commit task types a kept
individual of a class no shared ontology tier establishes to the parent recorded
on the class row. The search for these individuals follows every class reference
a row carries (properties.*Class, rdf_json_ld.types, the matched class). The
commit refuses to publish an individual whose type class is an unpublished class
row, and the writer never redeclares such a class. Rows the matcher linked at 0.9
and above with quotes already verbatim are left unjudged by the grounding pass
(re-judging them would be the largest model cost of the commit).

DB-free: the model calls are patched, the service is built with __new__ or the
shared stub, rows are SimpleNamespace stand-ins.
"""
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

from rdflib import Graph, Namespace, OWL, RDF, URIRef

from app.services.commit.ontserve_commit_service import OntServeCommitService
from app.services.commit.publish_guard import (
    class_row_keys, individual_type_locals, normalize_class_key,
    partition_by_unpublished_type, unpublished_class_keys,
)
from app.services.extraction.extraction_verifier import OverreachVerdict
from app.services.extraction.verification_gate import (
    LINKED_SKIP_CONFIDENCE, GateResult, class_ref_of, class_refs_of, kept_instance_retypes,
    match_confidence_of, parent_of, retype_individual, verify_case_entities,
)
from tests.mocks.commit_service_stub import make_stub_commit_service

INT_NS = "http://proethica.org/ontology/intermediate#"
CORE_NS = "http://proethica.org/ontology/core#"
CASE_TEXT = ("Engineer L notified Client X of the increased runoff risk into the watershed. "
             "Client X declined to fund additional protective measures citing budget limitations.")
VERBATIM = "Engineer L notified Client X of the increased runoff risk"


def _row(idx, label, component='obligations', storage_type='class', quotes=None, **extra):
    row = {'id': idx, 'label': label, 'definition': 'a duty', 'component': component,
           'storage_type': storage_type, 'quotes': quotes if quotes is not None else [VERBATIM],
           'class_ref': ''}
    row.update(extra)
    return row


def _verdict(label, votes_for):
    # A strict majority of the five votes is over-reach, as in detect_overreach.
    return OverreachVerdict(label=label, overreach=votes_for * 2 > 5, votes_for=votes_for, votes_total=5,
                            reason='broader than the case holds', limiting_quote='')


def _gate(entities, verdicts, reground=None, instance_verdicts=None):
    """Run the gate with the model calls patched. The first over-reach call is the class panel
    (``verdicts``), the second the panel on the individuals of dropped classes
    (``instance_verdicts``; by default no vote for over-reach)."""
    reground_mock = MagicMock(side_effect=reground) if reground else MagicMock(
        side_effect=lambda text, rows, model=None: [
            MagicMock(kept_verbatim=list(r['quotes']), regrounded=[], unsupported=[]) for r in rows])
    calls = []

    def panel(text, rows, model=None, votes=1):
        calls.append(rows)
        if len(calls) == 1:
            return verdicts
        if instance_verdicts is not None:
            return instance_verdicts
        return [_verdict(r['label'], 0) for r in rows]

    with patch('app.services.extraction.verification_gate.detect_overreach', side_effect=panel) as over, \
         patch('app.services.extraction.verification_gate.verify_and_reground', reground_mock), \
         patch('model_config.ModelConfig') as cfg:
        cfg.get_claude_model.return_value = 'test-model'
        res = verify_case_entities(entities, CASE_TEXT, case_id=8)
    return res, over, reground_mock


def test_class_refs_of_collects_every_class_reference():
    jl = {'properties': {'obligationClass': ['Proactive Risk Disclosure Obligation']},
          'types': [f'{INT_NS}ProactiveRiskDisclosureObligation'],
          'match_decision': {'matches_existing': True, 'matched_uri': f'{INT_NS}DisclosureObligation',
                             'confidence': 0.8}}
    assert class_ref_of(jl) == 'Proactive Risk Disclosure Obligation'
    assert class_refs_of(jl) == ['Proactive Risk Disclosure Obligation',
                                 'ProactiveRiskDisclosureObligation', 'DisclosureObligation']
    assert class_refs_of({'types': [f'{INT_NS}X']}) == ['X']
    assert class_refs_of({}) == []


def test_match_confidence_of_prefers_the_column_then_the_linked_decision():
    linked = {'match_decision': {'matches_existing': True, 'confidence': 0.92}}
    assert match_confidence_of(linked, 0.5) == 0.5
    assert match_confidence_of(linked) == 0.92
    assert match_confidence_of({'match_decision': {'matches_existing': False, 'confidence': 0.92}}) is None
    assert match_confidence_of({}) is None


def test_an_individual_of_a_dropped_class_is_found_through_a_types_only_reference():
    """The individual carried no properties.obligationClass; its class reference lived in
    rdf_json_ld.types only, which a search over class_ref alone would miss. Its own panel
    drops it at 4 of 5 votes."""
    entities = [
        _row(1, 'ProactiveRiskDisclosureObligation'),
        _row(2, 'Engineer L Proactive Risk Disclosure Duty', storage_type='individual',
             class_refs=[f'ProactiveRiskDisclosureObligation']),
        _row(3, 'Engineer L Watershed Safety Duty', storage_type='individual',
             class_refs=['SafetyObligation']),
    ]
    res, over, _re = _gate(entities, [_verdict('ProactiveRiskDisclosureObligation', 4)],
                           instance_verdicts=[_verdict('Engineer L Proactive Risk Disclosure Duty', 4)])
    # The second panel judges the individual of the dropped class, and only it.
    assert [r['id'] for r in over.call_args_list[1][0][1]] == [2]
    assert res.dropped_ids == {1, 2}
    reasons = {i: r for i, _l, r in res.dropped}
    assert reasons[2] == ("over-reach (4/5): broader than the case holds "
                          "(instance of dropped class 'ProactiveRiskDisclosureObligation')")
    assert res.kept_instances == []


def test_an_individual_of_a_dropped_class_is_kept_when_its_own_statement_holds():
    """The panel rejected the definition the run gave the class; the conditional duty the
    individual states is judged on its own and kept, with the parent of the class row."""
    entities = [
        _row(1, 'Reporting Obligation', parent=f'{INT_NS}EthicalObligation'),
        _row(2, 'Engineer A Conditional Authority Reporting Duty', storage_type='individual',
             definition='If the client takes no remedial steps, Engineer A reports to the authorities.',
             class_refs=['Reporting Obligation', 'ReportingObligation']),
    ]
    res, over, _re = _gate(entities, [_verdict('Reporting Obligation', 4)],
                           instance_verdicts=[_verdict('Engineer A Conditional Authority Reporting Duty', 1)])
    judged = over.call_args_list[1][0][1]
    assert [(r['label'], r['definition']) for r in judged] == [
        ('Engineer A Conditional Authority Reporting Duty',
         'If the client takes no remedial steps, Engineer A reports to the authorities.')]
    assert res.dropped_ids == {1}
    assert res.flagged == []
    assert res.kept_instances == [(2, 'Engineer A Conditional Authority Reporting Duty', 'Reporting Obligation',
                                   f'{INT_NS}EthicalObligation', 1, 5)]
    assert res.report['kept_instances'] == 1
    assert res.report['kept_instances_detail'] == [
        {'label': 'Engineer A Conditional Authority Reporting Duty', 'class': 'Reporting Obligation',
         'votes': '1/5'}]


def test_a_lower_majority_on_an_individual_flags_and_keeps_it():
    entities = [
        _row(1, 'ProactiveRiskDisclosureObligation'),
        _row(2, 'Engineer L Proactive Risk Disclosure Duty', storage_type='individual',
             class_refs=['ProactiveRiskDisclosureObligation']),
    ]
    res, _over, _re = _gate(entities, [_verdict('ProactiveRiskDisclosureObligation', 5)],
                            instance_verdicts=[_verdict('Engineer L Proactive Risk Disclosure Duty', 3)])
    assert res.dropped_ids == {1}
    assert [f[0] for f in res.flagged] == [2]
    assert [k[0] for k in res.kept_instances] == [2]


def test_no_second_panel_without_an_individual_of_a_dropped_class():
    entities = [
        _row(1, 'ProactiveRiskDisclosureObligation'),
        _row(2, 'Engineer L Watershed Safety Duty', storage_type='individual',
             class_refs=['SafetyObligation']),
    ]
    res, over, _re = _gate(entities, [_verdict('ProactiveRiskDisclosureObligation', 4)])
    assert over.call_count == 1
    assert res.dropped_ids == {1}


def test_a_non_duty_row_typed_to_a_dropped_duty_class_is_dropped_without_a_panel():
    entities = [
        _row(1, 'ProactiveRiskDisclosureObligation'),
        _row(2, 'Disclosure Action', component='temporal_dynamics_enhanced', storage_type='individual',
             class_refs=['Proactive Risk Disclosure Obligation']),
    ]
    res, over, _re = _gate(entities, [_verdict('ProactiveRiskDisclosureObligation', 4)])
    assert over.call_count == 1
    assert res.dropped_ids == {1, 2}
    reasons = {i: r for i, _l, r in res.dropped}
    assert reasons[2] == ("instance of dropped duty class 'Proactive Risk Disclosure Obligation' "
                          "(no duty statement to judge)")


def test_linked_verbatim_rows_are_left_unjudged():
    entities = [
        _row(1, 'Engineer L Watershed Safety Duty', storage_type='individual',
             match_confidence=0.95, class_refs=['SafetyObligation']),
        _row(2, 'Engineer L Faithful Agent Duty', storage_type='individual',
             match_confidence=0.95, quotes=['a paraphrase the case never states']),
        _row(3, 'Client X Compliance Duty', storage_type='individual', match_confidence=0.85),
    ]
    res, over, reground = _gate(entities, [])
    # Row 1 is linked at or above the threshold with verbatim quotes: no model call for it.
    judged_ids = [r['id'] for r in reground.call_args[0][1]]
    assert judged_ids == [2, 3]
    assert [s[0] for s in res.skipped] == [1]
    assert res.report['skipped'] == 1
    assert res.report['skipped_detail'][0]['reason'].startswith('linked at 0.95')
    assert res.dropped == []
    over.assert_not_called()   # no class rows: the panel never runs
    assert LINKED_SKIP_CONFIDENCE == 0.90


def test_all_rows_skipped_means_no_model_call_at_all():
    entities = [_row(1, 'Engineer L Watershed Safety Duty', storage_type='individual',
                     match_confidence=0.9)]
    res, over, reground = _gate(entities, [])
    reground.assert_not_called()
    over.assert_not_called()
    assert [s[0] for s in res.skipped] == [1]


def test_a_skipped_linked_individual_of_a_dropped_class_is_judged():
    entities = [
        _row(1, 'ProactiveRiskDisclosureObligation'),
        _row(2, 'Engineer L Proactive Risk Disclosure Duty', storage_type='individual',
             match_confidence=0.95, class_refs=['ProactiveRiskDisclosureObligation']),
    ]
    res, over, reground = _gate(entities, [_verdict('ProactiveRiskDisclosureObligation', 4)],
                                instance_verdicts=[_verdict('Engineer L Proactive Risk Disclosure Duty', 5)])
    assert [r['id'] for r in reground.call_args[0][1]] == [1]
    assert [r['id'] for r in over.call_args_list[1][0][1]] == [2]
    assert res.dropped_ids == {1, 2}


# --- re-typing a kept individual -------------------------------------------------

def test_parent_of_reads_the_parent_recorded_on_a_class_row():
    assert parent_of({'parent': f'{INT_NS}ProceduralConstraint'}) == f'{INT_NS}ProceduralConstraint'
    assert parent_of({'parent': [f'{INT_NS}LegalObligation']}) == f'{INT_NS}LegalObligation'
    assert parent_of({}) == ''
    assert parent_of(None) == ''


def test_kept_instance_retypes_only_an_unestablished_class_with_an_established_parent():
    gate = GateResult(kept_instances=[
        (1, 'Roe Gift Condition Duty', 'Contract Condition Exclusion Constraint',
         f'{INT_NS}ProceduralConstraint', 0, 5),                       # minted class, parent known
        (2, 'Engineer A Faithful Agent Duty', 'Faithful Agent Obligation',
         f'{INT_NS}EthicalObligation', 1, 5),                          # established class: keeps it
        (3, 'Firm B Supplanting Duty', 'Supplanting Prohibition Constraint',
         f'{INT_NS}NewParentConstraint', 0, 5),                        # parent not established either
        (4, 'Firm C Duty', 'Fee Splitting Constraint', '', 0, 5),       # no parent recorded
    ])
    established = {'FaithfulAgentObligation': 'Obligation', 'ProceduralConstraint': 'Constraint',
                   'EthicalObligation': 'Obligation'}.get
    type_locals = {1: ['ContractConditionExclusionConstraint'], 2: ['FaithfulAgentObligation'],
                   3: ['SupplantingProhibitionConstraint'], 4: ['FeeSplittingConstraint']}
    assert kept_instance_retypes(gate, type_locals, established) == {1: f'{INT_NS}ProceduralConstraint'}


def test_retype_individual_replaces_the_dropped_type_and_class_label():
    jl = {'types': [f'{INT_NS}ContractConditionExclusionConstraint', f'{INT_NS}OtherConstraint'],
          'properties': {'constraintClass': ['Contract Condition Exclusion Constraint'],
                         'constrainedEntity': ['Engineer Roe']}}
    out = retype_individual(jl, 'Contract Condition Exclusion Constraint', f'{INT_NS}ProceduralConstraint')
    assert out['types'] == [f'{INT_NS}ProceduralConstraint', f'{INT_NS}OtherConstraint']
    assert out['properties']['constraintClass'] == ['Procedural Constraint']
    assert out['properties']['constrainedEntity'] == ['Engineer Roe']
    # The stored row is not changed in place.
    assert jl['types'][0] == f'{INT_NS}ContractConditionExclusionConstraint'
    assert retype_individual({'properties': {'obligationClass': 'X Duty'}}, 'X Duty',
                             f'{INT_NS}LegalObligation') == {
        'types': [f'{INT_NS}LegalObligation'], 'properties': {'obligationClass': 'Legal Obligation'}}


# --- publish guard -----------------------------------------------------------

def _class_row(idx, label, published=False, extraction_type='obligations'):
    return types.SimpleNamespace(id=idx, storage_type='class', is_published=published,
                                 entity_label=label, extraction_type=extraction_type)


def test_publish_guard_helpers():
    assert normalize_class_key('Proactive Risk Disclosure Obligation') == normalize_class_key(
        'ProactiveRiskDisclosureObligation')
    assert individual_type_locals({'types': [f'{INT_NS}ProactiveRiskDisclosureObligation']}) == [
        'ProactiveRiskDisclosureObligation']
    assert class_row_keys('Design Engineer', 'roles') == {'designengineer', 'designengineerrole'}
    rows = [_class_row(5, 'Proactive Risk Disclosure Obligation'),
            _class_row(6, 'Published Duty', published=True),
            _class_row(7, 'In Batch Duty')]
    assert unpublished_class_keys(rows, batch_ids=[7]) == {'proactiveriskdisclosureobligation'}


def test_partition_refuses_unpublished_type_unless_established():
    refused_row = types.SimpleNamespace(entity_label='Engineer L Proactive Risk Disclosure Duty')
    kept_row = types.SimpleNamespace(entity_label='Engineer L Watershed Safety Duty')
    individuals = [
        (refused_row, {'types': [f'{INT_NS}ProactiveRiskDisclosureObligation']}),
        (kept_row, {'types': [f'{INT_NS}SafetyObligation']}),
    ]
    rejected = {'proactiveriskdisclosureobligation', 'safetyobligation'}
    kept, refused = partition_by_unpublished_type(
        individuals, rejected, lambda local: 'Obligation' if local == 'SafetyObligation' else None)
    assert [row for row, _ in kept] == [kept_row]
    assert [(row, cls) for row, _rdf, cls in refused] == [(refused_row, 'ProactiveRiskDisclosureObligation')]
    assert partition_by_unpublished_type(individuals, set(), lambda local: None) == (individuals, [])


def _stub_service(tmp_path, monkeypatch, chain):
    return make_stub_commit_service(tmp_path, monkeypatch, chain_resolver=chain,
                                    header_fields={'title': 'Mock Case', 'case_number': None, 'decade': None})


def _individual(label, type_local):
    entity = types.SimpleNamespace(
        extraction_type='obligations', entity_type='obligations', entity_label=label,
        entity_definition='A duty.', iao_document_uri=None, iao_document_label=None,
        cited_by_role=None, available_to_role=None, extraction_model=None)
    return entity, {'types': [f'{INT_NS}{type_local}']}


def test_writer_does_not_redeclare_a_rejected_class(tmp_path, monkeypatch):
    svc = _stub_service(tmp_path, monkeypatch, lambda local: None)
    result = svc._commit_individuals_to_case_ontology(
        8, [_individual('Engineer L Proactive Risk Disclosure Duty', 'ProactiveRiskDisclosureObligation')],
        rejected_class_keys={'proactiveriskdisclosureobligation'})
    assert result.get('error') is None, result
    g = Graph()
    g.parse(result['file'], format='turtle')
    ind = Namespace('http://proethica.org/ontology/case/8#')['Engineer_L_Proactive_Risk_Disclosure_Duty']
    rejected = URIRef(f'{INT_NS}ProactiveRiskDisclosureObligation')
    assert (ind, RDF.type, URIRef(f'{CORE_NS}Obligation')) in g
    assert (ind, RDF.type, rejected) not in g
    assert (rejected, RDF.type, OWL.Class) not in g
    # The same class, when the shared ontology establishes it, is typed as before.
    svc2 = _stub_service(tmp_path / 'b', monkeypatch,
                         lambda local: 'Obligation' if local == 'ProactiveRiskDisclosureObligation' else None)
    (tmp_path / 'b').mkdir()
    result2 = svc2._commit_individuals_to_case_ontology(
        9, [_individual('Engineer L Proactive Risk Disclosure Duty', 'ProactiveRiskDisclosureObligation')],
        rejected_class_keys={'proactiveriskdisclosureobligation'})
    g2 = Graph()
    g2.parse(result2['file'], format='turtle')
    ind2 = Namespace('http://proethica.org/ontology/case/9#')['Engineer_L_Proactive_Risk_Disclosure_Duty']
    assert (ind2, RDF.type, rejected) in g2


class _Row:
    def __init__(self, row_id, storage_type, label, rdf_json_ld=None, extraction_type='obligations',
                 published=False):
        self.id = row_id
        self.storage_type = storage_type
        self.rdf_json_ld = rdf_json_ld or {}
        self.is_published = published
        self.committed_at = None
        self.content_hash = None
        self.entity_uri = f"http://proethica.org/ontology/case/8#e{row_id}"
        self.entity_label = label
        self.entity_definition = "test definition"
        self.extraction_type = extraction_type
        self.ontology_target = 'proethica-case-8'


def test_commit_refuses_to_publish_an_individual_typed_to_an_unpublished_class():
    module = 'app.services.commit.ontserve_commit_service'
    individual = _Row(1, 'individual', 'Engineer L Proactive Risk Disclosure Duty',
                      {'types': [f'{INT_NS}ProactiveRiskDisclosureObligation']})
    kept = _Row(2, 'individual', 'Engineer L Watershed Safety Duty', {'types': [f'{INT_NS}SafetyObligation']})
    dropped_class = _Row(5, 'class', 'Proactive Risk Disclosure Obligation')   # gate-dropped, unpublished
    svc = OntServeCommitService.__new__(OntServeCommitService)
    svc.ontologies_dir = Path('/fake/OntServe/ontologies')
    svc._established_core_category = lambda local: 'Obligation' if local == 'SafetyObligation' else None
    svc._record_conformance_provenance = MagicMock()
    svc._record_ontology_commit = MagicMock()
    svc._sync_ontology_to_db = MagicMock(return_value={'success': True})
    svc._commit_individuals_to_case_ontology = MagicMock(
        return_value={'count': 1, 'merged': 0, 'file': 'x.ttl', 'role_axis_vetoes': 0,
                      'qc_edges_dropped': 0, 'role_axis_vetoes_post_canonicalization': 0})
    storage = MagicMock()
    storage.query.filter.return_value.all.return_value = [individual, kept]
    storage.query.filter_by.return_value.all.return_value = [dropped_class]
    storage.compute_content_hash.return_value = 'hash'

    with patch(f'{module}.TemporaryRDFStorage', storage), \
         patch('app.services.extraction.conformance_gate.gate_case_ttl', return_value={'status': 'skipped'}), \
         patch('app.services.commit.precedent_features.update_entity_classes_from_storage', return_value={}), \
         patch('app.db'):
        result = svc.commit_selected_entities(8, [1, 2])

    assert result['success'] is True, result
    assert result['refused_unpublished_type'] == [
        {'label': 'Engineer L Proactive Risk Disclosure Duty', 'type_class': 'ProactiveRiskDisclosureObligation'}]
    committed = svc._commit_individuals_to_case_ontology.call_args
    assert [row.id for row, _ in committed.args[1]] == [2]
    assert committed.kwargs['rejected_class_keys'] == {'proactiveriskdisclosureobligation'}
    assert individual.is_published is False
    assert kept.is_published is True
