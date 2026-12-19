"""The recorded violations of the obligation-conflict view come in a fixed order.

_violations reads the proeth:violatesObligation triples of a committed case
graph. Iteration over an rdflib graph follows set order, which depends on the
hash seed of the process, so the rows are sorted by action, then obligation.
"""
from rdflib import RDFS, Graph, Literal, Namespace

from app.services import defeasibility_view_service as svc

CASE = Namespace("http://proethica.org/ontology/case/97#")
PROETH = Namespace("http://proethica.org/ontology/intermediate#")

PAIRS = [
    ("Unauthorized Report Disclosure", "Engineer A Client Confidentiality Duty"),
    ("Covert Advisory Continuation", "Engineer A Project Withdrawal Duty"),
    ("Unauthorized Report Disclosure", "Engineer A Authority Notification Duty"),
    ("Nondisclosure to Authorities", "Engineer A Authority Notification Duty"),
    ("Dual Client Engagement", "Firm A Faithful Agent Duty"),
    ("Confidentiality Compliance", "Engineer A Tenant Safety Duty"),
]


def _graph(pairs):
    g = Graph()
    for i, (action, obligation) in enumerate(pairs):
        a, o = CASE[f"Action_{i}"], CASE[f"Obligation_{i}"]
        g.add((a, RDFS.label, Literal(action)))
        g.add((o, RDFS.label, Literal(obligation)))
        g.add((a, PROETH.violatesObligation, o))
    return g


def test_violations_are_sorted_by_action_then_obligation():
    rows = svc._violations(_graph(PAIRS))
    assert [(r["action"], r["obligation"]) for r in rows] == sorted(PAIRS)


def test_violations_ignore_other_predicates():
    g = _graph(PAIRS[:2])
    g.add((CASE.Action_0, PROETH.fulfillsObligation, CASE.Obligation_1))
    rows = svc._violations(g)
    assert [(r["action"], r["obligation"]) for r in rows] == sorted(PAIRS[:2])
