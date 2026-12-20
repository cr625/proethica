"""The commit steps that need no model have one home and can be rerun on a committed case file.

An edit of a committed case file changes what these steps read. rerun_deterministic_steps
runs them on the file again, check_deterministic_steps reports what the rerun would change,
and the commit hook runs each of them through the same table.
"""
import importlib
import textwrap

import pytest
from rdflib import Graph, Namespace
from rdflib.namespace import DCTERMS, SKOS

import app.services.extraction.edge_materialization as em

CASE = Namespace("http://proethica.org/ontology/case/9401#")
CORE = Namespace("http://proethica.org/ontology/core#")
PROETH = Namespace("http://proethica.org/ontology/intermediate#")

# A committed file after an edit outside a commit: the precedent reference has no
# citing agent, the event is no part of the timeline, the timeline still counts an
# action that is gone, and the agent has no definition naming the duty it bears.
TTL = textwrap.dedent("""\
    @prefix case: <http://proethica.org/ontology/case/9401#> .
    @prefix proeth: <http://proethica.org/ontology/intermediate#> .
    @prefix proeth-core: <http://proethica.org/ontology/core#> .
    @prefix proeth-cases: <http://proethica.org/ontology/cases#> .
    @prefix owl: <http://www.w3.org/2002/07/owl#> .
    @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
    @prefix time: <http://www.w3.org/2006/time#> .

    case:Agent_Engineer_A a owl:NamedIndividual, proeth-core:Agent ;
        rdfs:label "Engineer A" .
    case:Agent_NSPE_Board a owl:NamedIndividual, proeth-core:Agent, proeth-cases:DeliberativeBody ;
        rdfs:label "NSPE Board of Ethical Review" .
    case:Engineer_A_Reporting_Duty a owl:NamedIndividual, proeth-core:Obligation ;
        rdfs:label "Engineer A Reporting Duty" ;
        proeth-core:obligatedParty case:Agent_Engineer_A .
    case:BER_Case_82-2 a owl:NamedIndividual, proeth-cases:PrecedentCaseReference ;
        rdfs:label "BER Case 82-2" .
    case:Review_Pending a owl:NamedIndividual, proeth-core:State ;
        rdfs:label "Review Pending" .
    case:Report_Filed a owl:NamedIndividual, proeth-core:Event ;
        rdfs:label "Report Filed" .
    case:Case_9401_Timeline a owl:NamedIndividual, time:TemporalEntity ;
        rdfs:label "Case 9401 Timeline" ;
        proeth:actionCount 1 ; proeth:eventCount 1 ; proeth:totalElements 2 .
    """)


@pytest.fixture
def case_file(tmp_path):
    path = tmp_path / "proethica-case-9401.ttl"
    path.write_text(TTL)
    return path


def _graph(path):
    g = Graph()
    g.parse(str(path), format="turtle")
    return g


def test_every_step_of_the_table_resolves():
    for key, (module, func, style, _label) in em._DETERMINISTIC_STEPS.items():
        assert callable(getattr(importlib.import_module(module), func)), key
        assert style in ("case", "path"), key


def test_check_reports_and_rerun_brings_a_file_in_step(app_context, case_file):
    report = em.check_deterministic_steps(9401, case_file)
    assert case_file.read_text() == TTL                       # the check leaves the file alone
    assert report["in_step"] is False and report["errors"] == {}
    assert report["added_by_predicate"]["citedByAgent"] == 1
    assert report["added_by_predicate"]["hasPart"] == 1
    assert report["added_by_predicate"]["definition"] == 1
    assert report["removed_by_predicate"] == {"actionCount": 1, "totalElements": 1}
    assert "BER_Case_82-2 citedByAgent Agent_NSPE_Board" in report["examples_added"]
    assert report["guard"]["clean"] is True

    results = em.rerun_deterministic_steps(9401, case_file)
    assert list(results) == list(em._DETERMINISTIC_STEPS)
    g = _graph(case_file)
    assert (CASE["BER_Case_82-2"], CORE.citedByAgent, CASE.Agent_NSPE_Board) in g
    assert (CASE.Case_9401_Timeline, DCTERMS.hasPart, CASE.Report_Filed) in g
    assert g.value(CASE.Case_9401_Timeline, PROETH.actionCount).toPython() == 0
    assert g.value(CASE.Case_9401_Timeline, PROETH.eventCount).toPython() == 1
    assert g.value(CASE.Case_9401_Timeline, PROETH.totalElements).toPython() == 1
    assert "bears Engineer A Reporting Duty" in str(g.value(CASE.Agent_Engineer_A, SKOS.definition))
    assert g.value(CASE.Agent_NSPE_Board, SKOS.definition) is None    # the deliberative body keeps its own

    refreshed = case_file.read_text()
    again = em.check_deterministic_steps(9401, case_file)
    assert again["in_step"] is True and again["added"] == 0 and again["removed"] == 0
    em.rerun_deterministic_steps(9401, case_file)
    assert case_file.read_text() == refreshed                  # a second rerun changes nothing


