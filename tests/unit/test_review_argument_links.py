import json
from hashlib import sha256

from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, SKOS, URIRef
from rdflib.namespace import PROV

from scripts.review_argument_links import (
    CASES, CORE, PROETH, board_evidence, class_evidence, inventory, joint_actions, review_status,
)

C = Namespace("http://proethica.org/ontology/case/118#")


def joint():
    graph = Graph()
    graph.add((C.Report, RDF.type, CORE.Action))
    for actor in [C.B, C.C]:
        graph.add((C.Report, CORE.isPerformedBy, actor))
    return graph


def test_joint_action_can_satisfy_separate_or_shared_duties():
    graph = joint()
    assert joint_actions(graph, C)[0]["outside_linked_duties"] is None
    graph.add((C.Report, CORE.fulfillsObligation, C.Reporting))
    graph.add((C.Reporting, CORE.obligatedParty, C.B))
    assert joint_actions(graph, C)[0]["outside_linked_duties"] == ["C"]
    graph.add((C.Reporting, CORE.obligatedParty, C.C))
    assert joint_actions(graph, C)[0]["outside_linked_duties"] == []
    graph.remove((C.Reporting, CORE.obligatedParty, C.C))
    graph.add((C.Report, CORE.fulfillsObligation, C.AnotherDuty))
    graph.add((C.AnotherDuty, CORE.obligatedParty, C.C))
    assert joint_actions(graph, C)[0]["outside_linked_duties"] == []
    graph.add((C.Report, CORE.violatesObligation, C.Unrelated))
    graph.add((C.Unrelated, CORE.obligatedParty, C.A))
    assert any(x["no_common_actor"] for x in joint_actions(graph, C)[0]["links"])


def test_claim_alone_cannot_close_case(tmp_path):
    graph = joint()
    graph.add((C.Report, CORE.fulfillsObligation, C.Reporting))
    graph.add((C.Reporting, RDF.type, CORE.Obligation))
    graph.add((C.Reporting, CORE.obligatedParty, C.B))
    ttl = tmp_path / "proethica-case-118.ttl"
    graph.serialize(destination=ttl, format="turtle")
    file = tmp_path / "118.json"
    file.write_text(json.dumps({
        "case_id": "118", "ber": "80-1", "source_sha256": "opinion", "participants": [],
        "arguments": {"protest": {"duty": ["Reporting", "Reporting"]}},
        "moments": [{"arguments": ["protest"]}, {"arguments": [], "related_arguments": ["protest"]}],
    }))
    shared = Graph()
    shared.add((CORE.Obligation, SKOS.definition, Literal("A requirement to act.")))
    schema = tmp_path / "proethica-core.ttl"
    shared.serialize(destination=schema, format="turtle")
    row = inventory(file, tmp_path)
    assert row["paths"] == [[1, "protest"], [2, "protest"]]
    assert review_status(row, None) == "Pending"
    record = dict(case="118", versions=row["versions"], verified=True, open=[],
                  evidence={"protest": "The conclusion identifies B and C."},
                  relationships="Checked the condition.", reader="Checked both paths.",
                  judgment="The claim follows from the assumed motive.")
    assert review_status(row, record) == "Incomplete"
    record["actor_review"] = {"Report": "The reviewer must account for C."}
    record["open"] = ["C is absent from the linked duty."]
    assert review_status(row, record) == "Open"
    graph.add((C.Reporting, CORE.obligatedParty, C.C))
    graph.serialize(destination=ttl, format="turtle")
    updated = inventory(file, tmp_path)
    assert review_status(updated, record) == "Recheck"
    record.update(versions=updated["versions"], open=[], actor_review={})
    assert review_status(updated, record) == "Incomplete"
    record["class_review"] = "The reporting requirement applies to both firms."
    assert review_status(updated, record) == "Verified"
    shared.add((CORE.Other, SKOS.definition, Literal("Unrelated class.")))
    shared.serialize(destination=schema, format="turtle")
    assert review_status(inventory(file, tmp_path), record) == "Verified"
    shared.set((CORE.Obligation, SKOS.definition, Literal("Changed meaning.")))
    shared.serialize(destination=schema, format="turtle")
    changed = inventory(file, tmp_path)
    assert changed["versions"]["graph"] == updated["versions"]["graph"]
    assert review_status(changed, record) == "Recheck"
    assert review_status(updated, dict(record, evidence={})) == "Incomplete"
    graph.remove((C.Reporting, RDF.type, CORE.Obligation))
    graph.serialize(destination=ttl, format="turtle")
    assert review_status(inventory(file, tmp_path), record) == "Open"


