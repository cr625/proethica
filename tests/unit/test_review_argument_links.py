import json

from rdflib import Graph, Namespace, RDF

from scripts.review_argument_links import CORE, inventory, joint_actions, review_status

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
    assert review_status(updated, record) == "Verified"
    assert review_status(updated, dict(record, evidence={})) == "Incomplete"
    graph.remove((C.Reporting, RDF.type, CORE.Obligation))
    graph.serialize(destination=ttl, format="turtle")
    assert review_status(inventory(file, tmp_path), record) == "Open"
