"""Defeasibility resolution view service.

Assembles the data behind the obligation-conflict resolution view. The defeasibility
trio (``competesWith`` / ``prevailsOver`` / ``defeasibleUnder``) lives only in the
committed per-case ontology TTL, not in any relational table, so this service reads
the authoritative serialized graph directly with rdflib.

Two bands are produced:

* **This case** -- every resolved obligation competition in the case: which obligation
  prevailed, which yielded, and the State context under which the yielding obligation
  is defeasible. Plus the board conclusions and the action-level obligation violations
  that record the resolution.
* **Cross case** -- how comparable cases resolved a similar tension, ranked from the
  commit-time band index by the pairwise metric in _band_score (both obligations of
  the resolved pair plus the licensing context, in embedding space), floored by
  MIN_BAND_SCORE, and restricted to fresh-architecture cases. No prose is hard-coded;
  the band is deterministic between commits.

Predicates are matched by local name so the service is robust to namespace form.
"""

import logging
from datetime import timezone

import rdflib
from rdflib import RDFS

from app.services.entity.committed_case_graph import case_ttl_path, load_case_graph

logger = logging.getLogger(__name__)

TRIO = {"competesWith", "prevailsOver", "defeasibleUnder"}

_CORE_NS = "http://proethica.org/ontology/core#"
_NINE_CATEGORIES = {"Role", "Principle", "Obligation", "State", "Resource",
                    "Action", "Event", "Capability", "Constraint"}

def _local(uri) -> str:
    s = str(uri)
    return s.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def _label(g, uri) -> str:
    lbl = g.value(uri, RDFS.label)
    return str(lbl) if lbl else _local(uri).replace("_", " ")


def _trio_edges(g):
    """Return (competes_pairs, prevails, defeasible) from a case graph.

    competes_pairs: set of frozenset({label_a, label_b})
    prevails:       list of (winner_label, loser_label, winner_uri, loser_uri)
    defeasible:     dict loser_label -> [state_label]
    """
    competes = set()
    prevails = []
    defeasible = {}
    for s, p, o in g:
        ln = _local(p)
        if ln not in TRIO:
            continue
        if ln == "competesWith":
            competes.add(frozenset((_label(g, s), _label(g, o))))
        elif ln == "prevailsOver":
            prevails.append((_label(g, s), _label(g, o), s, o))
        elif ln == "defeasibleUnder":
            defeasible.setdefault(_label(g, s), []).append(_label(g, o))
    return competes, prevails, defeasible


def _entity_index(g, case_id):
    """Build label(lowercased) -> hover entry from a committed case graph, for attaching
    OntServe definition popovers to the entity labels the view renders. Definition prefers
    skos:definition, falls back to rdfs:comment; type is the materialized direct
    rdf:type proeth-core:<Category> (CMT-1); the OntServe target is the case ontology.
    Predicates matched by local name (namespace-robust)."""
    target = f"proethica-case-{case_id}"
    labels = {}
    for s, p, o in g:
        if _local(p) == "label":
            labels.setdefault(s, str(o))
    out = {}
    for s, lbl in labels.items():
        defn_skos = defn_comment = cat = ""
        for _s, p, o in g.triples((s, None, None)):
            ln = _local(p)
            if ln == "definition" and not defn_skos:
                defn_skos = str(o)
            elif ln == "comment" and not defn_comment:
                defn_comment = str(o)
            elif ln == "type" and not cat and str(o).startswith(_CORE_NS) \
                    and _local(o) in _NINE_CATEGORIES:
                cat = _local(o)
        frag = str(s).rsplit("#", 1)[-1].rsplit("/", 1)[-1]
        exact = frag.replace("_", " ").lower() == lbl.lower()
        key = lbl.lower()
        prev = out.get(key)
        # When two entities share a display label (e.g. an Obligation and a like-named
        # Capability), keep the one whose URI fragment matches the label exactly -- that is
        # the primary entity the defeasibility edges reference, not the typed variant.
        if prev is not None and prev["_exact"] and not exact:
            continue
        out[key] = {
            "label": lbl,
            "definition": defn_skos or defn_comment,
            "entityType": cat,
            "source": "case",
            "uri": str(s),
            "ontologyTarget": target,
            "_exact": exact,
        }
    for entry in out.values():
        entry.pop("_exact", None)
    return out


def _conclusions(g):
    """Board conclusion texts, deduped and ordered by conclusionNumber so the primary
    findings (1, 2, ...) lead and any higher-numbered interpretive refinements follow."""
    items = []
    seen = set()
    for s, p, o in g:
        if _local(p) != "conclusionText":
            continue
        text = str(o).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        num = None
        for _s2, p2, o2 in g.triples((s, None, None)):
            if _local(p2) == "conclusionNumber":
                try:
                    num = int(str(o2))
                except (TypeError, ValueError):
                    num = None
                break
        items.append((num, text))
    # Exclude the synthetic interpretive refinements (numbered >= 100), which extend
    # beyond the board's explicit rulings; keep the primary board findings.
    items = [(n, t) for (n, t) in items if n is None or n < 100]
    items.sort(key=lambda t: (t[0] is None, t[0] if t[0] is not None else 0))
    return [t[1] for t in items]


