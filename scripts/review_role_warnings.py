"""Compare a fresh case validation run with the role findings reviewed against the opinions.

Read-only. Keep the original SHACL findings and surface new, changed or missing findings.
Use the inventory produced by scripts/review_argument_links.py for the same run.
"""

import argparse
import hashlib
import json
from pathlib import Path

from rdflib import Graph, Namespace, URIRef

ROOT = Path(__file__).resolve().parents[1]
CORE = Namespace("http://proethica.org/ontology/core#")
PROETH = Namespace("http://proethica.org/ontology/intermediate#")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def role_evidence(graph, uri):
    """Only the role and its bearer links are relevant to this part of the comparison."""
    role = URIRef(uri)
    bearers = sorted(str(agent) for agent in graph.subjects(CORE.hasRole, role))
    if not bearers or not any(str(v).strip() for v in graph.objects(role, PROETH.textReferences)):
        return None
    values = sorted((predicate.n3(), value.n3()) for predicate, value in graph.predicate_objects(role))
    return digest(json.dumps([bearers, values]).encode())


def compare(review, findings, fingerprints, rule):
    current = {}
    for case, uri, message in findings:
        current.setdefault(uri, []).append((case, message))
    result = []
    for uri in sorted(set(review["roles"]) | set(current)):
        saved = review["roles"].get(uri)
        entries = current.get(uri, [])
        if not entries:
            result.append(dict(case=saved["case"], uri=uri, status="Absent"))
            continue
        for case, message in entries:
            if saved is None:
                status = "New"
            elif (len(entries) != 1 or saved["case"] != case or saved["message"] != message
                  or review["rule"] != rule or not fingerprints.get(uri)
                  or saved["evidence"] != fingerprints[uri]):
                status = "Recheck"
            else:
                status = "Reviewed"
            result.append(dict(case=case, uri=uri, status=status, message=message))
    return sorted(result, key=lambda row: int(row["case"]))


def inspect(inventory, validation, ontology_dir):
    findings, fingerprints = [], {}
    for row in inventory:
        case = row["case"]
        versions = row["versions"]
        report = json.loads((validation / f"{case}.json").read_text())["after"]
        path = ontology_dir / f"proethica-case-{case}.ttl"
        data = path.read_bytes()
        if report["sha"] != versions["graph"] or digest(data) != report["sha"]:
            raise ValueError(f"Stale graph or validation report for {case}")
        flags = [(case, uri, message) for shape, uri, message in report["violations"]
                 if shape == "RoleArchetypeShape"]
        if not flags:
            continue
        graph = Graph().parse(data=data, format="turtle")
        for _, uri, _ in flags:
            evidence = role_evidence(graph, uri)
            if evidence:
                fingerprints[uri] = dict(source=versions["source"], hierarchy=versions["roles"],
                                         role=evidence)
        findings.extend(flags)
    return findings, fingerprints


def rule_hash(ontserve):
    path = ontserve / "validation/shapes/engineering-shapes.ttl"
    return digest(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--validation", required=True, type=Path)
    parser.add_argument("--ontserve", type=Path, default=ROOT.parent / "OntServe")
    parser.add_argument("--review", type=Path, default=ROOT / "data/reviews/role-warnings.json")
    args = parser.parse_args()
    review = json.loads(args.review.read_text())
    inventory = json.loads(args.inventory.read_text())
    if len({row["case"] for row in inventory}) != len(inventory):
        parser.error("Duplicate case in the current inventory")
    results = compare(review, *inspect(inventory, args.validation, args.ontserve / "ontologies"),
                      rule_hash(args.ontserve))
    print(json.dumps(results, indent=2))
    return int(any(row["status"] != "Reviewed" for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
