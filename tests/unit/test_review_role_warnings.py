from rdflib import Graph, Literal, URIRef

from scripts.review_role_warnings import CORE, PROETH, compare, role_evidence


def test_role_warnings_require_the_same_evidence():
    role = URIRef("urn:witness")
    graph = Graph()
    graph.add((role, PROETH.textReferences, Literal("The witnesses included engineers.")))
    assert role_evidence(graph, role) is None
    graph.add((URIRef("urn:group"), CORE.hasRole, role))
    original = role_evidence(graph, role)
    graph.add((URIRef("urn:other"), CORE.hasRole, URIRef("urn:client")))
    assert role_evidence(graph, role) == original
    graph.add((URIRef("urn:another"), CORE.hasRole, role))
    assert role_evidence(graph, role) != original


def test_review_never_hides_an_unexpected_finding():
    fp = dict(source="opinion", hierarchy="parents", role="role")
    saved = dict(case="94", message="verify", evidence=fp)
    review = dict(rule="rule", roles={"urn:witness": saved})
    flags = [("94", "urn:witness", "verify")]

    def statuses(found=flags, evidence=fp, rule="rule"):
        rows = compare(review, found, {"urn:witness": evidence}, rule)
        return [row["status"] for row in rows]

    assert statuses() == ["Reviewed"]
    for field in fp:
        assert statuses(evidence={**fp, field: "changed"}) == ["Recheck"]
    assert statuses(rule="revised") == ["Recheck"]
    assert statuses(evidence=None) == ["Recheck"]
    assert statuses([("94", "urn:witness", "new issue")]) == ["Recheck"]
    assert statuses(flags * 2) == ["Recheck", "Recheck"]
    assert statuses([]) == ["Absent"]
    assert statuses(flags + [("95", "urn:other", "verify")]) == ["Reviewed", "New"]
