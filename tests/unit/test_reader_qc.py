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


def test_graph_endpoints_ignore_legacy_research_parameters(monkeypatch):
    app = Flask(__name__)
    qc_extraction.register_qc_routes(app)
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


def test_saved_narrative_uses_current_board_and_decision_records():
    import json
    from types import SimpleNamespace
    from app.services.reviewed_choices import _reader_narrative, narrative_for_display

    conclusions = [{'label': 'Conclusion_1', 'text': 'Board', 'uri': 'case-8#Conclusion_1'}]
    raw = json.dumps({
        'narrative_elements': {
            'resolution': {'summary': 'Generated', 'conclusions': [{'text': 'Generated'}]},
            'decision_moments': [{'decision_id': 'DP1', 'question': 'Reviewed decision'}]},
        'timeline': {'events': [
            {'event_uri': 'board_resolution', 'entity_labels': ['Conclusion_101']},
            {'event_type': 'decision', 'event_label': 'DP1', 'description': 'Generated'}]},
        'scenario_seeds': {'opening_context': 'Original', 'branches': [{'question': 'Generated'}]},
        'llm_traces': [{'response': 'Generated'}]})
    prompt = SimpleNamespace(raw_response=raw)
    data = _reader_narrative(narrative_for_display(prompt, include_moments=False), conclusions)
    assert 'scenario_seeds' not in data
    assert prompt.raw_response == raw
    assert 'Generated' not in str(data)
    assert data['narrative_elements']['resolution']['summary'] == 'Board'
    assert data['timeline']['events'][0]['entity_labels'] == ['Conclusion_1']
    assert data['timeline']['events'][1]['description'] == 'Reviewed decision'
    assert data['narrative_opening']['opening_context'] == 'Original'


def test_imported_board_records_do_not_trigger_generation(monkeypatch):
    from app.services.step4_synthesis.question_analyzer import QuestionAnalyzer
    from app.services.step4_synthesis.conclusion_analyzer import ConclusionAnalyzer

    def unexpected_call(*args, **kwargs):
        raise AssertionError('No request is needed for imported Board text')

    qa, ca = QuestionAnalyzer(object()), ConclusionAnalyzer(object())
    for analyzer in (qa, ca):
        monkeypatch.setattr(analyzer, '_llm_text', unexpected_call)
    questions = ['Was it ethical for A to sign the report?']
    conclusions = ['It was not ethical for A to sign the report.']
    q = qa.extract_questions_with_analysis('', {}, questions_list=questions)
    c = ca.extract_conclusions_with_analysis('', {}, conclusion_items=conclusions)
    assert [item.question_text for item in q['board_explicit']] == questions
    assert [item.conclusion_text for item in c['board_explicit']] == conclusions
    for result in (q, c):
        assert [key for key, items in result.items() if isinstance(items, list) and items] == ['board_explicit']
        assert result['stage1_used_llm'] is False


def test_board_footnote_follows_only_its_original_conclusion():
    env = Environment(
        loader=FileSystemLoader(Path(__file__).resolve().parents[2] / "app/templates"),
        autoescape=select_autoescape(),
    )
    answer = env.get_template("shared/synthviews/_board_answer.html")
    first, second = "Participation is permissible.1", "Notice is permissible."
    metadata = {
        "pdf_url": "https://www.nspe.org/example.pdf",
        "conclusion_items": [first, second],
        "board_footnotes": [
            dict(conclusion=first, number="1", page=8, text="Scope <limit>"),
        ],
    }
    case = SimpleNamespace(doc_metadata=metadata)

    def render(text, **context):
        return answer.render(c={"text": text}, bq={}, **context)

    result = render(first, case=case)
    assert result.count("Scope &lt;limit&gt;") == 1
    assert 'href="https://www.nspe.org/example.pdf#page=8"' in result
    assert result == render(first, document=case)
    assert "board-footnote" not in render(second, case=case)
    assert "board-footnote" not in render(first)
    metadata["pdf_url"] = "javascript:alert(1)"
    assert "href=" not in render(first, case=case)
    metadata["conclusion_items"] = [second]
    assert "board-footnote" not in render(first, case=case)