def test_ambiguous_explanations_are_compared_by_target_and_link_location():
    graph = Graph()
    shared = Graph()
    for name in (C.A, C.B):
        graph.add((name, RDF.type, OWL.NamedIndividual))
        graph.add((name, RDF.type, CORE.Obligation))
    graph.add((C.A, SKOS.definition, Literal("Report honestly.")))
    graph.add((C.B, RDFS.comment, Literal("Report  honestly.")))
    links = [["claim", "Honesty", "A"], ["claim", "honesty", "B"], ["other", "Honesty", "A"]]
    evidence = class_evidence(graph, C, links, shared)
    assert evidence["undefined"] == [str(CORE.Obligation)]
    assert evidence["ambiguous_labels"] == [["claim", "honesty", ["A", "B"]]]
    assert evidence["shared_descriptions"] == [("A", "B")]
    assert class_evidence(graph, C, links[1:], shared)["ambiguous_labels"] == []
    assert class_evidence(graph, C, links[::2], shared)["shared_descriptions"] == []


def test_case_role_definition_is_local_and_cannot_override_a_shared_class():
    graph, shared = Graph(), Graph()
    graph.add((C.B, RDF.type, C.Member))
    links = [("role", "Subcommittee member", "B")]
    member = str(C.Member)
    graph.add((C.Member, RDF.type, OWL.Class))
    graph.add((C.Member, RDFS.label, Literal("Member")))
    graph.add((C.Member, RDFS.subClassOf, CORE.Role))
    assert class_evidence(graph, C, links, shared)["undefined"] == [member]
    graph.add((C.Member, RDFS.comment, Literal("Serves on a technical subcommittee.")))
    evidence = class_evidence(graph, C, links, shared)
    assert evidence["undefined"] == []
    assert evidence["classes"][member] == {
        "source": "case", "labels": ["Member"], "parents": [str(CORE.Role)],
        "definitions": ["Serves on a technical subcommittee."],
    }
    other = Graph()
    other.add((C.B, RDF.type, C.Member))
    assert class_evidence(other, C, links, shared)["undefined"] == [member]
    shared.add((C.Member, RDF.type, OWL.Class))
    assert class_evidence(graph, C, links, shared)["undefined"] == [member]
    shared.add((C.Member, SKOS.definition, Literal("Serves on a committee.")))
    info = class_evidence(graph, C, links, shared)["classes"][member]
    assert info["definitions"] == ["Serves on a committee."]
    assert "source" not in info


def test_review_requires_a_reason_for_repeated_descriptions():
    row = dict(case="118", versions={}, missing=[], arguments=["claim"], joint_actions=[],
               class_evidence=dict(types={"A": ["Principle"], "B": ["Obligation"]},
                                   undefined=[], ambiguous_labels=[], shared_descriptions=[("A", "B")]))
    record = dict(case="118", versions={}, verified=True, open=[], class_review="Checked the definitions.",
                  evidence={"claim": "Passage in the discussion."}, relationships="Duty follows from principle.",
                  judgment="Applies to this actor.", reader="Checked each destination.")
    assert review_status(row, record) == "Incomplete"
    record["distinctions"] = "The same passage supports two different uses explained on the pages."
    assert review_status(row, record) == "Verified"
    row["class_evidence"]["undefined"] = ["Obligation"]
    assert review_status(row, record) == "Open"


def test_shared_role_changes_reopen_dependent_cases(tmp_path):
    graph = Graph()
    graph.add((C.A, CORE.hasRole, C.Inspection))
    graph.add((C.Inspection, RDF.type, CORE.Role))
    graph.add((C.Inspection, RDF.type, C.LocalInspector))
    graph.add((C.LocalInspector, RDFS.subClassOf, C.Inspector))
    graph.serialize(tmp_path / "proethica-case-118.ttl", format="turtle")
    reader = tmp_path / "118.json"
    reader.write_text(json.dumps(dict(case_id=118, ber="test", source_sha256="source",
                                      participants=[], arguments={}, moments=[])))
    shared = Graph()
    shared.add((C.Inspector, RDFS.subClassOf, CORE.Role))
    shared.add((C.Inspector, RDFS.subClassOf, C.Cycle))
    shared.add((C.Cycle, RDFS.subClassOf, C.Inspector))

    def current():
        return inventory(reader, tmp_path, shared)

    row = current()
    record = dict(case="118", versions=row["versions"], verified=True, open=[],
                  evidence={}, relationships="Checked", reader="Checked", judgment="Checked",
                  class_review="Inspection does not confer enforcement powers.")
    assert review_status(row, record) == "Verified"
    shared.add((C.Other, RDFS.subClassOf, C.Regulator))
    assert review_status(current(), record) == "Verified"
    shared.add((C.Inspector, RDFS.subClassOf, C.Regulator))
    assert review_status(current(), record) == "Recheck"
    shared.remove((C.Inspector, RDFS.subClassOf, C.Regulator))
    shared.add((C.Inspector, SKOS.scopeNote, Literal("Check the statutory appointment.")))
    assert review_status(current(), record) == "Recheck"


