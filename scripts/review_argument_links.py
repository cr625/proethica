"""Inventory reader paths and joint conduct for a source review. Never edit case data."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from itertools import chain
from pathlib import Path

from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, SKOS, URIRef
from rdflib.namespace import PROV

ROOT = Path(__file__).resolve().parents[1]
CORE = Namespace("http://proethica.org/ontology/core#")
CASES = Namespace("http://proethica.org/ontology/cases#")
PROETH = Namespace("http://proethica.org/ontology/intermediate#")


def board_evidence(graph, case, key, document):
    """Check the evidence a reader should see, including links the renderer would omit."""
    issues = []
    result = dict(answers=0, facts=0, principles=0, issues=issues)
    if not isinstance(document, dict) or document.get("case") != int(key):
        issues.append("Missing or mismatched case evidence")
        return result
    source = document.get("source")
    if not isinstance(source, str) or not re.match(r"https://(?:www\.)?nspe\.org/", source):
        issues.append("Missing or invalid NSPE opinion source")
        return result
    entries = document.get("answers")
    if not isinstance(entries, dict) or not entries:
        issues.append("Missing Board answers")
        return result
    expected = {str(u).removeprefix(str(case))
                for u in graph.subjects(RDF.type, CASES.EthicalConclusion)
                if str(u).startswith(str(case))
                and str(graph.value(u, PROETH.conclusionType)) == "board_explicit"}
    for name in sorted(expected ^ entries.keys()):
        issues.append(f"{name} differs between the Board answers and the evidence file")

    for name in sorted(expected & entries.keys()):
        result["answers"] += 1
        row = entries[name]
        answer = case[name]
        resolutions = {u for u in graph.subjects(CASES.describesResolutionOf, answer)
                       if str(u).startswith(str(case)) and (u, RDF.type, CASES.ResolutionPattern) in graph}
        if (not isinstance(row, dict) or not isinstance(row.get("resolution"), str)
                or resolutions != {case[row["resolution"]]}):
            issues.append(f"{name} has no unique matching explanation")
            continue
        resolution, = resolutions
        text = graph.value(answer, PROETH.conclusionText)
        narrative = graph.value(resolution, RDFS.comment)
        basis = hashlib.sha256(f"{text}\n{narrative}".encode()).hexdigest()
        if not text or not narrative or row.get("basis") != basis:
            issues.append(f"{name} has stale conclusion or explanation text")

        derivation = case[f"analysis_provenance_{row['resolution']}_explanation"]
        sources = set(graph.objects(derivation, PROV.wasDerivedFrom))
        if ((derivation, RDF.type, PROV.Derivation) not in graph
                or resolution not in sources or URIRef(source) not in sources
                or not any(graph.objects(derivation, PROV.value))):
            issues.append(f"{name} lacks a derivation linking the explanation, opinion and passages")

        facts, principles = row.get("facts"), row.get("principles")
        if not isinstance(facts, dict) or not isinstance(principles, list):
            issues.append(f"{name} lacks a fact or principle list")
            continue
        result["facts"] += len(facts)
        result["principles"] += len(principles)
        # Extra sources can document a duty or a condition outside the displayed selection.
        for sentence, item in chain(facts.items(), ((None, p) for p in principles)):
            fragment = item.get("fragment") if isinstance(item, dict) else None
            if not isinstance(fragment, str) or not re.fullmatch(r"[\w.-]+", fragment):
                issues.append(f"{name} has an invalid evidence identifier")
                continue
            target = case[fragment]
            if ((target, RDF.type, OWL.NamedIndividual) not in graph
                    or (target, RDFS.label, Literal(item.get("label", ""))) not in graph):
                issues.append(f"{name} has a missing or mislabeled target {fragment}")
            if sentence is None:
                if (target, RDF.type, CORE.Principle) not in graph:
                    issues.append(f"{name} cites {fragment} without a Principle type")
            else:
                anchor = hashlib.sha256(f"{answer}\n{fragment}\n{sentence}".encode()).hexdigest()[:16]
                if not item.get("quote") or item.get("anchor") != f"fact-{anchor}":
                    issues.append(f"{name} has a missing quotation or stale anchor for {fragment}")
            if target not in sources:
                issues.append(f"{name} lacks provenance for {fragment}")
    return result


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


def shared_classes(ontology_dir):
    """Read the same shared vocabulary for every case in this run."""
    graph = Graph()
    for name in ("core", "intermediate", "intermediate-extended", "cases"):
        path = ontology_dir / f"proethica-{name}.ttl"
        if path.exists():
            graph.parse(path, format="turtle")
    return graph


def class_evidence(graph, case, links, vocabulary):
    """Collect class meanings for the reviewer and flag ambiguous explanations."""
    types = {}
    classes = {}
    descriptions = defaultdict(set)
    labels = defaultdict(set)
    definition = URIRef("http://purl.obolibrary.org/obo/IAO_0000115")
    for part, label, fragment in links:
        labels[part, " ".join(label.casefold().split())].add(fragment)
        if fragment in types:
            continue
        entity = case[fragment]
        assigned = set(graph.objects(entity, RDF.type)) - {OWL.NamedIndividual}
        types[fragment] = sorted(map(str, assigned))
        for term in assigned:
            if str(term) in classes:
                continue
            # Some roles are defined only in the opinion's ontology. Never
            # substitute a case definition for a shared class, even a stub.
            local = ((term, None, None) not in vocabulary
                     and (term, RDF.type, OWL.Class) in graph
                     and any(str(v).strip() for v in graph.objects(term, RDFS.label))
                     and any(isinstance(v, URIRef) for v in graph.objects(term, RDFS.subClassOf)))
            source = graph if local else vocabulary
            classes[str(term)] = {
                **({"source": "case"} if local else {}),
                "labels": sorted(str(v) for v in source.objects(term, RDFS.label)),
                "definitions": sorted({str(v) for p in (SKOS.definition, definition, RDFS.comment)
                                       for v in source.objects(term, p) if str(v).strip()}),
                "parents": sorted(str(v) for v in source.objects(term, RDFS.subClassOf)
                                  if isinstance(v, URIRef)),
            }
        for pred in (SKOS.definition, RDFS.comment):
            for value in graph.objects(entity, pred):
                if str(value).strip():
                    descriptions[" ".join(str(value).casefold().split())].add(fragment)
    return {
        "types": types, "classes": classes,
        "undefined": sorted(uri for uri, info in classes.items() if not info["definitions"]),
        "ambiguous_labels": sorted([part, label, sorted(names)] for (part, label), names in labels.items()
                                   if len(names) > 1),
        "shared_descriptions": sorted({tuple(sorted(names)) for names in descriptions.values()
                                       if len(names) > 1}),
    }


def role_hierarchy(graph, vocabulary):
    """Collect named role paths, including those reached through a case agent.

    The case fingerprint covers local assertions. A shared parent can change
    without changing a case file or any directly linked class.
    """
    roles = set(graph.subjects(RDF.type, CORE.Role)) | set(graph.objects(None, CORE.hasRole))
    pending = {kind for role in roles for kind in graph.objects(role, RDF.type)
               if isinstance(kind, URIRef) and kind != OWL.NamedIndividual}
    result = {}
    while pending:
        term = pending.pop()
        if str(term) in result:
            continue
        parents = {parent for source in (graph, vocabulary)
                   for parent in source.objects(term, RDFS.subClassOf)
                   if isinstance(parent, URIRef)}
        result[str(term)] = {
            "parents": sorted(map(str, parents)),
            "text": {
                str(predicate): sorted(str(value) for value in vocabulary.objects(term, predicate))
                for predicate in (RDFS.label, RDFS.comment, SKOS.definition, SKOS.scopeNote,
                                  SKOS.editorialNote)
                if (term, predicate, None) in vocabulary
            },
        }
        pending.update(parents)
    return result


def inventory(reader_file, ontology_dir, vocabulary=None, evidence_dir=None):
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
    if vocabulary is None:
        vocabulary = shared_classes(ontology_dir)
    evidence = class_evidence(graph, case, links, vocabulary)
    evidence["role_hierarchy"] = role_hierarchy(graph, vocabulary)
    definitions = json.dumps(evidence["classes"], sort_keys=True).encode()
    roles = json.dumps(evidence["role_hierarchy"], sort_keys=True).encode()
    row = {
        "class_evidence": evidence,
        "case": key, "ber": data["ber"],
        "versions": {
            "classes": hashlib.sha256(definitions).hexdigest(),
            "roles": hashlib.sha256(roles).hexdigest(),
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
    if evidence_dir is not None or (None, RDF.type, CASES.EthicalConclusion) in graph:
        path = (evidence_dir or ontology_dir.parent / "data/proethica-case-evidence") / reader_file.name
        raw = path.read_bytes() if path.is_file() else b""
        row["versions"]["evidence"] = hashlib.sha256(raw).hexdigest()
        try:
            document = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            document = None
        row["board_evidence"] = board_evidence(graph, case, key, document)
    return row


def review_status(row, record):
    """Require human evidence for this version. Structural checks cannot approve it."""
    if row["missing"] or row.get("board_evidence", {}).get("issues"):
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
    evidence = row["class_evidence"]
    if evidence["undefined"] or not all(evidence["types"].values()):
        return "Open"
    required = [*notes.values(), record.get("class_review"), record.get("relationships"), record.get("reader"),
                record.get("judgment")]
    if evidence["ambiguous_labels"] or evidence["shared_descriptions"]:
        required.append(record.get("distinctions"))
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
    parser.add_argument("--evidence-dir", type=Path, help="Directory of OntServe case evidence files")
    parser.add_argument("--records", type=Path, help="Directory of separate human reviews")
    parser.add_argument("--require-verified", action="store_true", help="Fail for any open review")
    args = parser.parse_args()
    folder = ROOT / "data/reviews/narrative"
    files = ([folder / f"{k}.json" for k in args.cases] if args.cases
             else sorted(folder.glob("*.json"), key=lambda f: int(f.stem)))
    if not files:
        parser.error("No reviewed opinions found")
    rows = []
    vocabulary = shared_classes(args.ontology_dir)
    evidence_dir = args.evidence_dir or args.ontology_dir.parent / "data/proethica-case-evidence"
    for path in files:
        row = inventory(path, args.ontology_dir, vocabulary, evidence_dir)
        note = args.records / path.name if args.records else None
        record = json.loads(note.read_text()) if note and note.exists() else None
        row["status"] = review_status(row, record)
        rows.append(row)
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    if args.require_verified and any(row["status"] != "Verified" for row in rows):
        raise SystemExit("The supporting link review is incomplete.")


if __name__ == "__main__":
    main()