def _violations(g):
    """Action-level obligation violations, sorted by action and obligation label
    (graph iteration follows set order, which changes with the hash seed)."""
    out = []
    for s, p, o in g:
        if _local(p) == "violatesObligation":
            out.append({"action": _label(g, s), "obligation": _label(g, o)})
    out.sort(key=lambda v: (v["action"], v["obligation"]))
    return out


def _featured_index(conflicts):
    """Pick the conflict to foreground: prefer a reporting/disclosure winner (the
    bridge from a duty-to-disclose entry), else the first resolved conflict."""
    for i, c in enumerate(conflicts):
        if "Report" in c["winner"] or "Disclos" in c["winner"]:
            return i
    return 0 if conflicts else None


def current_case_version(case_id: int):
    """{'number', 'date'} of the current version of the case ontology in OntServe,
    the date in UTC as YYYY-MM-DD, so that the view can state which data it shows.
    None when OntServe has no current version or cannot be reached."""
    try:
        import psycopg2
        from app.services.ontserve.ontserve_config import get_ontserve_db_config
        conn = psycopg2.connect(**get_ontserve_db_config())
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT v.version_number, v.created_at FROM ontology_versions v "
                    "JOIN ontologies o ON o.id = v.ontology_id "
                    "WHERE o.name = %s AND v.is_current "
                    "ORDER BY v.version_number DESC LIMIT 1",
                    (f"proethica-case-{case_id}",),
                )
                row = cur.fetchone()
        finally:
            conn.close()
    except Exception as e:
        logger.debug("Could not read the OntServe version of case %s: %s", case_id, e)
        return None
    if not row or row[1] is None:
        return None
    created = row[1]
    if created.tzinfo is not None:
        created = created.astimezone(timezone.utc)
    return {"number": row[0], "date": created.date().isoformat()}


def case_has_conflicts(case_id: int) -> bool:
    """Whether the committed case graph gives the conflicts view content:
    an obligation-competition edge (prevailsOver or competesWith), or a
    ResolutionPattern classified with proeth:resolutionKind specification (the
    board resolved the apparent tension by limiting the scope of a duty rather
    than by defeat). False when the case has no committed ontology.
    defeasibleUnder alone does not count: it enriches a conflict but cannot
    render one by itself."""
    try:
        g = load_case_graph(case_id)
    except FileNotFoundError:
        return False
    # Single pass over the triples: competition edges answer immediately;
    # resolutionKind subjects are collected for a targeted type check so the
    # boolean path never builds the full boundary-resolution list.
    kind_subjects = []
    for s, p, o in g:
        lp = _local(p)
        if lp in ("prevailsOver", "competesWith"):
            return True
        if lp == "resolutionKind" and str(o) in _RESOLUTION_KINDS:
            kind_subjects.append(s)
    for s in kind_subjects:
        if any(_local(t) == "ResolutionPattern" for t in g.objects(s, rdflib.RDF.type)):
            return True
    return False


_RESOLUTION_KINDS = ("specification",)
_CASES_NS = "http://proethica.org/ontology/cases#"
_CONCERNS = rdflib.URIRef(_CASES_NS + "concernsObligation")
_LIMITS = rdflib.URIRef(_CASES_NS + "limitsScopeOf")


def _resolution_obligations(g, s):
    """(first, second) obligation IRIs of a specification, from its links
    (proethica-cases v3.9.0): the obligation that applies, then the one whose
    scope the Board limits (limitsScopeOf). None unless the pattern concerns
    exactly two obligations and limits one of them."""
    obls = sorted(set(g.objects(s, _CONCERNS)), key=lambda u: (_label(g, u), str(u)))
    if len(obls) != 2:
        return None
    limited = set(g.objects(s, _LIMITS))
    if len(limited) != 1:
        return None
    lim = next(iter(limited))
    if lim not in obls:
        return None
    return (obls[1] if obls[0] == lim else obls[0]), lim


def _resolution_pairs(g) -> list:
    """The obligation pairs the case's resolutions without defeat settle, one
    entry per distinct (kind, first, second) with the patterns that settle
    it; ordered by the number of patterns, then kind and labels, so the first
    entry is the case's principal resolution."""
    pairs = {}
    for s, o in g.subject_objects(rdflib.URIRef(_INTERMEDIATE_NS + "resolutionKind")):
        kind = str(o)
        if kind not in _RESOLUTION_KINDS:
            continue
        if not any(_local(t) == "ResolutionPattern" for t in g.objects(s, rdflib.RDF.type)):
            continue
        ends = _resolution_obligations(g, s)
        if ends is None:
            continue
        first, second = ends
        entry = pairs.setdefault((kind, str(first), str(second)), {
            "kind": kind,
            "first": _label(g, first),
            "second": _label(g, second),
            "first_type": _intermediate_type(g, first),
            "second_type": _intermediate_type(g, second),
            "patterns": [],
        })
        entry["patterns"].append(_label(g, s))
    out = sorted(pairs.values(),
                 key=lambda e: (-len(e["patterns"]), e["kind"], e["first"], e["second"]))
    for e in out:
        e["patterns"].sort()
    return out