def test_rerun_removes_no_edge_and_the_check_reports_what_the_guard_would(app_context, case_file):
    # one happening both starts and ends the state: the guard of the hook drops the end
    case_file.write_text(TTL + textwrap.dedent("""\
        case:Report_Filed proeth-core:initiates case:Review_Pending ;
            proeth-core:terminates case:Review_Pending .
        """))
    em.rerun_deterministic_steps(9401, case_file)
    assert (CASE.Report_Filed, CORE.terminates, CASE.Review_Pending) in _graph(case_file)

    report = em.check_deterministic_steps(9401, case_file)
    assert report["in_step"] is True
    assert report["guard"]["clean"] is False and report["guard"]["fluent_incoherent"] == 1
    assert report["guard"]["examples"] == ["Report_Filed terminates Review_Pending"]
    assert (CASE.Report_Filed, CORE.terminates, CASE.Review_Pending) in _graph(case_file)


def test_hook_runs_each_deterministic_step_through_the_table(monkeypatch, case_file):
    calls = []
    monkeypatch.setattr(em, "_call_deterministic",
                        lambda key, case_id, ttl_path: calls.append(key) or {})
    monkeypatch.setattr(em, "_run_family",
                        lambda results, key, case_id, ttl_path: results.setdefault(key, {}))
    for target in ("app.services.extraction.state_edges.apply_state_edges",
                   "app.services.extraction.defeasibility_pipeline.apply_defeasibility_edges",
                   "app.services.extraction.causal_edges.apply_causal_edges",
                   "app.services.extraction.rpo_edges.apply_rpo_edges"):
        monkeypatch.setattr(target, lambda *a, **k: {}, raising=True)
    monkeypatch.setattr("app.services.defeasibility_view_service.refresh_band_index",
                        lambda case_id: 0)

    results = em.materialize_edges_on_ttl(9401, case_file)

    assert calls == list(em._DETERMINISTIC_STEPS)
    assert all(key in results for key in em._DETERMINISTIC_STEPS)


def test_strict_rerun_raises_on_a_step_that_reports_its_failure(monkeypatch, case_file):
    def call(key, case_id, ttl_path):
        return {"status": "no_db", "error": "rows unreadable"} if key == "time_anchors" else {}
    monkeypatch.setattr(em, "_call_deterministic", call)

    with pytest.raises(RuntimeError, match="time_anchors failed for case 9401: rows unreadable"):
        em.rerun_deterministic_steps(9401, case_file)

    lenient = em.rerun_deterministic_steps(9401, case_file, strict=False)
    assert list(lenient) == list(em._DETERMINISTIC_STEPS)
    assert lenient["time_anchors"]["error"] == "rows unreadable"


def test_lenient_rerun_records_a_raising_step_and_goes_on(monkeypatch, case_file):
    def call(key, case_id, ttl_path):
        if key == "cites_provision":
            raise RuntimeError("no connection")
        return {}
    monkeypatch.setattr(em, "_call_deterministic", call)

    with pytest.raises(RuntimeError, match="no connection"):
        em.rerun_deterministic_steps(9401, case_file)
    lenient = em.rerun_deterministic_steps(9401, case_file, strict=False)
    assert lenient["cites_provision"] == {"error": "no connection"}
    assert list(lenient)[-1] == "agent_annotations"


def test_check_counts_a_failing_step_as_not_in_step(monkeypatch, app_context, case_file):
    em.rerun_deterministic_steps(9401, case_file)
    real = em._call_deterministic

    def call(key, case_id, ttl_path):
        if key == "established_by":
            raise RuntimeError("no connection")
        return real(key, case_id, ttl_path)
    monkeypatch.setattr(em, "_call_deterministic", call)

    report = em.check_deterministic_steps(9401, case_file)
    assert report["errors"] == {"established_by": "no connection"}
    assert report["in_step"] is False and report["added"] == 0 and report["removed"] == 0