def board_example():
    graph = Graph()
    source = "https://www.nspe.org/example"
    answer, resolution = C.Conclusion_2, C.ResolutionPattern_2
    citation = C.analysis_provenance_ResolutionPattern_2_explanation
    graph.add((answer, RDF.type, CASES.EthicalConclusion))
    graph.add((answer, PROETH.conclusionType, Literal("board_explicit")))
    graph.add((answer, PROETH.conclusionText, Literal("Permitted.")))
    graph.add((resolution, RDF.type, CASES.ResolutionPattern))
    graph.add((resolution, CASES.describesResolutionOf, answer))
    graph.add((resolution, RDFS.comment, Literal("The Board assumed good faith.")))
    graph.add((citation, RDF.type, PROV.Derivation))
    graph.add((citation, PROV.value, Literal("The Board assumed good faith.")))
    for target in (resolution, URIRef(source), C.Hearing, C.PublicWelfare, C.ReportingDuty):
        graph.add((citation, PROV.wasDerivedFrom, target))
    for target, title in [(C.Hearing, "Hearing"), (C.PublicWelfare, "Public welfare")]:
        graph.add((target, RDF.type, OWL.NamedIndividual))
        graph.add((target, RDFS.label, Literal(title)))
    graph.add((C.PublicWelfare, RDF.type, CORE.Principle))
    sentence = "B and C requested a hearing."
    anchor = sha256(f"{answer}\nHearing\n{sentence}".encode()).hexdigest()[:16]
    row = {
        "resolution": "ResolutionPattern_2",
        "basis": sha256(b"Permitted.\nThe Board assumed good faith.").hexdigest(),
        "facts": {sentence: dict(fragment="Hearing", label="Hearing", quote=sentence, anchor="fact-" + anchor)},
        "principles": [dict(fragment="PublicWelfare", label="Public welfare")],
    }
    return graph, dict(case=118, source=source, answers={"Conclusion_2": row}), citation


def test_derivation_must_support_this_answer_but_can_include_extra_context():
    graph, document, citation = board_example()
    assert board_evidence(graph, C, "118", document) == dict(answers=1, facts=1, principles=1, issues=[])
    graph.remove((citation, PROV.wasDerivedFrom, C.PublicWelfare))
    graph.add((C.analysis_provenance_ResolutionPattern_1_explanation, PROV.wasDerivedFrom, C.PublicWelfare))
    result = board_evidence(graph, C, "118", document)
    assert result["issues"] == ["Conclusion_2 lacks provenance for PublicWelfare"]
    assert review_status(dict(missing=[], board_evidence=result), None) == "Open"
    graph.remove((citation, None, None))
    issues = board_evidence(graph, C, "118", document)["issues"]
    assert any("lacks a derivation" in issue for issue in issues)
    assert "Conclusion_2 lacks provenance for Hearing" in issues


def test_stale_text_targets_and_anchors_are_visible_to_reviewer():
    graph, document, _ = board_example()
    graph.set((C.ResolutionPattern_2, RDFS.comment, Literal("Changed")))
    graph.set((C.PublicWelfare, RDFS.label, Literal("New label")))
    graph.remove((C.PublicWelfare, RDF.type, CORE.Principle))
    next(iter(document["answers"]["Conclusion_2"]["facts"].values()))["anchor"] = "fact-0123456789abcdef"
    issues = board_evidence(graph, C, "118", document)["issues"]
    assert all(any(t in issue for issue in issues)
               for t in ("stale conclusion", "mislabeled", "Principle type", "stale anchor"))
    document["answers"] = {}
    assert board_evidence(graph, C, "118", document)["issues"]


def test_evidence_file_alone_can_reopen_a_review(tmp_path):
    graph, document, _ = board_example()
    graph.serialize(tmp_path / "proethica-case-118.ttl", format="turtle")
    reader = tmp_path / "118.json"
    reader.write_text(json.dumps(dict(case_id=118, ber="80-1", source_sha256="hash", participants=[],
                                      moments=[], arguments={})))
    directory = tmp_path / "evidence"
    directory.mkdir()

    def current():
        return inventory(reader, tmp_path, Graph(), evidence_dir=directory)

    assert review_status(current(), None) == "Open"
    file = directory / reader.name
    file.write_text(json.dumps(document))
    row = current()
    assert review_status(row, None) == "Pending"
    document["answers"]["Conclusion_2"]["principles"] = []
    file.write_text(json.dumps(document))
    assert review_status(current(), dict(case="118", versions=row["versions"])) == "Recheck"