_PROV_NS = "http://www.w3.org/ns/prov#"
_PROV_VALUE = rdflib.URIRef(_PROV_NS + "value")
_PROV_DERIVED = rdflib.URIRef(_PROV_NS + "wasDerivedFrom")
_LINK_PROV_PREFIX = "resolution_link_provenance_"


def _resolution_quote(g, pattern):
    """The Board sentence recorded as the ground of a resolution's links: the
    prov:value of its resolution_link_provenance_ node, with the section named
    in that node's comment ("...; section=discussion"). None when the pattern
    has no such node."""
    import re
    for node in g.subjects(_PROV_DERIVED, pattern):
        if not _local(node).startswith(_LINK_PROV_PREFIX):
            continue
        value = g.value(node, _PROV_VALUE)
        if value is None:
            continue
        m = re.search(r"section=(\w+)", str(g.value(node, RDFS.comment) or ""))
        return {"text": str(value), "section": m.group(1) if m else None}
    return None


def _conclusion_order(label: str):
    """Board conclusions first, then analytical ones, each by number."""
    import re
    m = re.match(r"(Board|Analytical) conclusion (\d+)", label or "")
    if not m:
        return (2, 0, label or "")
    return (0 if m.group(1) == "Board" else 1, int(m.group(2)), label)


def _boundary_resolutions(g) -> list:
    """The case's resolutions without defeat (ResolutionPattern individuals
    classified specification), one entry per distinct (kind, first, second)
    pair: first applies and second is limited. Each entry lists the
    conclusions whose resolutions settle the pair (Board conclusions first)
    and the distinct Board sentences recorded as their ground, with the
    section each comes from. A kind without links has an entry of its own with
    no obligations. The analysis account of each pattern is not carried: it
    states the analysis step's inferences, not the Board's words. Entries are
    ordered like _resolution_pairs, the pair settled most often first.
    Override markers live on the prevailsOver derivation records and render
    through the conflicts band, not here."""
    entries = {}
    for s, o in g.subject_objects(rdflib.URIRef(_INTERMEDIATE_NS + "resolutionKind")):
        kind = str(o)
        if kind not in _RESOLUTION_KINDS:
            continue
        if not any(_local(t) == "ResolutionPattern" for t in g.objects(s, rdflib.RDF.type)):
            continue
        ends = _resolution_obligations(g, s)
        key = (kind, str(ends[0]), str(ends[1])) if ends else (kind, str(s), "")
        entry = entries.setdefault(key, {
            "kind": kind,
            "first": _label(g, ends[0]) if ends else None,
            "second": _label(g, ends[1]) if ends else None,
            "patterns": [],
            "conclusions": [],
            "quotes": [],
        })
        entry["patterns"].append(_label(g, s))
        own = []
        for p, c in g.predicate_objects(s):
            if _local(p) != "describesResolutionOf":
                continue
            label = _label(g, c)
            own.append(label)
            if any(x["label"] == label for x in entry["conclusions"]):
                continue
            ctype = next((str(co) for cp, co in g.predicate_objects(c)
                          if _local(cp) == "boardConclusionType"), None)
            entry["conclusions"].append({"label": label, "type": ctype})
        quote = _resolution_quote(g, s)
        if quote:
            # A quote follows the first conclusion its pattern settles; a quote
            # recorded for several patterns appears once, at its earliest place.
            order = min((_conclusion_order(x) for x in own),
                        default=(3, 0, _label(g, s)))
            seen = next((x for x in entry["quotes"] if x["text"] == quote["text"]), None)
            if seen is None:
                entry["quotes"].append({**quote, "_order": order})
            elif order < seen["_order"]:
                seen.update(quote, _order=order)
    out = sorted(entries.values(), key=lambda e: (
        -len(e["patterns"]), e["first"] is None, e["kind"],
        e["first"] or "", e["second"] or "", sorted(e["patterns"])))
    for e in out:
        e["patterns"].sort()
        e["conclusions"].sort(key=lambda c: _conclusion_order(c["label"]))
        e["quotes"].sort(key=lambda q: q["_order"])
        for q in e["quotes"]:
            del q["_order"]
    return out


