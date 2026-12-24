"""Inventory reader paths and joint conduct for a source review. Never edit case data."""

import argparse
import hashlib
import json
from pathlib import Path

from rdflib import Graph, Namespace, RDF

ROOT = Path(__file__).resolve().parents[1]
CORE = Namespace("http://proethica.org/ontology/core#")


def joint_actions(graph, case):
    """Group by action before comparing duty bearers. Keep the individual edges."""
    def names(items):
        return sorted(str(item).removeprefix(str(case)) for item in items)

    rows = []
    for action in sorted(set(graph.subjects(RDF.type, CORE.Action))):
        if not str(action).startswith(str(case)):
            continue
        performers = set(graph.objects(action, CORE.isPerformedBy))
        if len(performers) < 2:
            continue
        links = []
        accounted = set()
        for relation in ("fulfillsObligation", "violatesObligation"):
            for duty in sorted(set(graph.objects(action, CORE[relation]))):
                bearers = set(graph.objects(duty, CORE.obligatedParty))
                accounted.update(bearers)
                links.append({
                    "relation": relation, "duty": names([duty])[0],
                    "bearers": names(bearers),
                    "no_common_actor": not bool(performers & bearers),
                })
        rows.append({
            "action": names([action])[0], "performers": names(performers),
            "links": links,
            # No recorded outcome is different from an outcome omitting an actor.
            "outside_linked_duties": names(performers - accounted) if links else None,
        })
    return rows


def inventory(reader_file, ontology_dir):
    reader = reader_file.read_bytes()
    data = json.loads(reader)
    key = reader_file.stem
    if str(data["case_id"]) != key or not key.isdigit():
        raise ValueError(f"Case identifier mismatch in {reader_file}")
    ttl = (ontology_dir / f"proethica-case-{key}.ttl").read_bytes()
    graph = Graph().parse(data=ttl, format="turtle")
    case = Namespace(f"http://proethica.org/ontology/case/{key}#")
    if not any(str(subject).startswith(str(case)) for subject in graph.subjects()):
        raise ValueError(f"No Case {key} subjects in the supplied graph")
    links = []
    for label, _, fragment in data["participants"]:
        links.append(["narrative", label, fragment])
    for name, argument in data["arguments"].items():
        for label, fragment in [argument["duty"], *argument.get("related_entities", [])]:
            links.append([name, label, fragment])
    paths = [
        [i, name] for i, decision in enumerate(data["moments"], 1)
        for name in decision["arguments"] + decision.get("related_arguments", [])
    ]
    return {
        "case": key, "ber": data["ber"],
        "versions": {
            "source": data["source_sha256"],
            "reader": hashlib.sha256(reader).hexdigest(),
            "graph": hashlib.sha256(ttl).hexdigest(),
        },
        "paths": paths, "links": links,
        "missing": sorted({frag for _, _, frag in links
                           if (case[frag], RDF.type, None) not in graph}),
        "arguments": list(data["arguments"]),
        "joint_actions": joint_actions(graph, case),
    }


def review_status(row, record):
    """Require human evidence for this version. Structural checks cannot approve it."""
    if row["missing"]:
        return "Open"
    if not record:
        return "Pending"
    if record.get("case") != row["case"] or record.get("versions") != row["versions"]:
        return "Recheck"
    if record.get("open"):
        return "Open"
    notes = record.get("evidence", {})
    if set(notes) != set(row["arguments"]):
        return "Incomplete"
    required = [*notes.values(), record.get("relationships"), record.get("reader"),
                record.get("judgment")]
    for action in row["joint_actions"]:
        if action["outside_linked_duties"] or any(x["no_common_actor"] for x in action["links"]):
            required.append(record.get("actor_review", {}).get(action["action"]))
    if not all(isinstance(s, str) and s.strip() for s in required):
        return "Incomplete"
    if record.get("open") != [] or record.get("verified") is not True:
        return "Incomplete"
    return "Verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", type=int, help="Default to all reviewed opinions")
    parser.add_argument("--ontology-dir", type=Path, default=ROOT.parent / "OntServe/ontologies")
    parser.add_argument("--records", type=Path, help="Directory of separate human reviews")
    parser.add_argument("--require-verified", action="store_true", help="Fail for any open review")
    args = parser.parse_args()
    folder = ROOT / "data/reviews/narrative"
    files = ([folder / f"{k}.json" for k in args.cases] if args.cases
             else sorted(folder.glob("*.json"), key=lambda f: int(f.stem)))
    if not files:
        parser.error("No reviewed opinions found")
    rows = []
    for path in files:
        row = inventory(path, args.ontology_dir)
        note = args.records / path.name if args.records else None
        record = json.loads(note.read_text()) if note and note.exists() else None
        row["status"] = review_status(row, record)
        rows.append(row)
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    if args.require_verified and any(row["status"] != "Verified" for row in rows):
        raise SystemExit("The supporting link review is incomplete.")


if __name__ == "__main__":
    main()
