"""Per-case verification gate: the commit-time chokepoint.

Runs the verifier on a case's entities AFTER extraction but BEFORE they are committed and
canonicalized into the extended ontology (wired in run_commit_task, just before
commit_selected_entities -> _commit_classes_to_intermediate writes discoveredInCase to disk). Two
jobs, matching the two verifier checks:

  - Over-reach (the loop-breaker): a duty class whose definition asserts more than the case holds
    is DROPPED at high confidence (4 of 5 votes) so it never canonicalizes and never gets injected
    back into later extractions. Each duty individual typed to a dropped class is judged by the
    same panel on its own statement (step 2b). Lower-confidence flags are recorded, not deleted.
    Runs on the direct entity_label / entity_definition columns -- no quote parsing needed.
  - Verbatim grounding: each non-verbatim quote is re-grounded to a confirmed span; an entity whose
    every quote is unsupportable is a fabrication and is dropped. Operates on the entity 'quotes'.

The gate returns a GateResult; the caller applies it (filter the committed entity_ids by `dropped`,
rewrite quotes from `corrected_quotes`). The gate itself is pure: it decides, it does not mutate
temp_rdf, so it is unit-testable on plain dicts.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from app.services.extraction.extraction_verifier import (
    verify_and_reground, detect_overreach, _verbatim,
)
from app.services.extraction.quote_grounding import _tokens, verbatim_span

logger = logging.getLogger(__name__)

_DUTY_COMPONENTS = {'obligations', 'constraints'}

# Rows the matcher LINKED at or above this confidence, whose quotes are already
# verbatim spans of the case, are left unjudged: the
# grounding call would change nothing and the over-reach panel judges the
# EXISTING class they reuse, not a new one. These rows would otherwise be the
# largest model cost of the commit.
LINKED_SKIP_CONFIDENCE = 0.90

# properties.*Class keys that name the class an individual instantiates.
_CLASS_REF_KEYS = ('obligationClass', 'constraintClass', 'stateClass', 'roleClass',
                   'principleClass', 'capabilityClass', 'resourceClass')

# The seven pass-1/2 components whose extraction contract ALWAYS carries verbatim
# textReferences (100 percent of rows in the gold corpus). A quoteless
# row here is a contract breach, so the gate requires a confirmed grounding span
# for it (repair-first: a found span is attached as the entity's quotes; no span
# is a fabrication drop). Step-4 synthesis families and the Step-3 temporal
# records are excluded -- they are derived analysis records whose grounding
# contracts differ (causalLanguage, evidence) and are legitimately quoteless.
_GROUNDED_COMPONENTS = {'roles', 'states', 'resources', 'principles',
                        'obligations', 'constraints', 'capabilities'}

_OVERREACH_VOTES = 5
_OVERREACH_DROP_AT = 4   # supermajority of a 5-vote panel: cuts the run-to-run variance of a 3/3-unanimous
                         # threshold (where a single dissenter blocks a clear over-reach),
                         # while 4/5 keeps false drops near zero. Below 4/5 is flagged, not dropped.


@dataclass
class GateResult:
    corrected_quotes: Dict[object, List[str]] = field(default_factory=dict)   # {entity_id: [verbatim spans]}
    dropped: List[tuple] = field(default_factory=list)                        # [(entity_id, label, reason)]
    flagged: List[tuple] = field(default_factory=list)                        # [(entity_id, label, reason, limiting_quote)]
    repaired_quoteless: set = field(default_factory=set)                      # entity_ids whose quotes are GATE-ATTACHED (model emitted none)
    snapped_only: set = field(default_factory=set)                            # entity_ids whose quotes were all verbatim and only changed spelling (the L5 snap)
    skipped: List[tuple] = field(default_factory=list)                        # [(entity_id, label, reason)] linked rows left unjudged
    kept_instances: List[tuple] = field(default_factory=list)                 # [(entity_id, label, dropped class, parent IRI of its row, votes_for, votes_total)] step 2b
    report: Dict = field(default_factory=dict)

    @property
    def dropped_ids(self) -> set:
        return {d[0] for d in self.dropped}


def verify_case_entities(entities: List[Dict], case_text: str, case_id, model: Optional[str] = None) -> GateResult:
    """Decide the commit fate of a case's entities.

    ``entities``: dicts with 'id', 'label', 'definition', 'quotes' (list), 'component' (extraction_type),
    'storage_type' ('class'|'individual'), 'class_ref' (the class label a duty individual instantiates) and
    optionally 'class_refs' (every class the individual references: properties.*Class, rdf_json_ld.types,
    the matched class) and 'match_confidence' (the matcher's link confidence, see LINKED_SKIP_CONFIDENCE).
    A class row may carry 'parent' (the parent IRI recorded on the row, see parent_of), reported with
    a kept individual of that class when the class is dropped.
    Returns a GateResult; the caller applies the drops, quote rewrites and re-typing. Pure / no side effects."""
    from model_config import ModelConfig
    model = model or ModelConfig.get_claude_model("gate")
    res = GateResult()
    # Copies keep the gate pure: the require_quote annotation below must not
    # leak into the caller's dicts.
    entities = [dict(e) for e in entities]

    # 0. Null/empty labels -> drop (deterministic).
    live: List[Dict] = []
    for e in entities:
        if not str(e.get('label') or '').strip():
            res.dropped.append((e.get('id'), '(empty label)', 'empty label'))
        else:
            live.append(e)

    # 0b. Linked rows with verbatim quotes need no model judgment here. An individual
    #     among them that is typed to a class dropped in step 2 is judged in step 2b.
    token_string = " ".join(_tokens(case_text))
    skipped_rows: List[Dict] = []
    judged: List[Dict] = []
    skipped_snaps = 0
    for e in live:
        if _linked_verbatim(e, token_string):
            skipped_rows.append(e)
            res.skipped.append((e.get('id'), e.get('label'),
                                f"linked at {float(e.get('match_confidence')):.2f} with verbatim quotes"))
            skipped_snaps += _snap_skipped_quotes(e, case_text, res)
        else:
            judged.append(e)
    live = judged

    # 1. Verbatim grounding over every live entity: re-ground paraphrases, drop full fabrications.
    #    Quoteless rows in the grounded components take the same pass (require_quote): a confirmed
    #    span repairs them, no span drops them -- closing the text_references=[] bypass.
    gverdicts = []
    if live:
        for e in live:
            e['require_quote'] = (e.get('component') or '').lower() in _GROUNDED_COMPONENTS
        gverdicts = verify_and_reground(case_text, live, model=model)
        for e, v in zip(live, gverdicts):
            if v.unsupported and not v.regrounded and not v.kept_verbatim:
                if (e.get('component') or '').lower() in _GROUNDED_COMPONENTS:
                    reason = ('fabrication: no quote has a supporting span' if e.get('quotes')
                              else 'quoteless: no case span supports the label/definition')
                    res.dropped.append((e.get('id'), e.get('label'), reason))
                else:
                    # Temporal/synthesis rows are referenced by sibling rows
                    # (Allen relations, timeline entries, causal chains), so an
                    # ungrounded one is flagged for review, never auto-dropped:
                    # dropping it would commit dangling case-ns references from
                    # the siblings that survive.
                    res.flagged.append((e.get('id'), e.get('label'),
                                        'ungrounded quotes (kept: sibling rows reference it)', ''))
            elif v.regrounded or v.unsupported or _snapped(v):
                # the quote set changed (some re-grounded, some unsupported dropped,
                # a quoteless entity gained its grounding span, or a verbatim quote was
                # snapped to the case's own characters)
                res.corrected_quotes[e.get('id')] = v.kept_verbatim + v.regrounded
                if _snapped(v) and not v.regrounded and not v.unsupported and e.get('quotes'):
                    # every quote was already a verbatim span; only its spelling changed, so
                    # the audit trail must not call the row re-grounded
                    res.snapped_only.add(e.get('id'))
                if not e.get('quotes'):
                    # Gate-attached, not model-extracted: the distinction must
                    # survive into the audit trail (the committed TTL will
                    # attribute the quote to the model otherwise).
                    res.repaired_quoteless.add(e.get('id'))

    # 2. Over-reach over the surviving duty CLASSES (obligations + constraints), multi-vote. Detection runs
    #    on classes because that is where the canonicalization/injection loop lives. The duty individuals
    #    typed to a dropped class are then judged on their own statements (step 2b).
    duties = [e for e in live
              if (e.get('component') or '').lower() in _DUTY_COMPONENTS
              and (e.get('storage_type') or 'class') == 'class'
              and e.get('id') not in res.dropped_ids]
    overreach_dropped_labels = set()
    if duties:
        # Judge once per NORMALIZED label and apply the verdict to the whole
        # variant group: label variants ('Professional Accountability
        # Obligation' vs 'ProfessionalAccountabilityObligation') collapse to
        # the SAME committed URI, so a 5/5 drop on one variant is silently
        # negated if a twin survives its own panel (the dropped duty would be
        # committed anyway through its spaced-label twin).
        groups: Dict[str, List[Dict]] = {}
        for e in duties:
            groups.setdefault(_norm_label(e.get('label')), []).append(e)
        reps = [members[0] for members in groups.values()]
        overs = detect_overreach(case_text, reps, model=model, votes=_OVERREACH_VOTES)
        for rep, v in zip(reps, overs):
            if not v.overreach:
                continue
            members = groups[_norm_label(rep.get('label'))]
            if v.votes_for >= _OVERREACH_DROP_AT:
                for e in members:
                    res.dropped.append((e.get('id'), e.get('label'),
                                        f'over-reach ({v.votes_for}/{v.votes_total}): {v.reason}'))
                    overreach_dropped_labels.add(_norm_label(e.get('label')))
            else:
                for e in members:
                    res.flagged.append((e.get('id'), e.get('label'), v.reason, v.limiting_quote))

    # 2b. The individuals typed to a dropped class (matched by every NORMALIZED class reference the row
    #     carries -- properties.*Class, rdf_json_ld.types and the matched class -- so a label variant or a
    #     types-only reference is found). The panel rejected the DEFINITION the run gave the class; an
    #     individual states its own duty, which may hold at the scope the case gives it (the conditional
    #     reporting duty of 86 under a class defined as unconditional). So the same panel judges each duty
    #     individual of a dropped class on its own label and statement: 4/5 drops it, a lower majority
    #     flags it, otherwise it is kept and reported in kept_instances with the parent recorded on the
    #     dropped class row (the caller types it to that parent when the shared ontology does not
    #     establish the class, see kept_instance_retypes). Skipped linked rows are judged too. A row of
    #     another component typed to a dropped duty class states no duty to judge and is dropped.
    if overreach_dropped_labels:
        parents = {}
        for e in duties:
            if _norm_label(e.get('label')) in overreach_dropped_labels and e.get('parent'):
                parents.setdefault(_norm_label(e.get('label')), str(e.get('parent')))
        instances: List[tuple] = []
        for e in live + skipped_rows:
            if e.get('id') in res.dropped_ids:
                continue
            if (e.get('storage_type') or '') != 'individual':
                continue
            hit = next((ref for ref in _class_refs(e)
                        if _norm_label(ref) in overreach_dropped_labels), None)
            if not hit:
                continue
            if (e.get('component') or '').lower() in _DUTY_COMPONENTS:
                instances.append((e, hit))
            else:
                res.dropped.append((e.get('id'), e.get('label'),
                                    f"instance of dropped duty class '{hit}' (no duty statement to judge)"))
        if instances:
            iverdicts = detect_overreach(case_text, [e for e, _hit in instances], model=model,
                                         votes=_OVERREACH_VOTES)
            for (e, hit), v in zip(instances, iverdicts):
                if v.overreach and v.votes_for >= _OVERREACH_DROP_AT:
                    res.dropped.append((e.get('id'), e.get('label'),
                                        f"over-reach ({v.votes_for}/{v.votes_total}): {v.reason} "
                                        f"(instance of dropped class '{hit}')"))
                    continue
                if v.overreach:
                    res.flagged.append((e.get('id'), e.get('label'), v.reason, v.limiting_quote))
                res.kept_instances.append((e.get('id'), e.get('label'), hit,
                                           parents.get(_norm_label(hit), ''), v.votes_for, v.votes_total))

    res.report = {
        'case_id': case_id,
        'entities': len(entities),
        'requoted': len(res.corrected_quotes),
        'snapped': sum(len(_snapped(v)) for v in (gverdicts if live else [])) + skipped_snaps,
        'snapped_ids': sorted(res.snapped_only, key=str),
        'requoted_ids': sorted(res.corrected_quotes, key=str),
        'quoteless_repaired_ids': sorted(res.repaired_quoteless, key=str),
        'dropped': len(res.dropped),
        'flagged': len(res.flagged),
        'skipped': len(res.skipped),
        'dropped_detail': [{'label': l, 'reason': r} for _, l, r in res.dropped],
        'flagged_detail': [{'label': l, 'reason': r, 'limit': q} for _, l, r, q in res.flagged],
        'skipped_detail': [{'label': l, 'reason': r} for _, l, r in res.skipped],
        'kept_instances': len(res.kept_instances),
        'kept_instances_detail': [{'label': l, 'class': c, 'votes': f'{vf}/{vt}'}
                                  for _, l, c, _p, vf, vt in res.kept_instances],
    }
    logger.info(f"[verification-gate] case {case_id}: {len(res.corrected_quotes)} re-grounded, "
                f"{len(res.dropped)} dropped, {len(res.flagged)} flagged, "
                f"{len(res.kept_instances)} individuals of dropped classes kept, "
                f"{len(res.skipped)} linked rows left unjudged")
    return res


def _class_refs(e: Dict) -> List[str]:
    """Every class reference a gate row carries: the explicit 'class_refs' list, else the
    single 'class_ref'."""
    refs = e.get('class_refs')
    if refs:
        return [str(r) for r in refs if r]
    ref = e.get('class_ref')
    return [str(ref)] if ref else []


def _linked_verbatim(e: Dict, token_string: str) -> bool:
    """True when the matcher linked the row at or above LINKED_SKIP_CONFIDENCE and every quote it
    carries is already a verbatim span of the case (nothing for the model to re-ground or re-judge)."""
    conf = e.get('match_confidence')
    if conf is None:
        return False
    try:
        conf = float(conf)
    except (TypeError, ValueError):
        return False
    quotes = [q for q in (e.get('quotes') or []) if q and str(q).strip()]
    if conf < LINKED_SKIP_CONFIDENCE or not quotes:
        return False
    return all(_verbatim(str(q), token_string) for q in quotes)


def _snap_skipped_quotes(e: Dict, case_text: str, res: GateResult) -> int:
    """The linked-row skip spares the model call, not the snap: a quote that passes the token
    test with the wrong characters (a stored "Engineer L" newline "'s scope of work" for a span
    the case spells "Engineer L's scope of work") is still rewritten to the span the case text
    spells and the row recorded as snapped-only. Returns the number of quotes whose spelling
    changed."""
    quotes = [str(q) for q in (e.get('quotes') or []) if q and str(q).strip()]
    snapped = [verbatim_span(q, case_text) or q for q in quotes]
    changed = sum(1 for before, after in zip(quotes, snapped) if before != after)
    if changed:
        res.corrected_quotes[e.get('id')] = snapped
        res.snapped_only.add(e.get('id'))
    return changed


def _snapped(verdict) -> List[str]:
    """The stored quote spellings the verifier replaced by the case's own span (empty for a
    verdict object without the field, e.g. a test double)."""
    snapped = getattr(verdict, 'snapped', None)
    return snapped if isinstance(snapped, list) else []


def gate_quote_marker(gate, entity_id) -> str:
    """The review_notes marker for a row whose quotes the gate rewrote (GateResult.corrected_quotes):
    attached when the model emitted no quote, snapped when every quote was already a verbatim span
    and only its spelling changed, re-grounded when a paraphrase was replaced by a
    verified span or an unsupported quote was dropped."""
    if entity_id in (getattr(gate, 'repaired_quoteless', None) or set()):
        return 'quotes ATTACHED at gate (model emitted none)'
    if entity_id in (getattr(gate, 'snapped_only', None) or set()):
        return 'quotes snapped to the case span at gate'
    return 'quotes re-grounded at gate'


def _norm_label(label) -> str:
    """Collapse a label to the form the committed-URI mapping collapses it to
    (alphanumeric, lowercased): 'Professional Accountability Obligation' and
    'ProfessionalAccountabilityObligation' are the SAME committed class, so
    every gate decision keyed by label must key by this form."""
    return re.sub(r'[^a-z0-9]', '', str(label or '').lower())


def quotes_of(rdf_json_ld: Dict) -> List[str]:
    """Extract an entity's quote list from temp_rdf rdf_json_ld for the gate input. Prefers the full
    properties.textReferences list; the Step-3 temporal JSON-LD shape carries its quotes under the
    top-level proeth:textReferences key instead (read here so a temporal action/event does not
    enter the gate quoteless with its quotes unverified); falls back to source_text."""
    jl = rdf_json_ld or {}
    q = (jl.get('properties') or {}).get('textReferences') or []
    if not q:
        q = jl.get('proeth:textReferences') or []
    if not q and jl.get('source_text'):
        q = [jl['source_text']]
    if isinstance(q, str):
        q = [q]
    return [s for s in q if s and str(s).strip()]


def class_ref_of(rdf_json_ld: Dict) -> str:
    """The class label a duty individual instantiates, from temp_rdf rdf_json_ld (properties.*Class), for
    step 2b -- so an individual whose duty class was dropped for over-reach is found and judged, even
    when it matched a pre-existing class of that label rather than minting a new one."""
    props = (rdf_json_ld or {}).get('properties') or {}
    for k in ('obligationClass', 'constraintClass'):
        v = props.get(k)
        if v:
            return str(v[0] if isinstance(v, list) else v).strip()
    return ''


def class_refs_of(rdf_json_ld: Dict) -> List[str]:
    """Every class an individual row references, for step 2b: the properties.*Class labels, the local
    names of rdf_json_ld.types (the class the commit types the individual to) and the matched class
    local name. Step 2b normalizes each reference, so a label and its CamelCase IRI local name collapse
    to the same key."""
    jl = rdf_json_ld or {}
    props = jl.get('properties') or {}
    refs: List[str] = []
    for k in _CLASS_REF_KEYS:
        v = props.get(k)
        if v:
            refs.append(str(v[0] if isinstance(v, list) else v).strip())
    for type_uri in (jl.get('types') or []):
        s = str(type_uri)
        local = s.split('#')[-1] if '#' in s else s.rsplit('/', 1)[-1]
        if local:
            refs.append(local)
    md = jl.get('match_decision') or {}
    if isinstance(md, dict) and md.get('matches_existing') and md.get('matched_uri'):
        s = str(md['matched_uri'])
        refs.append(s.split('#')[-1] if '#' in s else s.rsplit('/', 1)[-1])
    seen = set()
    out = []
    for r in refs:
        if r and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def parent_of(rdf_json_ld: Dict) -> str:
    """The parent IRI recorded on a class row (rdf_json_ld.parent), or ''."""
    v = (rdf_json_ld or {}).get('parent')
    if isinstance(v, list):
        v = v[0] if v else ''
    return str(v or '').strip()


def _iri_local(iri) -> str:
    s = str(iri or '')
    return s.split('#')[-1] if '#' in s else s.rsplit('/', 1)[-1]


def kept_instance_retypes(gate: GateResult, type_locals_by_id: Dict[object, List[str]],
                          established: Callable[[str], Optional[str]]) -> Dict[object, str]:
    """{entity_id: parent IRI} for the individuals step 2b kept that the publish guard would refuse:
    typed to the dropped class while no shared ontology tier establishes it (a class minted in this
    run). Each takes the parent recorded on the dropped class row when a shared tier establishes that
    parent. An individual of an established class keeps it; one without an established parent is left
    to the guard (unpublished, for review). ``type_locals_by_id`` gives the local names of each row's
    rdf_json_ld.types (publish_guard.individual_type_locals); ``established`` returns the core
    category of an established class local name, or None."""
    out: Dict[object, str] = {}
    for eid, _label, cls, parent, _vf, _vt in gate.kept_instances:
        key = _norm_label(cls)
        locals_ = type_locals_by_id.get(eid) or []
        if not any(_norm_label(loc) == key and established(loc) is None for loc in locals_):
            continue
        if parent and established(_iri_local(parent)) is not None:
            out[eid] = parent
    return out


def retype_individual(rdf_json_ld: Dict, dropped_class: str, parent_iri: str) -> Dict:
    """A copy of an individual's rdf_json_ld typed to ``parent_iri`` in place of ``dropped_class``:
    the matching entries of ``types`` and of the properties.*Class labels are replaced (the label by
    the parent's local name, split at its capitals). Other types and properties are kept."""
    jl = dict(rdf_json_ld or {})
    key = _norm_label(dropped_class)
    types: List[str] = []
    for t in (jl.get('types') or []):
        t = parent_iri if _norm_label(_iri_local(t)) == key else str(t)
        if t not in types:
            types.append(t)
    jl['types'] = types or [parent_iri]
    parent_label = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', _iri_local(parent_iri))
    props = dict(jl.get('properties') or {})
    for k in _CLASS_REF_KEYS:
        v = props.get(k)
        if not v:
            continue
        vals = v if isinstance(v, list) else [v]
        if any(_norm_label(x) == key for x in vals):
            new_vals = [parent_label if _norm_label(x) == key else x for x in vals]
            props[k] = new_vals if isinstance(v, list) else new_vals[0]
    if props:
        jl['properties'] = props
    return jl


def match_confidence_of(rdf_json_ld: Dict, column_value=None):
    """The matcher's link confidence for a row, or None when the row is not linked.

    The recorded decision (rdf_json_ld.match_decision) says whether the row is linked: the storage
    writes the match_confidence column from the decision's confidence whether or not the decision
    linked the row, so a declined decision that carries a confidence must not read as a link. For a
    linked row the column is preferred, then the decision's confidence; a row without
    a recorded decision reads the column as before."""
    md = (rdf_json_ld or {}).get('match_decision') or {}
    if isinstance(md, dict) and md and not md.get('matches_existing'):
        return None
    if column_value is not None:
        try:
            return float(column_value)
        except (TypeError, ValueError):
            pass
    md = (rdf_json_ld or {}).get('match_decision') or {}
    if isinstance(md, dict) and md.get('matches_existing') and md.get('confidence') is not None:
        try:
            return float(md['confidence'])
        except (TypeError, ValueError):
            return None
    return None


def apply_corrected_quotes(rdf_json_ld: Dict, spans: List[str]) -> Dict:
    """Return a copy of rdf_json_ld with EVERY quote-bearing field replaced by the verified verbatim
    ``spans`` (from GateResult.corrected_quotes). The quote is denormalized across four fields and the
    commit reads more than one (properties.textReferences -> proeth:textReferences; properties.sourceText
    and the top-level source_texts/source_text -> proeth-prov:sourceText), so all are rewritten and no
    paraphrase survives into the committed TTL. source_texts keeps its section keys, each mapped to the
    primary span (per-quote section attribution is not recoverable from the grounding pass; the full set
    is preserved in textReferences)."""
    if not spans:
        return rdf_json_ld
    jl = dict(rdf_json_ld or {})
    if '@type' in jl:
        # Step-3 temporal JSON-LD shape: quotes ride the top-level
        # proeth:textReferences key only. The pass-1/2 wrapper fields must not
        # be introduced here -- the temporal commit path iterates prefixed keys
        # and an unprefixed 'properties'/'source_text' key would not survive it.
        jl['proeth:textReferences'] = list(spans)
        return jl
    props = dict(jl.get('properties') or {})
    props['textReferences'] = list(spans)
    props['sourceText'] = list(spans)
    jl['properties'] = props
    jl['source_text'] = spans[0]
    sections = list((jl.get('source_texts') or {}).keys()) or ['facts']
    jl['source_texts'] = {sec: spans[0] for sec in sections}
    return jl