def get_case_conflicts(case_id: int) -> dict:
    g = load_case_graph(case_id)
    competes, prevails, defeasible = _trio_edges(g)

    # The reified edge node the commit pipeline mints for each prevailsOver
    # (defeasibility_edge_provenance_<S>_prevailsOver_<O>): when present in the
    # graph, the conflict links to its OntServe entity page -- the triple as a
    # first-class, auditable thing (endpoints + grounding quote + confidence),
    # not just the two endpoint entities. _safe_frag is the pipeline's own
    # fragment rule, imported so the constructed IRI always matches the minted one.
    from app.services.extraction.defeasibility_pipeline import _safe_frag

    seen = set()
    conflicts = []
    # Sorted so the conflict order (and with it the featured fallback and the
    # cross-case band anchor) is stable across processes: _trio_edges iterates
    # the rdflib graph, whose order is hash-randomized per process.
    for winner, loser, w_uri, l_uri in sorted(prevails):
        if (winner, loser) in seen:
            continue
        seen.add((winner, loser))
        frag = (f"defeasibility_edge_provenance_{_safe_frag(str(w_uri))}"
                f"_prevailsOver_{_safe_frag(str(l_uri))}")
        prov_uri = rdflib.URIRef(
            f"http://proethica.org/ontology/case/{case_id}#{frag}")
        has_prov = (prov_uri, None, None) in g
        conflicts.append({
            "winner": winner,
            "loser": loser,
            "contexts": sorted(set(defeasible.get(loser, []))),
            "competes": frozenset((winner, loser)) in competes,
            "ontserve_triple_path": (
                f"/entity/proethica-case-{case_id}/{frag}" if has_prov else None),
            # Generic duty concepts the endpoints instantiate -- the level at
            # which resolutions recur across cases (type-level patterns).
            "winner_type": _intermediate_type(g, w_uri),
            "loser_type": _intermediate_type(g, l_uri),
        })

    resolved_pairs = {frozenset((c["winner"], c["loser"])) for c in conflicts}
    unresolved = sorted(
        sorted(pair) for pair in competes if pair not in resolved_pairs
    )

    featured = _featured_index(conflicts)
    for i, c in enumerate(conflicts):
        c["featured"] = (i == featured)

    # The open tensions with the duty types of their two obligations: the
    # anchor of the type-level comparison when the case resolves nothing.
    open_tensions = []
    seen_open = set()
    for s, o in g.subject_objects(rdflib.URIRef(_CORE_NS + "competesWith")):
        pair = frozenset((_label(g, s), _label(g, o)))
        if pair in resolved_pairs or pair in seen_open:
            continue
        seen_open.add(pair)
        a, b = sorted((s, o), key=lambda u: (_label(g, u), str(u)))
        open_tensions.append({
            "kind": "open",
            "first": _label(g, a),
            "second": _label(g, b),
            "first_type": _intermediate_type(g, a),
            "second_type": _intermediate_type(g, b),
        })
    open_tensions.sort(key=lambda e: (e["first"], e["second"]))

    return {
        "conflicts": conflicts,
        "unresolved": unresolved,
        "open_tensions": open_tensions,
        "boundary_resolutions": _boundary_resolutions(g),
        "resolution_pairs": _resolution_pairs(g),
        "conclusions": _conclusions(g),
        "violations": _violations(g),
    }


# Fresh-architecture commit marker: every entity committed through the current
# pipeline carries proeth-prov:synthesisLiteral rows; legacy prior-extraction
# TTLs have none. Used to gate which index rows the dynamic band may rank.
_FRESH_MARKER = rdflib.URIRef("http://proethica.org/provenance#synthesisLiteral")


def _context_text(labels) -> str | None:
    """Canonical text form of a defeasibleUnder context-label set for embedding:
    sorted and '; '-joined, so refresh-time and query-time embeddings agree."""
    return "; ".join(sorted(labels)) if labels else None


_INTERMEDIATE_NS = "http://proethica.org/ontology/intermediate#"


def _intermediate_type(g, uri) -> str | None:
    """The individual's intermediate-class type local name (the generic duty
    concept, e.g. FaithfulAgentObligation) -- the unit at which resolutions
    recur across cases. Individuals carry one; sorted-joined if ever several."""
    locals_ = sorted(
        str(t).rsplit("#", 1)[-1]
        for t in g.objects(uri, rdflib.RDF.type)
        if str(t).startswith(_INTERMEDIATE_NS)
    )
    return "; ".join(locals_) if locals_ else None


_ONTOLOGY_TTLS = ("proethica-core.ttl", "proethica-intermediate.ttl",
                  "proethica-intermediate-extended.ttl")
_ONTOLOGY_GRAPH_CACHE: dict = {}


def _intermediate_graph() -> rdflib.Graph:
    """The shared ontology tiers (core, intermediate, extended) as one graph, for
    the type-chain comparison and the class labels. Cached
    per file-mtime set; an empty graph when the files are unavailable, in which
    case every comparison falls back to exact type equality and every display to
    the CamelCase split."""
    try:
        from app.services.ontserve.ontserve_config import get_ontserve_ontologies_path
        ont_dir = get_ontserve_ontologies_path()
        paths = [ont_dir / name for name in _ONTOLOGY_TTLS]
        key = tuple((str(p), p.stat().st_mtime_ns) for p in paths if p.exists())
    except Exception as e:  # noqa: BLE001 - no OntServe checkout on this host
        logger.debug("ontology tiers unavailable for the type chain: %s", e)
        return rdflib.Graph()
    cached = _ONTOLOGY_GRAPH_CACHE.get("graph")
    if cached is not None and _ONTOLOGY_GRAPH_CACHE.get("key") == key:
        return cached
    g = rdflib.Graph()
    for path_str, _mtime in key:
        try:
            g.parse(path_str, format="turtle")
        except Exception as e:  # noqa: BLE001
            logger.warning("could not parse %s for the type chain: %s", path_str, e)
    _ONTOLOGY_GRAPH_CACHE["key"] = key
    _ONTOLOGY_GRAPH_CACHE["graph"] = g
    return g


