"""Reader filters preserve the Board's record, even if an answer lacks a link."""

from pathlib import Path
from types import SimpleNamespace

from flask import Flask
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.routes.scenario_pipeline.step4 import qc_extraction
from app.routes.scenario_pipeline.step4.helpers import _board_rows
from app.services.entity.entity_graph_service import _board_graph
from app.services.step4_synthesis.qc_refs import is_board_record


def test_explicit_origin_precedes_legacy_number():
    assert not is_board_record("Question_1", {"questionType": "implicit"}, "Q")
    assert is_board_record("Question_101", {"questionType": "board_explicit"}, "Q")
    assert is_board_record("Conclusion_2", {}, "C")
    assert not is_board_record("Conclusion_102", {}, "C")
    assert not is_board_record(None, None, "Q")


def test_signed_out_endpoints_ignore_requests_for_generated_records(monkeypatch):
    app = Flask(__name__)
    qc_extraction.register_qc_routes(app)
    monkeypatch.setattr(qc_extraction, "current_user", SimpleNamespace(is_authenticated=False))
    def record(case_id, *, board_only, **kwargs):
        return {"board_only": board_only}
    monkeypatch.setattr(qc_extraction, "build_entity_graph", record)
    monkeypatch.setattr(qc_extraction, "build_qc_flow", record)
    with app.test_client() as client:
        for path in ("entity_graph", "qc_flow"):
            url = f"/case/8/{path}?research=1&board_only=0"
            assert client.get(url).get_json() == {"board_only": True}


def test_legacy_references_resolve_before_generated_rows_are_excluded():
    def row(i, kind, label, **data):
        return SimpleNamespace(id=i, extraction_type=kind, entity_label=label,
                               entity_definition=label, entity_uri=None, rdf_json_ld=data)
    records = [
        row(1, "ethical_question", "Question_101", questionNumber=101, questionType="implicit"),
        row(2, "ethical_question", "Question_1", questionNumber=1, questionType="board_explicit"),
        row(3, "question_emergence", "A", question_uri="case-8#Q1"),
        row(4, "question_emergence", "B", question_uri="case-8#Q2"),
        row(5, "ethical_conclusion", "Conclusion_1", conclusionNumber=1),
        row(6, "resolution_pattern", "C", conclusion_uri="case-8#Conclusion_1"),
        row(7, "resolution_pattern", "D", conclusion_uri="case-8#Conclusion_101"),
        row(8, "code_provision_reference", "I.1"),
    ]
    assert [e.id for e in _board_rows(8, records)] == [2, 4, 5, 6, 8]


def test_graph_keeps_unlinked_answers_and_only_their_own_analysis():
    nodes = [
        dict(id="q", type="ethical_question"),
        dict(id="c", type="ethical_conclusion"),
        dict(id="orphan", type="ethical_conclusion"),
        dict(id="gq", type="ethical_question"),
        dict(id="gc", type="ethical_conclusion"),
        dict(id="explanation", type="resolution_pattern"),
        dict(id="extension", type="resolution_pattern"),
        dict(id="implicit", type="question_emergence"),
        dict(id="decision", type="canonical_decision_point"),
    ]
    edges = [
        dict(source="c", target="q", type="answers"),
        dict(source="explanation", target="c", type="resolves"),
        dict(source="c", target="gq", type="answers"),
        dict(source="implicit", target="gq", type="emergence_of"),
        dict(source="extension", target="gc", type="resolves"),
        dict(source="extension", target="q", type="answers"),
        dict(source="decision", target="gq", type="addresses"),
    ]
    kept, links = _board_graph(nodes, edges, {"q", "c", "orphan"})
    assert {n["id"] for n in kept} == {"q", "c", "orphan", "explanation", "decision"}
    assert links == edges[:2]
    assert len(nodes) == 9 and len(edges) == 7


def test_reader_preserves_findings_and_analysis_and_filters_generated_references():
    env = Environment(
        loader=FileSystemLoader(Path(__file__).resolve().parents[2] / "app/templates"),
        autoescape=select_autoescape(),
    )
    env.filters["nspe_ontology_url"] = lambda code: None
    template = env.get_template("shared/synthviews/_qc.html")
    generated = dict(question_type="implicit", question_text="Generated question",
                     linked_conclusions=[dict(text="Generated answer")])
    question = dict(
        number="Question_1", question_text="Original question",
        linked_conclusions=[dict(conclusion_type="board", text="Original answer",
                                 resolution=dict(weighing_process="Reviewed analysis", confidence=0.85))],
        secondary_conclusions=[dict(is_board=True, label="Conclusion_2", text="Board reference"),
                               dict(is_board=False, label="Conclusion_102", text="Generated reference")],
    )
    view = dict(board_questions=[question], analytical_by_parent={"Question_1": [generated]},
                theory_by_parent={}, cross_cutting=[dict(generated, question_text="Separate question")],
                unlinked_board_conclusions=[dict(text="Unlinked finding")])
    reader = template.render(view=view, show_generated=False)
    research = template.render(view=view, show_generated=True)
    assert template.render(view=view) == reader
    for text in ("Original question", "Original answer", "Reviewed analysis", "original extraction confidence 0.85",
                 "Board reference", "Unlinked finding"):
        assert text in reader and text in research
    for text in ("Generated question", "Generated answer", "Generated reference", "Separate question", "qc-sub-toggle"):
        assert text not in reader and text in research
