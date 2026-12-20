"""Deterministic analysis-record edge applier (proethica-cases v3.6.0).

Grounds the Step-4 analysis records that would otherwise commit as islands:

- QuestionEmergence  --explainsQuestion-->      EthicalQuestion
- ResolutionPattern  --describesResolutionOf--> EthicalConclusion
- CodeProvisionReference --referencesProvision--> nspe: CodeProvision
- CodeProvisionReference --appliesTo--> any committed case individual
                       (v3.7.0: category-scoped label resolution; the
                       per-application reasoning rides the derivation)
- DecisionPoint      --decidesQuestion / addressesQuestion /
                       alignsWithConclusion / involvesObligation /
                       involvesAction / involvesConstraint / decidedByAgent

A decision point whose obligation, constraint or role slot carries a label
and no reference (the rows of extractions before the Step-4 parser resolved
labels, 2026-10-17) is linked by that label: the exact rdfs:label of ONE
committed individual of the category. A duty named in the slot of the other
form follows the parser's rule for stored references.

The synthesis store keys questions and conclusions POSITIONALLY
(case-<id>#Q<k> / #C<k> = the k-th row of the unordered enumeration in
step4_synthesis_service._load-style queries). Resolution is therefore
position-based over the id-ordered rows, VERIFIED against the carried target
text where the store provides it (question_text / conclusion_text /
aligned_conclusion_text), and every endpoint is existence- and type-checked
in the committed graph (never fabricate an endpoint; misses are reported,
not emitted). Deterministic; no LLM. Best-effort at the registry call site.

check_analysis_record_edges() is the backfill acceptance gate: it recomputes
the full expectation set and reports missing AND extra edges per predicate.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from rdflib import Graph, Namespace, RDF, URIRef

from app.services.extraction.edge_resolution import (
    _individuals_in_category,
    emit_edge_prov,
)

logger = logging.getLogger(__name__)

CORE = Namespace("http://proethica.org/ontology/core#")
PROETH = Namespace("http://proethica.org/ontology/intermediate#")
CASES = Namespace("http://proethica.org/ontology/cases#")
RDFS_NS = Namespace("http://www.w3.org/2000/01/rdf-schema#")

ANALYSIS_PREDICATES = (
    "explainsQuestion", "describesResolutionOf", "referencesProvision",
    "appliesTo",
    "decidesQuestion", "addressesQuestion", "alignsWithConclusion",
    "involvesObligation", "involvesAction", "involvesConstraint",
    "decidedByAgent",
)

# appliesTo target categories: the extraction's entity_type vocabulary mapped
# to the committed rdf:type proeth-core:<Category>. Unknown types are misses,
# never guessed.
_APPLIES_CATEGORIES = {
    "role": "Role", "obligation": "Obligation", "principle": "Principle",
    "state": "State", "resource": "Resource", "capability": "Capability",
    "constraint": "Constraint", "action": "Action", "event": "Event",
    "agent": "Agent",
}


class LabelSource(str):
    """Source description of an edge resolved by the label the store carries
    for a slot without a stored reference: the label itself. A str, so
    callers that read the source as text are unaffected; the applier words
    the derivation record by it."""


_STORE_COMMENT = ("property={pred}; deterministic resolution from the Step-4 "
                  "synthesis store (positional key, text-verified where carried, "
                  "endpoint existence- and type-checked; no embedding or LLM)")
_LABEL_COMMENT = ("property={pred}; deterministic resolution of the label the "
                  "Step-4 synthesis store carries for this slot, which holds no "
                  "reference: the exact rdfs:label of one committed individual of "
                  "the category (endpoint type-checked; no embedding or LLM)")

_POS = re.compile(r"#([QC])(\d+)$")
_DIRECT = re.compile(r"#(Question|Conclusion)_(\d+)$")


def _rows(case_id: int, etype: str):
    from app.models import TemporaryRDFStorage
    # Selected rows only: a retracted row (deselected and unpublished) must not
    # generate edge expectations against the committed graph. Not the
    # publish flag: the commit materializes edges BEFORE it publishes its rows
    # (a failed TTL write must abort first), so a published-only read would see
    # no rows for a newly committed case and write none of this layer.
    return (TemporaryRDFStorage.query
            .filter_by(case_id=case_id, extraction_type=etype,
                       is_selected=True)
            .order_by(TemporaryRDFStorage.id).all())


def _norm_text(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _texts_match(a: str, b: str) -> bool:
    """Normalized equality, tolerating one side being a truncation of the
    other (the store occasionally carries clipped target text)."""
    a, b = _norm_text(a), _norm_text(b)
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    return len(shorter) >= 40 and longer.startswith(shorter)


def _frag_uri(case_ns: Namespace, raw: Optional[str]) -> Optional[URIRef]:
    """'case-9#Frag' or a full case URI -> the committed case-namespace URI."""
    if not raw or "#" not in raw:
        return None
    return case_ns[raw.rsplit("#", 1)[1]]


def build_expectations(case_id: int, g: Graph) -> Tuple[List[Tuple], List[str]]:
    """The full deterministic edge expectation set for one case.

    Returns (edges, misses) where edges are
    (subject URIRef, predicate localname, object URIRef, source description)
    and misses are human-readable resolution failures (never emitted)."""
    case_ns = Namespace(f"http://proethica.org/ontology/case/{case_id}#")
    edges: List[Tuple] = []
    misses: List[str] = []

    q_rows = _rows(case_id, "ethical_question")
    c_rows = _rows(case_id, "ethical_conclusion")

    committed_q = set(g.subjects(RDF.type, CASES.EthicalQuestion))
    committed_c = set(g.subjects(RDF.type, CASES.EthicalConclusion))
    core_sets = {cat: set(_individuals_in_category(g, cat))
                 for cat in ("Obligation", "Action", "Agent", "Constraint")}

    _cat_label_cache: Dict[str, Dict[str, URIRef]] = {}

    def cat_labels(cat: str) -> Dict[str, URIRef]:
        """Whitespace-normalized rdfs:label -> URI for one core category
        (lazy, cached; the appliesTo resolution's lookup table)."""
        if cat not in _cat_label_cache:
            out: Dict[str, URIRef] = {}
            for s in _individuals_in_category(g, cat):
                for o in g.objects(s, RDFS_NS.label):
                    out.setdefault(_norm_text(str(o)), s)
            _cat_label_cache[cat] = out
        return _cat_label_cache[cat]

    _label_bearers: Dict[str, Dict[str, List[URIRef]]] = {}

    def by_exact_label(lbl: str, cats: Tuple[str, ...]):
        """(target, category, error) for a label of the store: the one
        committed individual of the first category of ``cats`` that carries it
        as its rdfs:label (whitespace-normalized, case kept). (None, None,
        None) when no category knows the label; an error, and no target, when
        the category that knows it holds more than one bearer -- a guess
        between two individuals is worse than a recorded miss."""
        for cat in cats:
            if cat not in _label_bearers:
                index: Dict[str, List[URIRef]] = {}
                for s in sorted(core_sets[cat], key=str):
                    for o in g.objects(s, RDFS_NS.label):
                        bearers = index.setdefault(_norm_text(str(o)), [])
                        if s not in bearers:
                            bearers.append(s)
                _label_bearers[cat] = index
            bearers = _label_bearers[cat].get(lbl) or []
            if len(bearers) == 1:
                return bearers[0], cat, None
            if bearers:
                return None, None, (f"label {lbl!r} is carried by {len(bearers)} "
                                    f"committed {cat} individuals")
        return None, None, None

    q_by_num = {int((r.rdf_json_ld or {}).get("questionNumber")): (r.rdf_json_ld or {})
                for r in q_rows if (r.rdf_json_ld or {}).get("questionNumber")}
    c_by_num = {int((r.rdf_json_ld or {}).get("conclusionNumber")): (r.rdf_json_ld or {})
                for r in c_rows if (r.rdf_json_ld or {}).get("conclusionNumber")}

    def positional(uri_str: Optional[str], expect_text: Optional[str] = None):
        """Resolve a stored Q/C reference to the committed individual.

        Two key forms: the committed-URI form case-<id>#Question_<n> /
        #Conclusion_<n> (qc_refs) resolves directly by
        number; the legacy positional case-<id>#Q<k>/#C<k> resolves by
        enumeration. Both are existence-checked; text-verified when the
        caller carries the target text."""
        m = _DIRECT.search(uri_str or "")
        if m:
            frag = f"{m.group(1)}_{int(m.group(2))}"
            is_q = m.group(1) == "Question"
            tgt = case_ns[frag]
            if tgt not in (committed_q if is_q else committed_c):
                return None, f"{uri_str}: {frag} not committed/typed"
            if expect_text:
                d = (q_by_num if is_q else c_by_num).get(int(m.group(2)))
                ref_text = (d or {}).get("questionText" if is_q else "conclusionText") or ""
                if d is not None and not _texts_match(expect_text, ref_text):
                    return None, f"{uri_str}: carried text does not match target row text"
            return tgt, None
        m = _POS.search(uri_str or "")
        if not m:
            return None, f"unparseable positional key {uri_str!r}"
        kind, k = m.group(1), int(m.group(2))
        rows, numkey, textkey, cls_set, frag = (
            (q_rows, "questionNumber", "questionText", committed_q, "Question_")
            if kind == "Q" else
            (c_rows, "conclusionNumber", "conclusionText", committed_c, "Conclusion_"))
        if not 1 <= k <= len(rows):
            return None, f"{uri_str}: position {k} outside the {len(rows)}-row store"
        d = rows[k - 1].rdf_json_ld or {}
        if not d.get(numkey):
            return None, f"{uri_str}: target row carries no {numkey}"
        tgt = case_ns[f"{frag}{int(d[numkey])}"]
        if tgt not in cls_set:
            return None, f"{uri_str}: {tgt.rsplit('#')[-1]} not committed/typed"
        if expect_text and not _texts_match(expect_text, d.get(textkey) or ""):
            return None, f"{uri_str}: carried text does not match target row text"
        return tgt, None

    def by_label(cls) -> Dict[str, URIRef]:
        out = {}
        for s in g.subjects(RDF.type, cls):
            for o in g.objects(s, RDFS_NS.label):
                out.setdefault(str(o), s)
        return out

    # --- QuestionEmergence --explainsQuestion--> EthicalQuestion -----------
    qe_by_label = by_label(CASES.QuestionEmergence)
    for row in _rows(case_id, "question_emergence"):
        d = row.rdf_json_ld or {}
        subj = qe_by_label.get(row.entity_label or "")
        if subj is None:
            misses.append(f"QE {row.entity_label!r}: no committed individual")
            continue
        if not d.get("question_uri"):
            misses.append(f"QE {row.entity_label!r}: no question_uri in store")
            continue
        tgt, err = positional(d["question_uri"], d.get("question_text"))
        if err:
            misses.append(f"QE {row.entity_label!r}: {err}")
            continue
        edges.append((subj, "explainsQuestion", tgt, d["question_uri"]))

    # --- ResolutionPattern --describesResolutionOf--> EthicalConclusion ----
    rp_by_label = by_label(CASES.ResolutionPattern)
    for row in _rows(case_id, "resolution_pattern"):
        d = row.rdf_json_ld or {}
        subj = rp_by_label.get(row.entity_label or "")
        if subj is None:
            misses.append(f"RP {row.entity_label!r}: no committed individual")
            continue
        if not d.get("conclusion_uri"):
            misses.append(f"RP {row.entity_label!r}: no conclusion_uri in store")
            continue
        tgt, err = positional(d["conclusion_uri"], d.get("conclusion_text"))
        if err:
            misses.append(f"RP {row.entity_label!r}: {err}")
            continue
        edges.append((subj, "describesResolutionOf", tgt, d["conclusion_uri"]))

    # --- CodeProvisionReference --referencesProvision--> nspe: -------------
    cpr_rows = _rows(case_id, "code_provision_reference")
    if cpr_rows:
        from sqlalchemy import text as sqltext
        from app.models import db
        from app.services.extraction.provision_citation_resolver import (
            ProvisionCitationResolver, valid_fragments_from_codes)
        codes = [r[0] for r in db.session.execute(sqltext(
            "SELECT section_code FROM guideline_sections WHERE guideline_id = 1"
        )).fetchall()]
        resolver = ProvisionCitationResolver(valid_fragments_from_codes(codes))
        cpr_by_label = by_label(CASES.CodeProvisionReference)
        for row in cpr_rows:
            d = row.rdf_json_ld or {}
            subj = cpr_by_label.get(row.entity_label or "")
            if subj is None:
                misses.append(f"CPR {row.entity_label!r}: no committed individual")
                continue
            code = d.get("codeProvision") or row.entity_label or ""
            iri = resolver.resolve(code)
            if not iri:
                misses.append(f"CPR {row.entity_label!r}: {code!r} resolves to no nspe provision")
            else:
                edges.append((subj, "referencesProvision", URIRef(iri), code))

            # --- appliesTo (v3.7.0): the provision's applications ------------
            for item in (d.get("appliesTo") or []):
                if not isinstance(item, dict):
                    continue
                lbl = _norm_text(item.get("entity_label"))
                cat = _APPLIES_CATEGORIES.get(
                    _norm_text(item.get("entity_type")).lower())
                if not lbl or not cat:
                    misses.append(f"CPR {row.entity_label!r}: appliesTo item "
                                  f"without a label/known category")
                    continue
                tgt = cat_labels(cat).get(lbl)
                if tgt is None:
                    misses.append(f"CPR {row.entity_label!r}: appliesTo "
                                  f"{lbl!r} is not a committed {cat}")
                    continue
                reason = _norm_text(item.get("reasoning")) or lbl
                edges.append((subj, "appliesTo", tgt, reason))

    # --- DecisionPoint family ----------------------------------------------
    dp_by_id: Dict[str, URIRef] = {}
    for s in g.subjects(RDF.type, CASES.DecisionPoint):
        for o in g.objects(s, PROETH.decisionPointId):
            dp_by_id.setdefault(str(o), s)
    for row in _rows(case_id, "canonical_decision_point"):
        d = row.rdf_json_ld or {}
        fid = d.get("focus_id") or ""
        subj = dp_by_id.get(fid)
        if subj is None:
            misses.append(f"DP {fid!r}: no committed individual")
            continue

        if d.get("aligned_question_uri"):
            tgt, err = positional(d["aligned_question_uri"],
                                  d.get("aligned_question_text"))
            if err:
                misses.append(f"DP {fid}: decidesQuestion: {err}")
            else:
                edges.append((subj, "decidesQuestion", tgt, d["aligned_question_uri"]))
        for qref in (d.get("addresses_questions") or []):
            tgt, err = positional(qref)
            if err:
                misses.append(f"DP {fid}: addressesQuestion: {err}")
            else:
                edges.append((subj, "addressesQuestion", tgt, qref))
        if d.get("aligned_conclusion_uri"):
            tgt, err = positional(d["aligned_conclusion_uri"],
                                  d.get("aligned_conclusion_text"))
            if err:
                misses.append(f"DP {fid}: alignsWithConclusion: {err}")
            else:
                edges.append((subj, "alignsWithConclusion", tgt,
                              d["aligned_conclusion_uri"]))
        # Edges resolved by label wait until the stored references of the
        # point are in: a reference is the stronger source, so an edge both
        # paths yield keeps the derivation record of the reference.
        by_label: List[Tuple[str, URIRef, LabelSource]] = []

        def slot_label(lkey: str) -> str:
            v = d.get(lkey)
            return _norm_text(v) if isinstance(v, str) else ""

        no_constraint_slot = not (d.get("constraint_uri") or slot_label("constraint_label"))
        for key, lkey, pred, cat in (
                ("obligation_uri", "obligation_label", "involvesObligation", "Obligation"),
                ("role_uri", "role_label", "decidedByAgent", "Agent"),
                ("constraint_uri", "constraint_label", "involvesConstraint", "Constraint")):
            raw = d.get(key) or ""
            if not raw:
                # No reference stored: the label, when it is the exact label
                # of one committed individual. A label that names nothing is
                # free text of the synthesis and no miss.
                lbl = slot_label(lkey)
                if not lbl:
                    continue
                order = {"Obligation": ("Obligation", "Constraint"),
                         "Constraint": ("Constraint", "Obligation"),
                         "Agent": ("Agent",)}[cat]
                tgt, found, err = by_exact_label(lbl, order)
                if err:
                    misses.append(f"DP {fid}: {pred}: {err}")
                elif tgt is None:
                    pass
                elif found == cat:
                    by_label.append((pred, tgt, LabelSource(lbl)))
                elif found == "Obligation":
                    # An Obligation named in the constraint slot is a second
                    # obligation of the point (resolve_normative_slots).
                    by_label.append(("involvesObligation", tgt, LabelSource(lbl)))
                elif no_constraint_slot:
                    # A Constraint named in the obligation slot takes the
                    # constraint slot when that slot is empty (same rule).
                    by_label.append(("involvesConstraint", tgt, LabelSource(lbl)))
                continue
            if cat == "Agent":
                tgt = _resolve_agent_ref(case_ns, raw, core_sets[cat])
            else:
                tgt = _frag_uri(case_ns, raw)
                if tgt is not None and tgt not in core_sets[cat]:
                    tgt = None
            if tgt is None:
                misses.append(f"DP {fid}: {pred}: {raw!r} not a committed {cat}")
                continue
            edges.append((subj, pred, tgt, raw))
        # Further obligations the point involves: the parser moves
        # an Obligation the model put in the constraint slot here, and adds
        # the competitor named by the committed competesWith / prevailsOver
        # edges, so both sides of the competition reach the graph as
        # involvesObligation instead of one side being dropped as a
        # mistyped involvesConstraint.
        seen_obl = {d.get("obligation_uri") or ""}
        for oref in list(d.get("additional_obligation_uris") or []) + \
                [d.get("competing_obligation_uri") or ""]:
            if not oref or oref in seen_obl:
                continue
            seen_obl.add(oref)
            tgt = _frag_uri(case_ns, oref)
            if tgt is None or tgt not in core_sets["Obligation"]:
                misses.append(f"DP {fid}: involvesObligation: {oref!r} not a committed Obligation")
                continue
            edges.append((subj, "involvesObligation", tgt, oref))
        for aref in (d.get("involved_action_uris") or []):
            tgt = _frag_uri(case_ns, aref)
            if tgt is None or tgt not in core_sets["Action"]:
                misses.append(f"DP {fid}: involvesAction: {aref!r} not a committed Action")
                continue
            edges.append((subj, "involvesAction", tgt, aref))
        emitted = {(p, o) for s, p, o, _ in edges if s == subj}
        for pred, tgt, src in by_label:
            if (pred, tgt) not in emitted:
                emitted.add((pred, tgt))
                edges.append((subj, pred, tgt, src))

    return edges, misses


def _resolve_agent_ref(case_ns, raw: str, agents) -> object:
    """Resolve a Phase-3 decidedByAgent reference to a committed Agent.

    Phase-3 refs frequently miss the minted node two ways: the ref omits the ``Agent_`` prefix the participant minter uses
    ('case-166#Engineer_D' vs 'Agent_Engineer_D'), or names a generic role
    token ('case-92#Engineer') where the committed agent is
    'Agent_Engineer_A'. Resolution order: exact fragment, ``Agent_``-prefixed
    fragment, then a UNIQUE-prefix match on the committed agents' local names
    (minus the Agent_ prefix); an ambiguous generic token (two engineers)
    stays unresolved -- a dangling guess is worse than a recorded miss."""
    tgt = _frag_uri(case_ns, raw)
    if tgt is not None and tgt in agents:
        return tgt
    frag = (raw.split('#')[-1] if '#' in raw else raw).strip()
    if not frag:
        return None
    prefixed = case_ns[f"Agent_{frag}"]
    if prefixed in agents:
        return prefixed
    tok = frag.lower().removeprefix('the_').strip('_')
    if len(tok) < 3:
        return None
    # Token-boundary prefix: 'engineer' must match 'engineer_a' but NOT
    # 'engineering_firm' (a character prefix would read the firm as a second
    # engineer and skip a resolvable reference as ambiguous).
    cands = []
    for a in agents:
        local = str(a).rsplit('#', 1)[-1].lower().removeprefix('agent_')
        if local == tok or local.startswith(tok + '_'):
            cands.append(a)
    return cands[0] if len(cands) == 1 else None


def apply_analysis_record_edges(case_id: int, ttl_path,
                                write_back: bool = True) -> Dict[str, Any]:
    """Emit the expectation set into the case TTL (idempotent)."""
    ttl_path = Path(ttl_path)
    g = Graph()
    g.parse(str(ttl_path), format="turtle")
    edges, misses = build_expectations(case_id, g)
    added = present = 0
    by_pred: Dict[str, int] = {}
    for subj, pred, obj, src in edges:
        if (subj, CASES[pred], obj) in g:
            present += 1
            continue
        g.add((subj, CASES[pred], obj))
        comment = _LABEL_COMMENT if isinstance(src, LabelSource) else _STORE_COMMENT
        emit_edge_prov(
            g, case_id, "analysis_edge_provenance_", pred, subj, obj, src,
            f"Analysis-record edge ({pred})", comment.format(pred=pred))
        added += 1
        by_pred[pred] = by_pred.get(pred, 0) + 1
    if write_back and added:
        g.serialize(destination=str(ttl_path), format="turtle")
    if misses:
        logger.warning("analysis_edges case %s: %d unresolved (first: %s)",
                       case_id, len(misses), misses[0])
    return {"case_id": case_id, "status": "ok", "added": added,
            "present": present, "by_predicate": by_pred, "misses": misses}


def reconstruct_analysis_record_edges(case_id: int, ttl_path) -> Dict[str, Any]:
    """Drop the WHOLE analysis-edge family -- every edge of the ten
    predicates plus every provenance node of the family's IRI prefix -- and
    re-apply from current expectations.

    This is the correct refresh after a LAYER REBUILD replaces analysis
    individuals: the rebuilds remove subjects' outgoing triples, but the
    family's prov nodes are separate subjects and survive as orphans when
    the new generation lacks their edge; and apply() alone re-mints prov
    only for edges it ADDS. Reconstruction guarantees edges == expectations
    and prov == edges (an in-place prune can corrupt prov; this
    full-family rebuild is the clean path)."""
    ttl_path = Path(ttl_path)
    g = Graph()
    g.parse(str(ttl_path), format="turtle")
    removed_edges = removed_prov = 0
    for pred in ANALYSIS_PREDICATES:
        for s, o in list(g.subject_objects(CASES[pred])):
            g.remove((s, CASES[pred], o))
            removed_edges += 1
    for s in {s for s in g.subjects()
              if "#analysis_edge_provenance_" in str(s)}:
        for t in list(g.triples((s, None, None))):
            g.remove(t)
        removed_prov += 1
    g.serialize(destination=str(ttl_path), format="turtle")
    result = apply_analysis_record_edges(case_id, ttl_path)
    result["reconstructed"] = {"edges_dropped": removed_edges,
                               "prov_dropped": removed_prov}
    return result


def check_analysis_record_edges(case_id: int, ttl_path) -> Dict[str, Any]:
    """Backfill acceptance gate: every expected edge present, no extras."""
    g = Graph()
    g.parse(str(ttl_path), format="turtle")
    edges, misses = build_expectations(case_id, g)
    expected = {(s, CASES[p], o) for s, p, o, _ in edges}
    missing = [f"{p}: {str(s).rsplit('#')[-1]} -> {str(o).rsplit('#')[-1]}"
               for s, p, o, _ in edges if (s, CASES[p], o) not in g]
    extra = []
    for pred in ANALYSIS_PREDICATES:
        for s, o in g.subject_objects(CASES[pred]):
            if (s, CASES[pred], o) not in expected:
                extra.append(f"{pred}: {str(s).rsplit('#')[-1]} -> {str(o).rsplit('#')[-1]}")
    return {"case_id": case_id, "expected": len(edges),
            "missing": missing, "extra": extra, "resolution_misses": misses}