def _split_types(type_value) -> list:
    return [t.strip() for t in str(type_value or "").split(";") if t.strip()]


# A class with more asserted intermediate-namespace parents than this carries the union
# of the parents that commits of different cases gave it, not a classification: following
# those parents would make it "the same tension" as most duty kinds. Such a class keeps its
# own name in the comparison, but its parents are not walked.
_MAX_ASSERTED_PARENTS = 2


def _type_ancestors(type_local, g=None) -> set:
    """The intermediate-namespace class local names reachable from
    ``type_local`` by rdfs:subClassOf* (the class itself included). The walk
    stops at the nine core categories, so two duties are never related merely
    by both being Obligations, and it does not follow the parents of a class
    with more than ``_MAX_ASSERTED_PARENTS`` asserted intermediate parents."""
    if not type_local:
        return set()
    g = g if g is not None else _intermediate_graph()
    start = rdflib.URIRef(_INTERMEDIATE_NS + str(type_local))
    seen, stack, out = set(), [start], {str(type_local)}
    while stack:
        c = stack.pop()
        if c in seen:
            continue
        seen.add(c)
        parents = [sup for sup in g.objects(c, RDFS.subClassOf)
                   if isinstance(sup, rdflib.URIRef) and str(sup).startswith(_INTERMEDIATE_NS)]
        if len(parents) > _MAX_ASSERTED_PARENTS:
            continue
        for sup in parents:
            out.add(str(sup).rsplit("#", 1)[-1])
            stack.append(sup)
    return out


def _types_related(a, b, ancestors=None) -> bool:
    """True when a type of ``a`` equals, specializes or generalizes a type of
    ``b`` along the rdfs:subClassOf chain (``a`` and ``b`` are the "; "-joined
    local-name strings stored in winner_type / loser_type). PublicSafetyObligation
    (subClassOf SafetyObligation) therefore recurs a SafetyObligation anchor;
    two siblings under one parent do not."""
    xs, ys = _split_types(a), _split_types(b)
    if not xs or not ys:
        return False
    ancestors = ancestors or _type_ancestors
    for x in xs:
        for y in ys:
            if x == y or y in ancestors(x) or x in ancestors(y):
                return True
    return False


def _type_relation(row_winner, row_loser, wt, lt, related=None):
    """Classify a candidate's type-level resolution (``row_winner``,
    ``row_loser``) against the anchor's (winner ``wt``, loser ``lt``). Ordered
    strongest first; the first match wins. ``related`` is the type comparison
    (default: the subClassOf-chain comparison)."""
    related = related or _types_related
    if related(row_winner, wt) and related(row_loser, lt):
        return 1, "Same tension, resolved the same way"
    if related(row_winner, lt) and related(row_loser, wt):
        return 2, "Same tension, resolved the opposite way"
    if related(row_winner, lt):
        return 3, "The yielding type here prevails there"
    if related(row_loser, wt):
        return 4, "The prevailing type here yields there"
    if related(row_loser, lt):
        return 5, "The yielding type here also yields there, to a different duty"
    if related(row_winner, wt):
        return 6, "The prevailing type here also prevails there, over a different duty"
    return None


# How the Board settled a pair, as the type-level table names it.
RESOLUTION_HOW = {
    "override": "One duty prevailed",
    "specification": "A scope was limited",
}
_DIRECTED = ("override", "specification")
_KIND_ORDER = {"override": 0, "specification": 1}
# The two roles of a directed pair as the anchor sentence names them (here) and
# as the row's resolution states them (there); {also} marks a match of the same
# role on both sides.
_ROLE_HERE = {
    "override": ("The prevailing type here", "The yielding type here"),
    "specification": ("The applying type here", "The limited type here"),
}
_ROLE_THERE = {
    "override": (("{also}prevails there", ", over a different duty"),
                 ("{also}yields there", ", to a different duty")),
    "specification": (("{also}applies there", ", against a different duty"),
                      ("is {also}limited there", ", in favour of a different duty")),
}


def _pair_relation(row_kind, r1, r2, anchor_kind, a1, a2, related=None):
    """Classify a row's type pair (``r1``, ``r2``) settled by ``row_kind``
    against the anchor's pair (``a1``, ``a2``) of ``anchor_kind``.

    A directed pair (override, specification) lists the duty that prevails or
    applies first and the one that yields or is limited second; an open
    tension has no direction. A row is always directed, since the index holds
    resolved pairs only. Returns (rank, text) or None when no duty type
    matches. Ranks 1 and 2 match both types (the same tension); ranks 3 to 6
    match one. Between two overrides the relation is _type_relation's."""
    related = related or _types_related
    if row_kind == "override" and anchor_kind == "override":
        return _type_relation(r1, r2, a1, a2, related)
    both_directed = row_kind in _DIRECTED and anchor_kind in _DIRECTED
    same_way = related(r1, a1) and related(r2, a2)
    other_way = related(r1, a2) and related(r2, a1)
    if both_directed:
        if same_way:
            return 1, ("Same tension, resolved the same way" if row_kind == anchor_kind
                       else "Same tension, the same duty type gave way")
        if other_way:
            return 2, ("Same tension, resolved the opposite way" if row_kind == anchor_kind
                       else "Same tension, the other duty type gave way")
    elif same_way or other_way:
        return 1, "Same pair of duty types"
    # One type matches: the strongest single match, in the order of
    # _type_relation's ranks 3 to 6 (row role, anchor role).
    anchor_directed = anchor_kind in _DIRECTED
    for rank, ri, ai in ((3, 0, 1), (4, 1, 0), (5, 1, 1), (6, 0, 0)):
        if not related((r1, r2)[ri], (a1, a2)[ai]):
            continue
        here = _ROLE_HERE[anchor_kind][ai] if anchor_directed else "A duty type here"
        also = both_directed and ri == ai
        verb, other = _ROLE_THERE[row_kind][ri]
        # The other duty there is named when the roles match ("also") or the
        # anchor has no direction; otherwise the role change says enough.
        suffix = other if (also or not anchor_directed) else ""
        # An open tension lists its duties in label order, so the side of the
        # anchor that matched carries no role and must not set the rank: rows of
        # one text stay together, ranked by their role there alone.
        if not anchor_directed:
            rank = 3 + ri
        return rank, f"{here} {verb.format(also='also ' if also else '')}{suffix}"
    return None


