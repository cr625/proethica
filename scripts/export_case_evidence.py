"""Export the reviewed fact-to-individual links for the case readers.

Run with the directory of checked Board analyses, the saved opinion directory
and the OntServe checkout. Only the presentation files under data/ are written.
The review notes, extraction history and proposed answers stay out of them.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import OWL, PROV

CASES = Namespace("http://proethica.org/ontology/cases#")
CORE = Namespace("http://proethica.org/ontology/core#")
PROETH = Namespace("http://proethica.org/ontology/intermediate#")


def case_evidence(record, opinion, graph):
    cid = int(record["case_id"])
    ns = Namespace(f"http://proethica.org/ontology/case/{cid}#")
    if sha256(opinion).hexdigest() != record["source_text_sha256"]:
        raise ValueError(f"Case {cid} has a different source text")
    original = opinion.decode()
    sources = {str(u) for u in graph.objects(None, PROV.wasDerivedFrom)
               if isinstance(u, URIRef) and urlsplit(u).hostname in ("nspe.org", "www.nspe.org")
               and urlsplit(u).scheme == "https"}
    if len(sources) != 1:
        raise ValueError(f"Check the source of case {cid}")

    def individual(item):
        key = item["id"]
        if not (re.fullmatch(r"[\w.-]+", key) and ns[key] == URIRef(item["uri"])
                and (ns[key], RDF.type, OWL.NamedIndividual) in graph
                and (ns[key], RDFS.label, Literal(item["label"])) in graph):
            raise ValueError(f"Check the individual {item['uri']} in case {cid}")
        return {"fragment": key, "label": item["label"]}

    answers = {}
    for edit in record["edits"]:
        label = edit["label"]
        answer = ns[label]
        resolution = URIRef(edit["subject"])
        data = edit["proposed"]
        if not (label not in answers and str(resolution).startswith(ns)
                and (resolution, CASES.describesResolutionOf, answer) in graph
                and str(graph.value(answer, PROETH.conclusionType)) == "board_explicit"
                and str(graph.value(answer, PROETH.conclusionText)) == data["conclusion_text"]
                and str(graph.value(resolution, RDFS.comment)) == data["resolution_narrative"]
                and [p["label"] for p in edit["selected"]] == data["determinative_principles"]
                and [f["text"] for f in edit["facts"]] == data["determinative_facts"]):
            raise ValueError(f"Review and ontology disagree for {answer}")
        principles = [individual(p) for p in edit["selected"]]
        if any((ns[p["fragment"]], RDF.type, CORE.Principle) not in graph for p in principles):
            raise ValueError(f"Check the principles for {answer}")
        facts = {}
        for item in edit["facts"]:
            text, quote = item["text"], item["quote"]
            if not text or text in facts or not quote or quote not in original:
                raise ValueError(f"Check the fact and its passage for {answer}")
            target = individual(item["entity"])
            # Document anchor only. A single individual can support several statements.
            key = f"{answer}\n{target['fragment']}\n{text}"
            anchor = "fact-" + sha256(key.encode()).hexdigest()[:16]
            facts[text] = dict(target, quote=quote, anchor=anchor)
        basis = data["conclusion_text"] + "\n" + data["resolution_narrative"]
        answers[label] = dict(resolution=str(resolution).split("#")[1],
                              basis=sha256(basis.encode()).hexdigest(),
                              principles=principles, facts=facts)
    return dict(case=cid, number=record["ber"], source=sources.pop(), answers=answers)


def add_candidates(records):
    """Local sentence similarity gives suggestions only. Never use it to assign an IRI."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    import numpy as np
    from sentence_transformers import SentenceTransformer

    facts = [(record, text, fact) for record in records for entry in record["answers"].values()
             for text, fact in entry["facts"].items()]
    encoder = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2",
                                  local_files_only=True, device="cpu")
    vec = encoder.encode([text for _, text, _ in facts], normalize_embeddings=True)
    scores = vec @ vec.T
    for row, (record, _, fact) in enumerate(facts):
        seen = {record["case"]}
        for j in np.argsort(-scores[row]):
            if scores[row, j] < 0.60 or len(seen) >= 4:
                break
            other, text, match = facts[j]
            if other["case"] not in seen:
                seen.add(other["case"])
                fact.setdefault("similar", []).append(dict(
                    case=other["case"], number=other["number"], text=text,
                    fragment=match["fragment"], anchor=match["anchor"],
                    score=round(float(scores[row, j]), 2)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checked", type=Path)
    parser.add_argument("opinions", type=Path)
    parser.add_argument("ontserve", type=Path)
    parser.add_argument("--similar", action="store_true", help="Include local MiniLM candidates")
    args = parser.parse_args()
    records = []
    for file in sorted(args.checked.glob("[0-9]*.json")):
        record = json.loads(file.read_text())
        cid = int(record["case_id"])
        if str(cid) != file.stem:
            raise ValueError(f"Case mismatch in {file}")
        opinion = args.opinions / f"case-{cid}" / Path(record["opinion"]).name
        graph = Graph().parse(args.ontserve / "ontologies" / f"proethica-case-{cid}.ttl")
        records.append(case_evidence(record, opinion.read_bytes(), graph))
    if not records:
        parser.error("No checked cases found")
    if args.similar:
        add_candidates(records)
    output = args.ontserve / "data" / "proethica-case-evidence"
    output.mkdir(mode=0o700, exist_ok=True)
    for record in records:
        target = output / f"{record['case']}.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        temp.replace(target)
    print(f"Exported display references for {len(records)} cases to {output}")


if __name__ == "__main__":
    main()
