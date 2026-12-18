"""Curated defeasibility layers, replayed without a model call.

A curated layer holds a case's defeasibility edges as a review settled them
against the Board's own text, together with any Obligation or State
individuals those edges need that extraction did not produce. It is stored as
the case's active defeasibility record in extraction_prompts (concept_type
'defeasibility_edges', section 'synthesis', llm_model 'curation:<review>'),
with the layer as JSON in raw_response. The derivation nodes of the replayed
edges name that record through prov:wasGeneratedBy, as they name the model
record of an extracted layer.

apply_defeasibility_edges replays an active curated record instead of calling
the extractor. A recommit regenerates the case TTL from the working store and
derives the layer again, so the replay is what keeps reviewed edges, and the
individuals added for them, across recommits. When a name in the record no
longer resolves (a later extraction renamed or dropped an individual), the
replay writes nothing and reports curated_unresolved: a reviewed layer is not
replaced by model output without an explicit override. A reset of the case
keeps its curated records (delete_uncurated_records), so the commit after a
new extraction replays the layer as well.

Payload, schema proethica-curated-defeasibility/1::

    {"schema": "proethica-curated-defeasibility/1",
     "review": "<review id>",
     "basis": "<how the layer was settled>",
     "edges": [{"predicate": "prevailsOver", "subject": "<local name>",
                "object": "<local name>", "section": "discussion",
                "quote": "<verbatim Board text>"}],
     "new_individuals": [
        {"local_name": "...", "category": "Obligation", "label": "...",
         "types": ["FaithfulAgentObligation"], "statement": "...",
         "case_context": "...", "temporal_scope": "...",
         "compliance_status": "...", "obligated_party": "<Agent local name>",
         "board_quotes": [{"section": "discussion", "quote": "..."}]},
        {"local_name": "...", "category": "State", "label": "...",
         "types": ["..."], "definition": "...",
         "activates": ["<Obligation local name>"],
         "board_quotes": [{"section": "...", "quote": "..."}]}]}

A competesWith pair is listed once and closed symmetrically on replay, as the
extractor closes it. An empty edge list is a valid layer: the review found no
competition that the Board resolves or leaves open, and the replay leaves the
case without trio edges.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, SKOS, XSD

from .defeasibility_pipeline import (
    PROETH, PROETH_CORE, PROV_RECORD_BASE,
    add_edges_to_graph, count_edges, extraction_record_iri, remove_defeasibility_layer,
)
from .schemas import DefeasibilityEdge

logger = logging.getLogger(__name__)

SCHEMA = "proethica-curated-defeasibility/1"
CURATION_MODEL_PREFIX = "curation:"
BOARD_SECTIONS = ("facts", "questions", "discussion", "conclusions", "dissent")
PROETH_PROV = Namespace("http://proethica.org/provenance#")

_TRIO = ("competesWith", "prevailsOver", "defeasibleUnder")
_LOCAL_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_\-.]*$")
# Fields of an added Obligation written as literals: payload key, predicate,
# and the field name the synthesisLiteral marker carries (the commit marks
# model-written literals the same way).
_OBLIGATION_LITERALS = (
    ("statement", PROETH.obligationStatement, "obligationStatement"),
    ("case_context", PROETH.caseContext, "caseContext"),
    ("temporal_scope", PROETH.temporalScope, "temporalScope"),
    ("compliance_status", PROETH.complianceStatus, "complianceStatus"),
)
# Every predicate the replay writes on an added individual; a replay first
# clears these, so replaying twice leaves one copy.
_INDIVIDUAL_PREDICATES = (
    RDF.type, RDFS.label, SKOS.definition, PROETH.textReferences,
    PROETH_CORE.obligatedParty, PROETH_CORE.activatesObligation,
    PROV.wasGeneratedBy, PROV.generatedAtTime, PROETH_PROV.synthesisLiteral,
) + tuple(pred for _key, pred, _name in _OBLIGATION_LITERALS)


class CuratedPayloadError(ValueError):
    """A curated payload that breaks the schema or the layer invariants."""


class CuratedCheckFailed(RuntimeError):
    """The active record could not be read, so whether it is curated is unknown."""


@dataclass(frozen=True)
class CuratedRecord:
    record_id: int
    payload: Dict[str, Any]


def case_namespace(case_id: int) -> str:
    return f"http://proethica.org/ontology/case/{int(case_id)}#"


# ---------------------------------------------------------------------------
# Payload checks
# ---------------------------------------------------------------------------

def _quote_problems(where: str, quote: Any) -> List[str]:
    if not isinstance(quote, dict):
        return [f"{where}: a quote must be an object with section and quote"]
    out = []
    if quote.get("section") not in BOARD_SECTIONS:
        out.append(f"{where}: section {quote.get('section')!r} is not a Board section")
    if not str(quote.get("quote") or "").strip():
        out.append(f"{where}: empty quote")
    return out


def validate_payload(payload: Any) -> Dict[str, Any]:
    """Check the payload structure and the invariants of a defeasibility
    layer; return the payload. Raises CuratedPayloadError naming every
    problem found.

    Invariants: every prevailsOver pair also competes (proeth-core v2.10.25
    makes prevailsOver a subproperty of competesWith, and the layer asserts
    the pair explicitly, as extraction does); no pair prevails both ways and
    prevailsOver has no cycle; a defeasibleUnder subject is the defeated side
    of a prevailsOver; no edge relates an individual to itself."""
    if not isinstance(payload, dict):
        raise CuratedPayloadError("payload is not a JSON object")
    problems: List[str] = []
    if payload.get("schema") != SCHEMA:
        problems.append(f"schema is {payload.get('schema')!r}, expected {SCHEMA!r}")
    if not str(payload.get("review") or "").strip():
        problems.append("review is missing")
    edges = payload.get("edges")
    if not isinstance(edges, list):
        problems.append("edges must be a list")
        edges = []
    new = payload.get("new_individuals") or []
    if not isinstance(new, list):
        problems.append("new_individuals must be a list")
        new = []

    names: Set[str] = set()
    for i, n in enumerate(new):
        where = f"new_individuals[{i}]"
        if not isinstance(n, dict):
            problems.append(f"{where}: not an object")
            continue
        local = n.get("local_name")
        if not isinstance(local, str) or not _LOCAL_NAME.match(local):
            problems.append(f"{where}: local_name {local!r} is not a local name")
        elif local in names:
            problems.append(f"{where}: local_name {local} is listed twice")
        else:
            names.add(local)
        cat = n.get("category")
        if cat not in ("Obligation", "State"):
            problems.append(f"{where}: category {cat!r}")
        if not str(n.get("label") or "").strip():
            problems.append(f"{where}: label is missing")
        types = n.get("types")
        if (not isinstance(types, list) or not types
                or not all(isinstance(t, str) and _LOCAL_NAME.match(t) for t in types)):
            problems.append(f"{where}: types must list intermediate class local names")
        if cat == "Obligation":
            if not str(n.get("statement") or "").strip():
                problems.append(f"{where}: statement is missing")
            if not isinstance(n.get("obligated_party"), str) or not n["obligated_party"]:
                problems.append(f"{where}: obligated_party is missing")
        if cat == "State":
            if not str(n.get("definition") or "").strip():
                problems.append(f"{where}: definition is missing")
            if not isinstance(n.get("activates") or [], list):
                problems.append(f"{where}: activates must be a list")
        quotes = n.get("board_quotes")
        if not isinstance(quotes, list) or not quotes:
            problems.append(f"{where}: board_quotes are missing")
        else:
            for j, q in enumerate(quotes):
                problems.extend(_quote_problems(f"{where}.board_quotes[{j}]", q))

    competes: Set[frozenset] = set()
    prevails: Set[tuple] = set()
    defeasible: List[tuple] = []
    seen: Set[tuple] = set()
    for i, e in enumerate(edges):
        where = f"edges[{i}]"
        if not isinstance(e, dict):
            problems.append(f"{where}: not an object")
            continue
        pred, s, o = e.get("predicate"), e.get("subject"), e.get("object")
        if pred not in _TRIO:
            problems.append(f"{where}: predicate {pred!r}")
            continue
        if not isinstance(s, str) or not s or not isinstance(o, str) or not o:
            problems.append(f"{where}: subject and object must be local names")
            continue
        if s == o:
            problems.append(f"{where}: {s} {pred} itself")
            continue
        problems.extend(_quote_problems(where, {"section": e.get("section"),
                                                "quote": e.get("quote")}))
        key = (pred, frozenset((s, o))) if pred == "competesWith" else (pred, s, o)
        if key in seen:
            problems.append(f"{where}: {s} {pred} {o} is listed twice")
        seen.add(key)
        if pred == "competesWith":
            competes.add(frozenset((s, o)))
        elif pred == "prevailsOver":
            prevails.add((s, o))
        else:
            defeasible.append((s, o))

    for s, o in sorted(prevails):
        if frozenset((s, o)) not in competes:
            problems.append(f"{s} prevailsOver {o} has no competesWith entry for the pair")
        if (o, s) in prevails and s < o:
            problems.append(f"{s} and {o} each prevail over the other")
    losers = {o for _s, o in prevails}
    for s, o in defeasible:
        if s not in losers:
            problems.append(f"{s} defeasibleUnder {o}: {s} does not yield in any prevailsOver")
    adjacency: Dict[str, Set[str]] = {}
    for s, o in prevails:
        adjacency.setdefault(s, set()).add(o)

    def _reaches(start: str, goal: str) -> bool:
        stack, visited = list(adjacency.get(start, ())), set()
        while stack:
            node = stack.pop()
            if node == goal:
                return True
            if node not in visited:
                visited.add(node)
                stack.extend(adjacency.get(node, ()))
        return False

    for s in sorted(adjacency):
        if _reaches(s, s):
            problems.append(f"prevailsOver has a cycle through {s}")
            break

    if problems:
        raise CuratedPayloadError("; ".join(problems))
    return payload


# ---------------------------------------------------------------------------
# Record lookup and storage
# ---------------------------------------------------------------------------

def is_curated(row: Any) -> bool:
    return row is not None and str(getattr(row, "llm_model", "") or "").startswith(
        CURATION_MODEL_PREFIX)


def active_curated_record(case_id: int) -> Optional[CuratedRecord]:
    """The case's active defeasibility record when it is curated, else None.

    Outside an application context there is no record to read and None is
    returned, as for the other record lookups of the applier. A failed read,
    or a curated record that does not parse, raises CuratedCheckFailed: the
    caller then writes nothing rather than run the extractor over a case
    whose layer may have been reviewed."""
    try:
        from flask import has_app_context
    except ImportError:  # pragma: no cover - flask is a dependency of the app
        return None
    if not has_app_context():
        return None
    try:
        from app.models.extraction_prompt import ExtractionPrompt
        row = ExtractionPrompt.get_active_prompt(case_id, "defeasibility_edges", "synthesis")
    except Exception as e:  # noqa: BLE001 - reported to the caller as a failed check
        try:
            from app.models import db
            db.session.rollback()
        except Exception:  # noqa: BLE001
            pass
        raise CuratedCheckFailed(f"active record lookup failed: {e}") from e
    if not is_curated(row):
        return None
    try:
        payload = validate_payload(json.loads(row.raw_response or ""))
    except ValueError as e:
        raise CuratedCheckFailed(f"curated record {row.id} does not parse: {e}") from e
    return CuratedRecord(int(row.id), payload)


def _record_text(payload: Dict[str, Any]) -> str:
    return (
        f"Curated defeasibility layer, review {payload['review']}. "
        f"{str(payload.get('basis') or '').strip()} "
        "No model call: the edges and the individuals in raw_response were settled "
        "against the Board's text, and every commit replays them."
    ).replace("  ", " ")


def save_curated_record(case_id: int, payload: Dict[str, Any]) -> int:
    """Store the payload as the case's active defeasibility record (the prior
    active record is deactivated, as for every new extraction record) and
    return its id. Needs an application context."""
    validate_payload(payload)
    from app.models.extraction_prompt import ExtractionPrompt
    row = ExtractionPrompt.save_prompt(
        case_id=case_id,
        concept_type="defeasibility_edges",
        prompt_text=_record_text(payload),
        step_number=0,
        section_type="synthesis",
        llm_model=CURATION_MODEL_PREFIX + payload["review"],
        raw_response=json.dumps(payload, ensure_ascii=False, indent=1),
        results_summary={
            "edges_emitted": len(curated_edges(case_id, payload)),
            "curated": True,
            "new_individuals": len(payload.get("new_individuals") or []),
        },
    )
    return int(row.id)


def activate_record(case_id: int, record_id: int) -> None:
    """Make ``record_id`` the case's only active defeasibility record (used to
    put back the prior record when applying a curated layer fails)."""
    from app.models import db
    from app.models.extraction_prompt import ExtractionPrompt
    rows = ExtractionPrompt.query.filter_by(
        case_id=case_id, concept_type="defeasibility_edges", section_type="synthesis",
    ).all()
    found = False
    for row in rows:
        row.is_active = (row.id == record_id)
        found = found or row.id == record_id
    if not found:
        db.session.rollback()
        raise ValueError(f"case {case_id} has no defeasibility record {record_id}")
    db.session.commit()


def delete_uncurated_records(case_id: int) -> tuple[int, int]:
    """Delete the extraction records of a case for a reset, keeping the curated
    ones, and return how many were deleted and how many were kept.

    A curated record holds a layer settled against the Board's text, which a
    new extraction does not reproduce. Every curated record of the case is
    kept, the inactive ones with the active one; the commit after the reset
    replays the active one, or writes nothing and logs the names that no
    longer resolve. Needs an application context; the caller commits."""
    from sqlalchemy import or_

    from app.models.extraction_prompt import ExtractionPrompt
    curated = ExtractionPrompt.llm_model.startswith(CURATION_MODEL_PREFIX, autoescape=True)
    of_case = ExtractionPrompt.query.filter(ExtractionPrompt.case_id == case_id)
    kept = of_case.filter(curated).count()
    deleted = of_case.filter(or_(ExtractionPrompt.llm_model.is_(None), ~curated)).delete(
        synchronize_session="fetch")
    return deleted, kept


# ---------------------------------------------------------------------------
# Graph side
# ---------------------------------------------------------------------------

def curated_edges(case_id: int, payload: Dict[str, Any]) -> List[DefeasibilityEdge]:
    """The payload edges as DefeasibilityEdge objects, competesWith closed
    symmetrically. Each carries its Board quote and section (source field
    'boardtext') and confidence 1.0, the confidence of a signed-off edge."""
    ns = case_namespace(case_id)
    out: List[DefeasibilityEdge] = []
    for e in payload.get("edges") or []:
        common = dict(source_field="boardtext", source_text=e["quote"],
                      source_section=e["section"], confidence=1.0)
        out.append(DefeasibilityEdge(predicate=e["predicate"], subject_iri=ns + e["subject"],
                                     object_iri=ns + e["object"], **common))
        if e["predicate"] == "competesWith":
            out.append(DefeasibilityEdge(predicate="competesWith", subject_iri=ns + e["object"],
                                         object_iri=ns + e["subject"], **common))
    return out


def _generated_by_a_record(g: Graph, iri: URIRef) -> bool:
    """True for an individual an earlier replay added: it names an
    extraction_prompts record through prov:wasGeneratedBy. Extracted
    individuals carry a literal there."""
    return any(isinstance(o, URIRef) and str(o).startswith(PROV_RECORD_BASE)
               for o in g.objects(iri, PROV.wasGeneratedBy))


def unresolved_references(g: Graph, case_id: int, payload: Dict[str, Any]) -> List[str]:
    """Names the payload uses that the graph does not carry as the needed kind,
    counting the payload's own added individuals as present. Empty when the
    layer can be written."""
    ns = case_namespace(case_id)
    added = {n["local_name"]: n["category"] for n in payload.get("new_individuals") or []}
    missing: List[str] = []

    def _is(local: str, category: str) -> bool:
        if local in added:
            return added[local] == category
        return (URIRef(ns + local), RDF.type, PROETH_CORE[category]) in g

    for n in payload.get("new_individuals") or []:
        iri = URIRef(ns + n["local_name"])
        if (iri, None, None) in g and not _generated_by_a_record(g, iri):
            missing.append(f"{n['local_name']}: an extracted individual already has this name")
        if n["category"] == "Obligation":
            party = n["obligated_party"]
            if (URIRef(ns + party), RDF.type, PROETH_CORE.Agent) not in g:
                missing.append(f"{party}: not an Agent of the case "
                               f"(obligated party of {n['local_name']})")
        for target in n.get("activates") or []:
            if not _is(target, "Obligation"):
                missing.append(f"{target}: not an Obligation of the case "
                               f"(activated by {n['local_name']})")
    for e in payload.get("edges") or []:
        if not _is(e["subject"], "Obligation"):
            missing.append(f"{e['subject']}: not an Obligation of the case")
        want = "State" if e["predicate"] == "defeasibleUnder" else "Obligation"
        if not _is(e["object"], want):
            missing.append(f"{e['object']}: not a {want} of the case")
    return list(dict.fromkeys(missing))


def write_curated_individuals(g: Graph, case_id: int, payload: Dict[str, Any],
                              record_iri: Optional[URIRef], generated_at: str) -> int:
    """Write the payload's added individuals into the graph (an earlier copy is
    replaced) and declare their type classes the way the commit declares the
    classes of extracted individuals. Returns the number written."""
    ns = case_namespace(case_id)
    count = 0
    for n in payload.get("new_individuals") or []:
        iri = URIRef(ns + n["local_name"])
        category = PROETH_CORE[n["category"]]
        for pred in _INDIVIDUAL_PREDICATES:
            g.remove((iri, pred, None))
        g.add((iri, RDF.type, OWL.NamedIndividual))
        g.add((iri, RDF.type, category))
        for local in n["types"]:
            cls = PROETH[local]
            g.add((iri, RDF.type, cls))
            if (cls, RDF.type, OWL.Class) not in g:
                g.add((cls, RDF.type, OWL.Class))
                g.add((cls, RDFS.subClassOf, category))
        g.add((iri, RDFS.label, Literal(n["label"])))
        if n["category"] == "Obligation":
            g.add((iri, SKOS.definition, Literal(n["statement"])))
            for key, pred, field_name in _OBLIGATION_LITERALS:
                value = str(n.get(key) or "").strip()
                if value:
                    g.add((iri, pred, Literal(value)))
                    g.add((iri, PROETH_PROV.synthesisLiteral, Literal(field_name)))
            g.add((iri, PROETH_CORE.obligatedParty, URIRef(ns + n["obligated_party"])))
        else:
            g.add((iri, SKOS.definition, Literal(n["definition"])))
            for target in n.get("activates") or []:
                g.add((iri, PROETH_CORE.activatesObligation, URIRef(ns + target)))
        for q in n["board_quotes"]:
            g.add((iri, PROETH.textReferences, Literal(q["quote"])))
        if record_iri is not None:
            g.add((iri, PROV.wasGeneratedBy, record_iri))
        g.add((iri, PROV.generatedAtTime, Literal(generated_at, datatype=XSD.dateTime)))
        count += 1
    return count


def remove_curated_individuals(g: Graph, case_id: int, payload: Dict[str, Any]) -> int:
    """Remove the individuals an earlier replay added for ``payload``, and every
    triple that names them, before a model run overrides the curated layer.
    An extracted individual of the same name is never removed."""
    ns = case_namespace(case_id)
    removed = 0
    for n in payload.get("new_individuals") or []:
        iri = URIRef(ns + n["local_name"])
        if (iri, None, None) not in g or not _generated_by_a_record(g, iri):
            continue
        g.remove((iri, None, None))
        g.remove((None, None, iri))
        removed += 1
    return removed


def replay_curated_layer(g: Graph, case_id: int, ttl_path: Path, curated: CuratedRecord,
                         write_back: bool = True) -> Dict[str, Any]:
    """Write the curated layer into ``g`` and, with ``write_back``, the TTL.

    The added individuals are written first, then the case's defeasibility
    layer is replaced by the curated edges. When a name does not resolve,
    nothing is written and the status is curated_unresolved."""
    payload = curated.payload
    record_iri = extraction_record_iri(curated.record_id)
    base = {"case_id": case_id, "extraction_record_id": curated.record_id,
            "review": payload.get("review")}
    missing = unresolved_references(g, case_id, payload)
    if missing:
        logger.error(
            "Case %s: curated defeasibility record %s does not resolve in the graph; "
            "nothing written. Unresolved: %s", case_id, curated.record_id, missing)
        return {**base, "status": "curated_unresolved", "unresolved": missing}

    pre = count_edges(g)
    now = datetime.now(timezone.utc).isoformat()
    individuals = write_curated_individuals(g, case_id, payload, record_iri, now)
    removed = remove_defeasibility_layer(g, case_id)
    edges = curated_edges(case_id, payload)
    stats: Dict[str, int] = {}
    added = add_edges_to_graph(g, edges, case_id, record_iri=record_iri, stats=stats)
    post = count_edges(g)
    if write_back:
        g.bind("proeth", PROETH)
        g.bind("proeth-core", PROETH_CORE)
        g.bind("proeth-prov", PROETH_PROV)
        g.bind("prov", PROV)
        g.serialize(destination=str(ttl_path), format="turtle")
    logger.info("Case %s: replayed curated defeasibility record %s (%d edges, %d added "
                "individuals)", case_id, curated.record_id, len(edges), individuals)
    return {**base, "status": "curated", "edges_emitted": len(edges), "triples_added": added,
            "derivations_created": stats.get("derivations_created", 0),
            "derivations_refreshed": stats.get("derivations_refreshed", 0),
            "new_individuals": individuals, "prior_layer_removed": removed,
            "pre_counts": pre, "post_counts": post, "reflects_active_record": True}
