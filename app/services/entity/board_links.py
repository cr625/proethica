"""Read-only links from the Step 4 Board analysis to OntServe case individuals."""
from hashlib import sha256
import json
import logging
import re
from urllib.parse import quote

from rdflib import Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import OWL, SKOS

from app.services.entity.committed_case_graph import load_case_graph
from app.services.entity.unified_entity_resolver import UnifiedEntityResolver
from app.services.ontserve.ontserve_config import get_ontserve_base_path

logger = logging.getLogger(__name__)
PRINCIPLE = URIRef("http://proethica.org/ontology/core#Principle")
RESOLVES = URIRef("http://proethica.org/ontology/cases#describesResolutionOf")


def _review(case_id):
    try:
        path = get_ontserve_base_path() / "data" / "proethica-case-evidence" / f"{case_id}.json"
        record = json.loads(path.read_text())
        if isinstance(record, dict) and record.get("case") == case_id:
            return record["answers"]
    except FileNotFoundError:
        pass
    except (KeyError, OSError, ValueError):
        logger.warning("Cannot read the reviewed links for case %s", case_id, exc_info=True)
    return {}


def board_links(case_id, view):
    """Keep the shared study view unchanged. Link only explicit Board analyses."""
    try:
        graph = load_case_graph(case_id)
    except FileNotFoundError:
        return []
    except Exception:
        logger.warning("Cannot read the case ontology for %s", case_id, exc_info=True)
        return []
    ns = Namespace(f"http://proethica.org/ontology/case/{case_id}#")
    reviewed = _review(case_id)
    case_path = f"/ontology/proethica-case-{case_id}#section-conclusions"

    def path_for(uri):
        if (str(uri).startswith(ns) and (uri, RDF.type, OWL.NamedIndividual) in graph):
            path = UnifiedEntityResolver.compute_ontserve_path(str(uri))
            if path:
                return quote(path, safe="/") + "?view=case"
        return None

    def principle(label):
        # Only a single exact label of a Principle in this case identifies it.
        choices = {p for p in graph.subjects(RDFS.label, Literal(label))
                   if (p, RDF.type, PRINCIPLE) in graph and str(p).startswith(ns)}
        return path_for(choices.pop()) if len(choices) == 1 else None

    def fact(item):
        if not isinstance(item, dict) or not re.fullmatch(r"[\w.-]+", item.get("fragment", "")):
            return None
        uri = ns[item["fragment"]]
        anchor = item.get("anchor", "")
        if ((uri, RDFS.label, Literal(item.get("label", ""))) in graph
                and re.fullmatch(r"fact-[a-f0-9]{16}", anchor)):
            path = path_for(uri)
            if path:
                return f"{path}#{anchor}"
        return None

    # Key by the full chip content, never split on punctuation. Identical
    # displays with different destinations are ambiguous and stay case links.
    groups = {}
    for question in (view or {}).get("board_questions", []):
        for conclusion in question["linked_conclusions"]:
            res = conclusion.get("resolution")
            if conclusion["conclusion_type"] != "board" or not res:
                continue
            label = conclusion["label"]
            record = reviewed.get(label, {})
            basis = conclusion["text"] + "\n" + res["resolution_narrative"]
            verified = (record.get("basis") == sha256(basis.encode()).hexdigest()
                        and (ns[record["resolution"]], RESOLVES, ns[label]) in graph)
            facts = record["facts"] if verified else {}
            fallback = (f"/ontology/proethica-case-{case_id}#conclusion-{label}"
                        if re.fullmatch(r"Conclusion_\d+", label) and path_for(ns[label]) else case_path)
            for title, field in (("Determinative facts", "determinative_facts"),
                                 ("Determinative principles", "determinative_principles")):
                values = res[field]
                if not values or not all(isinstance(x, str) for x in values):
                    continue
                links = []
                for text in values:
                    item = facts.get(text)
                    url = fact(item) if field == "determinative_facts" else principle(text)
                    target = ""
                    if url and field == "determinative_facts":
                        # Preserve the verified anchor even when the event title is qualified.
                        labels = {str(value) for value in graph.objects(ns[item["fragment"]], SKOS.prefLabel)
                                  if isinstance(value, Literal) and str(value).strip()}
                        target = labels.pop() if len(labels) == 1 else item["label"]
                    links.append(dict(text=text, path=url or fallback, target=target, case_link=not url))
                key = (title, "; ".join(values))
                if key in groups and groups[key] != links:
                    links = [dict(text=text, path=case_path, target="", case_link=True) for text in values]
                groups[key] = links
    return [dict(title=key[0], content=key[1], links=links) for key, links in groups.items()]