def _type_display(type_local, g=None) -> str | None:
    """Prose form of a type: the class rdfs:label from the shared ontology tiers
    (the CamelCase split mangles a fragment lacking a capital, for example
    'Safety Withdrawaland Notification Obligation'), falling back to the
    CamelCase split when no label is available."""
    import re
    if not type_local:
        return None
    g = g if g is not None else _intermediate_graph()
    parts = []
    for local in _split_types(type_local):
        label = g.value(rdflib.URIRef(_INTERMEDIATE_NS + local), RDFS.label)
        parts.append(str(label) if label is not None
                     else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", local))
    return "; ".join(parts) if parts else None


def refresh_band_index(case_id: int) -> int:
    """Rebuild this case's rows in the cross-case defeasibility index from its committed
    TTL. One row per resolved prevailsOver (winner, loser) pair, with embeddings of both
    obligation labels and of the joined defeasibleUnder context labels precomputed
    for the pairwise ranking, and one row per obligation pair a resolution without
    defeat settles (kind specification). Rows are marked fresh when the TTL carries the
    fresh-architecture proeth-prov:synthesisLiteral marker; only fresh rows enter the
    dynamic band. Idempotent (clears the case's existing rows first). Returns the number
    of rows written. Called at commit time after edge materialization."""
    from app.models import db
    from app.models.defeasibility_band_index import DefeasibilityBandIndex
    from app.services.embedding.embedding_service import EmbeddingService

    DefeasibilityBandIndex.query.filter_by(case_id=case_id).delete()

    try:
        g = load_case_graph(case_id)
    except FileNotFoundError:
        # No committed TTL -> leave the case with no index rows.
        db.session.commit()
        return 0

    _competes, prevails, defeasible = _trio_edges(g)
    seen = set()
    pairs = []
    for winner, loser, w_uri, l_uri in prevails:
        if (winner, loser) in seen:
            continue
        seen.add((winner, loser))
        pairs.append((winner, loser, w_uri, l_uri))

    fresh = next(g.triples((None, _FRESH_MARKER, None)), None) is not None
    emb = EmbeddingService.get_instance()
    label_vec = {}

    def _vec(text):
        if text not in label_vec:
            label_vec[text] = emb.get_embedding(text)
        return label_vec[text]

    for winner, loser, w_uri, l_uri in pairs:
        contexts = sorted(set(defeasible.get(loser, [])))
        ctx_txt = _context_text(contexts)
        db.session.add(DefeasibilityBandIndex(
            case_id=case_id,
            kind="override",
            winner_label=winner,
            loser_label=loser,
            context_labels=contexts,
            loser_embedding=_vec(loser),
            winner_embedding=_vec(winner),
            context_embedding=_vec(ctx_txt) if ctx_txt else None,
            winner_type=_intermediate_type(g, w_uri),
            loser_type=_intermediate_type(g, l_uri),
            fresh=fresh,
        ))
    # The pairs the resolutions without defeat settle: first applies, second is
    # limited. They carry no
    # defeasibleUnder context and enter the type-level table only.
    resolutions = _resolution_pairs(g)
    for r in resolutions:
        db.session.add(DefeasibilityBandIndex(
            case_id=case_id,
            kind=r["kind"],
            winner_label=r["first"],
            loser_label=r["second"],
            context_labels=[],
            winner_embedding=_vec(r["first"]),
            loser_embedding=_vec(r["second"]),
            context_embedding=None,
            winner_type=r["first_type"],
            loser_type=r["second_type"],
            fresh=fresh,
        ))
    db.session.commit()
    return len(pairs) + len(resolutions)


def _cosine(a, b) -> float:
    import numpy as np
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


# Band-2 score floor: candidates below it are omitted and the view says no
# sufficiently similar resolution is indexed, instead of showing top-5
# regardless of similarity (without a floor, matches scoring around 0.36
# appear under a "same tension" heading). The floor ranks only candidates that
# share a duty type with the anchor (get_cross_case_band_dynamic), so a later
# case cannot carry a tension between other duties past it; on the index of
# 2026-12-19 no pair of different tensions scored above 0.392.
MIN_BAND_SCORE = 0.45


def _band_score(anchor_vecs: dict, row) -> float | None:
    """Pairwise tension similarity between the anchor conflict and one index row.

    A tension is the PAIR of obligations, so both endpoints are matched with equal
    weight, plus the licensing context in embedding space:

        score = 0.7 * (0.5*cos(winner) + 0.5*cos(loser)) + 0.3 * cos(contexts)

    Contexts are compared in embedding space because case-minted context labels
    rarely recur across cases, which makes exact-label overlap structurally inert.
    The context term is 0 when either side has no defeasibleUnder contexts. Returns
    None for rows without a winner embedding, which the caller skips.
    """
    if row.loser_embedding is None or row.winner_embedding is None:
        return None
    pair = 0.5 * _cosine(anchor_vecs["winner"], row.winner_embedding) \
        + 0.5 * _cosine(anchor_vecs["loser"], row.loser_embedding)
    ctx = 0.0
    if anchor_vecs.get("context") is not None and row.context_embedding is not None:
        ctx = _cosine(anchor_vecs["context"], row.context_embedding)
    return 0.7 * pair + 0.3 * ctx


def _band_anchor(case_data: dict) -> dict | None:
    """The pair the cross-case band compares: the featured resolved conflict
    (kind override); else the principal resolution without defeat (kind
    specification); else the first open tension (kind open). first is the duty
    that prevails or applies, second the one that yields or is limited; an open
    tension has no direction."""
    conflicts = case_data.get("conflicts") or []
    featured = next((c for c in conflicts if c.get("featured")),
                    conflicts[0] if conflicts else None)
    if featured:
        return {"kind": "override", "first": featured["winner"], "second": featured["loser"],
                "first_type": featured.get("winner_type"),
                "second_type": featured.get("loser_type"),
                "contexts": featured.get("contexts", [])}
    for key in ("resolution_pairs", "open_tensions"):
        items = case_data.get(key) or []
        if items:
            e = items[0]
            return {"kind": e["kind"], "first": e["first"], "second": e["second"],
                    "first_type": e.get("first_type"), "second_type": e.get("second_type"),
                    "contexts": []}
    return None


def _band_label(anchor: dict) -> str:
    """The band label, generated from the anchor pair (no hand-written prose).
    Kept article-free so it reads correctly whether the labels are common-noun
    obligations or engineer-prefixed."""
    first, second = anchor["first"], anchor["second"]
    if anchor["kind"] == "override":
        return f"{second} yields to {first}"
    if anchor["kind"] == "specification":
        return f"{second} limited in scope, {first} applies"
    return f"{first} and {second}, open tension"


def get_cross_case_band_dynamic(anchor_case_id: int, case_data: dict) -> dict | None:
    """Cross-case band assembled from the commit-time index instead of a curated set.

    The anchor is the featured resolved conflict, else the principal resolution
    without defeat, else the first open tension (_band_anchor). Every other
    fresh-architecture case's indexed pair that shares at least one duty type with
    the anchor enters the type-level table, whatever the kind of its resolution
    (_pair_relation). When the anchor is a resolved conflict, the override rows
    that share a duty type are also ranked with the pairwise metric in
    _band_score: the best-scoring pattern per case, the MIN_BAND_SCORE floor, up
    to five rows. The duty-type condition holds by construction as the index
    grows, which a similarity floor alone cannot: an anchor or row without
    recorded types yields no closest match. Only fresh index rows are ranked:
    legacy prior-extraction patterns carry citation-bearing labels and predate the
    entity contract, so they are excluded. Returns None when the case has no
    anchor or the index holds no other fresh cases; returns a band with empty rows
    when candidates exist but none clears the floor (the view renders that state
    explicitly).
    """
    anchor = _band_anchor(case_data)
    if not anchor:
        return None

    from app.models import Document
    from app.models.defeasibility_band_index import DefeasibilityBandIndex

    candidates = DefeasibilityBandIndex.query.filter(
        DefeasibilityBandIndex.case_id != anchor_case_id,
        DefeasibilityBandIndex.fresh.is_(True),
    ).all()
    if not candidates:
        return None

    def _kind(r):
        return getattr(r, "kind", None) or "override"

    a_kind = anchor["kind"]
    a1, a2 = anchor["first_type"], anchor["second_type"]

    # Type comparison walks the rdfs:subClassOf chain of the shared ontology
    # tiers, with the ancestors memoized per call.
    ontology = _intermediate_graph()
    _ancestor_cache: dict = {}

    def _ancestors(local):
        if local not in _ancestor_cache:
            _ancestor_cache[local] = _type_ancestors(local, ontology)
        return _ancestor_cache[local]

    def _related(a, b):
        return _types_related(a, b, _ancestors)

    # Type relation of every candidate to the anchor, computed once: it gates the
    # closest matches and builds the type-level rows.
    relation = {}
    for r in candidates:
        if r.winner_type and r.loser_type and (a1 or a2):
            relation[id(r)] = _pair_relation(_kind(r), r.winner_type, r.loser_type,
                                             a_kind, a1, a2, _related)

    rows = []
    if a_kind == "override":
        from app.services.embedding.embedding_service import EmbeddingService
        emb = EmbeddingService.get_instance()
        anchor_ctx_txt = _context_text(anchor["contexts"])
        anchor_vecs = {
            "winner": emb.get_embedding(anchor["first"]),
            "loser": emb.get_embedding(anchor["second"]),
            "context": emb.get_embedding(anchor_ctx_txt) if anchor_ctx_txt else None,
        }
        best = {}  # case_id -> (score, row)
        for r in candidates:
            if _kind(r) != "override" or relation.get(id(r)) is None:
                continue  # a resolution without defeat, or no shared duty type
            score = _band_score(anchor_vecs, r)
            if score is None:
                continue
            current = best.get(r.case_id)
            if current is None or score > current[0]:
                best[r.case_id] = (score, r)

        top = sorted(best.values(), key=lambda pair: pair[0], reverse=True)[:5]
        for score, r in top:
            if score < MIN_BAND_SCORE:
                continue
            doc = Document.query.get(r.case_id)
            meta = doc.doc_metadata if (doc and isinstance(doc.doc_metadata, dict)) else {}
            rows.append({
                "case_id": r.case_id,
                "title": doc.title if doc else f"Case {r.case_id}",
                "case_number": meta.get("case_number", ""),
                "matches": [{
                    "winner": r.winner_label,
                    "loser": r.loser_label,
                    "contexts": sorted(r.context_labels or []),
                }],
                "score": round(score, 3),
            })
    # Type-level recurrence: match on the generic duty concepts the endpoints
    # instantiate (winner_type / loser_type, along the subClassOf chain). Types are
    # shared vocabulary across cases, so this needs no embedding and no floor, and
    # it surfaces the patterns the similarity ranking cannot: the same duty TYPE
    # yielding in another case, appearing on the OPPOSITE side of a resolution, or
    # limited in scope against the same other type (the context-indexed
    # defeasibility the learning claim needs).
    type_rows = []
    seen_pairs = set()
    for r in candidates:
        rel = relation.get(id(r))
        if rel is None:
            continue
        key = (r.case_id, _kind(r), r.winner_type, r.loser_type)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        doc = Document.query.get(r.case_id)
        meta = doc.doc_metadata if (doc and isinstance(doc.doc_metadata, dict)) else {}
        # Rank 1-2 match BOTH endpoints (genuinely the same tension); ranks 3-6
        # share only one duty type. The heading promises "the same tension", so
        # the weaker rows have to be visually separated or they read as if the
        # board had ruled on this pairing when it did not.
        type_rows.append({
            "rank": rel[0],
            "relation": rel[1],
            "group": "same" if rel[0] <= 2 else "related",
            "kind": _kind(r),
            "how": RESOLUTION_HOW.get(_kind(r), _kind(r)),
            "case_id": r.case_id,
            "case_number": meta.get("case_number", ""),
            "title": doc.title if doc else f"Case {r.case_id}",
            "winner_type_display": _type_display(r.winner_type, ontology),
            "loser_type_display": _type_display(r.loser_type, ontology),
        })
    # Within a rank the kind comes before the case, so the rows of one
    # relation text sit together.
    type_rows.sort(key=lambda t: (t["rank"], _KIND_ORDER.get(t["kind"], len(_KIND_ORDER)),
                                  t["case_id"]))

    type_patterns = {
        "anchor_kind": a_kind,
        # first: prevails or applies; second: yields or is limited (no direction
        # for an open tension).
        "winner_type_display": _type_display(a1, ontology),
        "loser_type_display": _type_display(a2, ontology),
        "rows": type_rows,
    }
    return {"label": _band_label(anchor), "keyword": anchor["second"], "rows": rows,
            "floor": MIN_BAND_SCORE, "dynamic": True, "anchor_kind": a_kind,
            "type_patterns": type_patterns}


def build_defeasibility_view(case_id: int) -> dict:
    """Assemble both bands for the case. Raises FileNotFoundError if the case has no
    committed ontology yet."""
    case_data = get_case_conflicts(case_id)
    # The dynamic band is deterministic between commits (commit-time index +
    # sorted conflict order).
    cross_case = get_cross_case_band_dynamic(case_id, case_data)

    # Hover lookup over the entities the view renders: the anchor case plus the comparison
    # cases. Each entry links to its own committed OntServe ontology. The anchor case wins
    # on a label collision (cross-case labels are engineer-prefixed, so collisions are rare).
    lookup = {}
    cids = [case_id] + ([r["case_id"] for r in cross_case["rows"]] if cross_case else [])
    for cid in cids:
        try:
            g = load_case_graph(cid)
        except FileNotFoundError:
            continue
        for key, entry in _entity_index(g, cid).items():
            lookup.setdefault(key, entry)

    return {
        "case_conflicts": case_data,
        "cross_case": cross_case,
        "entity_lookup": lookup,
        # The whole competition structure rendered on the OntServe side (the
        # Obligation Competition panel on the case-ontology page).
        "ontserve_panel_path": f"/ontology/proethica-case-{case_id}#section-competition",
    }
