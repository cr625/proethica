"""
Defeasibility edge extractor.

Emits proethica-core object-property triples
(competesWith, prevailsOver, defeasibleUnder) between previously-extracted
Obligation and State individuals. Unlike the nine concept extractors, this
module does not emit individuals -- only IRI-valued edges between them.

Symmetric closure of competesWith is added in code: the LLM emits one
direction; the extractor emits the inverse. This is necessary because OWL-DL
owl:SymmetricProperty does NOT materialize the inverse triple on disk,
which means SPARQL queries matching on the subject position would
otherwise miss half the edges.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .edge_extractor_base import StreamingEdgeExtractor
from .enhanced_prompts_defeasibility import (
    NarrativeContext,
    ObligationContext,
    StateContext,
    create_defeasibility_prompt,
    defeasibility_system_prompt,
)
from .schemas import DefeasibilityEdge, DefeasibilityEdgeExtractionResult

logger = logging.getLogger(__name__)


_VALID_PREDICATES = {"competesWith", "prevailsOver", "defeasibleUnder"}


# A quote shorter than this cannot show a competition or a precedence.
MIN_QUOTE_WORDS = 5

_QUOTE_MARKS = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"})


def normalize_quote_text(text: Optional[str]) -> str:
    """Whitespace collapsed and typographic quotation marks made straight, so a
    quote is compared with the Board text independently of line breaks and of
    the quotation marks the model chose."""
    return re.sub(r"\s+", " ", (text or "").translate(_QUOTE_MARKS)).strip()


class DefeasibilityEdgeExtractor(StreamingEdgeExtractor):
    """LLM-backed extractor for defeasibility edges.

    The extractor takes already-extracted Obligation and State individuals
    (with their IRIs and key narrative fields) plus optional narrative
    context from related entities (Principles, Constraints), and asks the
    LLM to propose object-property triples drawn exclusively from the
    supplied IRIs.

    The output is a list of `DefeasibilityEdge` Pydantic models. Edges
    referencing IRIs not present in the input lists are dropped with a
    warning. competesWith inverse triples are added in
    `_close_symmetric_competesWith`.

    LLM plumbing (client, model resolution, streaming, truncation recovery)
    lives in `StreamingEdgeExtractor`; this class supplies the system prompt
    and the defeasibility-specific parse/filter/closure/dedupe.
    """

    log_label = "Defeasibility"
    # 32000 = the edge-extractor family convention (rpo uses the same). The
    # budget is shared with the default tier's thinking spend, so a smaller
    # cap (16384) lets a narrative-heavy case exhaust it before or mid-output,
    # leaving an unsalvageable stream and ZERO defeasibility edges even on a
    # resolved-conflict holding.
    default_max_tokens = 32000

    def _default_model(self) -> str:
        """The model split places the defeasibility extractor on the DEFAULT
        tier alongside the other mechanical edge passes. The
        StreamingEdgeExtractor base pins un-pinned extractors to the powerful
        tier, which deterministically judges zero edges on this prompt; the
        default tier is the intended assignment. Explicit override here rather than a base change so RPO
        keeps its powerful-tier default."""
        from model_config import ModelConfig
        return ModelConfig.get_claude_model("default")

    def _system_prompt(self) -> str:
        return defeasibility_system_prompt()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract(
        self,
        case_id: int,
        obligations: List[ObligationContext],
        states: List[StateContext],
        additional_narratives: Optional[List[NarrativeContext]] = None,
        board_sections: Optional[List[Tuple[str, str]]] = None,
    ) -> List[DefeasibilityEdge]:
        """Extract defeasibility edges for one case.

        ``board_sections`` holds the Discussion and Conclusions of the Board
        opinion as (section type, text) pairs. Every edge must quote them: an
        edge is kept only when its source_field is 'boardtext' and its quote is
        found in one of the sections (see ``_verify_board_quotes``).

        Returns an empty list when:
          - there are fewer than two obligations (no competition possible),
          - no Board text is supplied (no evidence an edge could quote),
          - the LLM returns no edges, or
          - every edge produced fails IRI validation.
        """
        if len(obligations) < 2:
            logger.info(
                "Case %s: skipping defeasibility extraction (only %d obligations)",
                case_id, len(obligations),
            )
            return []
        if not board_sections:
            logger.info(
                "Case %s: skipping defeasibility extraction (no Board text)", case_id,
            )
            return []

        prompt = create_defeasibility_prompt(
            obligations=obligations,
            states=states,
            additional_narratives=additional_narratives,
            case_id=case_id,
            board_sections=board_sections,
        )
        self.last_prompt = prompt

        raw_response = self._stream_llm(prompt)
        self.last_raw_response = raw_response
        if not raw_response:
            logger.warning("Case %s: defeasibility LLM returned no response", case_id)
            return []

        edges = self._parse_edges(raw_response)
        edges = self._verify_board_quotes(edges, board_sections, case_id)
        if not edges:
            return []

        valid_obligation_iris = {ob.iri for ob in obligations}
        valid_state_iris = {st.iri for st in states}
        edges = self._filter_invalid_edges(
            edges, valid_obligation_iris, valid_state_iris, case_id
        )
        edges = self._drop_cross_party_pairs(edges, obligations, case_id)
        edges = self._break_prevails_cycles(edges, case_id)

        edges = self._close_symmetric_competesWith(edges)
        edges = self._enforce_joint_emission(edges, case_id)
        edges = self._dedupe_edges(edges)
        self._warn_met_losers(edges, obligations, case_id)

        logger.info(
            "Case %s: emitted %d defeasibility edges (after closure + dedupe)",
            case_id, len(edges),
        )
        return edges

    # ------------------------------------------------------------------
    # Parsing + validation
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_edges(raw: str) -> List[DefeasibilityEdge]:
        """Parse the LLM JSON response into DefeasibilityEdge models.

        Falls back to per-object recovery when the response is truncated
        (e.g. max_tokens cut off the final edge mid-string). Each
        well-formed `{ ... }` chunk inside the response is tried as a
        candidate edge; chunks that fail to parse are dropped.
        """
        from app.utils.llm_utils import extract_json_from_response

        try:
            data = extract_json_from_response(raw)
        except ValueError as e:
            logger.warning(
                "Defeasibility full-JSON parse failed (%s); attempting "
                "per-edge recovery from possibly truncated response", e,
            )
            return DefeasibilityEdgeExtractor._recover_partial_edges(raw)

        # Tolerate either {edges: [...]} or a bare array.
        edge_dicts: List[Dict[str, Any]]
        if isinstance(data, dict) and isinstance(data.get("edges"), list):
            edge_dicts = data["edges"]
        elif isinstance(data, list):
            edge_dicts = data
        else:
            logger.warning(
                "Defeasibility response did not contain an edges array: %r",
                type(data).__name__,
            )
            return []

        try:
            result = DefeasibilityEdgeExtractionResult(edges=edge_dicts)
            return list(result.edges)
        except Exception as e:
            # Fall back to per-edge validation so one bad row does not
            # discard the whole batch.
            logger.warning(
                "Defeasibility batch validation failed (%s); "
                "trying per-edge validation",
                e,
            )
            edges: List[DefeasibilityEdge] = []
            for i, ed in enumerate(edge_dicts):
                try:
                    edges.append(DefeasibilityEdge(**ed))
                except Exception as inner_e:
                    logger.warning(
                        "  defeasibility edge[%d] discarded: %s (data=%r)",
                        i, inner_e, ed,
                    )
            return edges

    @staticmethod
    def _verify_board_quotes(
        edges: List[DefeasibilityEdge],
        board_sections: Optional[List[Tuple[str, str]]],
        case_id: int,
    ) -> List[DefeasibilityEdge]:
        """Keep an edge only when it quotes the Board: source_field 'boardtext'
        and a source_text of at least MIN_QUOTE_WORDS words that occurs, after
        normalization of whitespace and quotation marks, in one of the supplied
        sections. The section is recorded as source_section. The synthesized
        fields of earlier extraction steps are pointers, not evidence: an edge
        that cites one of them is discarded."""
        sections = [(kind, normalize_quote_text(text)) for kind, text in board_sections or []]
        kept: List[DefeasibilityEdge] = []
        other_field = unverified = 0
        for e in edges:
            if e.source_field != "boardtext":
                other_field += 1
                continue
            quote = normalize_quote_text(e.source_text)
            section = None
            if len(quote.split()) >= MIN_QUOTE_WORDS:
                section = next((kind for kind, text in sections if quote in text), None)
            if section is None:
                unverified += 1
                continue
            kept.append(e.model_copy(update={"source_section": section,
                                             "source_individual_iri": None}))
        if other_field or unverified:
            logger.warning(
                "Case %s: discarded %d edge(s) citing a synthesized field and %d "
                "edge(s) whose quote is not found in the Board text",
                case_id, other_field, unverified,
            )
        return kept

    @staticmethod
    def _recover_partial_edges(raw: str) -> List[DefeasibilityEdge]:
        """Salvage edges from a truncated or pre-/post-fixed JSON response.

        Defeasibility edges have flat structure (no nested objects in
        values), so each edge is a minimal `{ ... }` block whose body
        contains no further `{` or `}`. The shared scan in
        `StreamingEdgeExtractor._iter_flat_json_objects` finds such blocks
        anywhere in the response (whether or not the outer "edges" array is
        well-formed), recovering complete edges that landed before the
        max_tokens cutoff.
        """
        edges: List[DefeasibilityEdge] = []
        for obj in StreamingEdgeExtractor._iter_flat_json_objects(raw):
            if "predicate" not in obj or "subject_iri" not in obj:
                continue
            try:
                edges.append(DefeasibilityEdge(**obj))
            except Exception as e:
                logger.debug("  recovered chunk failed validation: %s", e)
        if edges:
            logger.info(
                "Defeasibility partial-recovery salvaged %d edge(s) "
                "from truncated response", len(edges),
            )
        return edges

    @staticmethod
    def _filter_invalid_edges(
        edges: List[DefeasibilityEdge],
        valid_obligation_iris: Set[str],
        valid_state_iris: Set[str],
        case_id: int,
    ) -> List[DefeasibilityEdge]:
        """Drop edges whose IRIs do not appear in the input entity lists.

        This is the IRI-fabrication guard. The prompt forbids invented
        IRIs but the LLM occasionally rewrites fragments (e.g.
        normalizing em-dashes); we silently drop those rather than
        emit dangling triples.
        """
        kept: List[DefeasibilityEdge] = []
        for ed in edges:
            if ed.predicate not in _VALID_PREDICATES:
                logger.warning(
                    "Case %s: dropped edge with invalid predicate %r",
                    case_id, ed.predicate,
                )
                continue

            if ed.subject_iri not in valid_obligation_iris:
                logger.warning(
                    "Case %s: dropped %s edge -- subject IRI not in obligations: %r",
                    case_id, ed.predicate, ed.subject_iri,
                )
                continue

            if ed.predicate != "defeasibleUnder" and ed.subject_iri == ed.object_iri:
                logger.warning(
                    "Case %s: dropped %s edge -- an obligation does not compete "
                    "with itself (irreflexive): %r",
                    case_id, ed.predicate, ed.subject_iri,
                )
                continue

            if ed.predicate == "defeasibleUnder":
                if ed.object_iri not in valid_state_iris:
                    logger.warning(
                        "Case %s: dropped defeasibleUnder edge -- object IRI not "
                        "in states: %r",
                        case_id, ed.object_iri,
                    )
                    continue
            else:
                if ed.object_iri not in valid_obligation_iris:
                    logger.warning(
                        "Case %s: dropped %s edge -- object IRI not in obligations: %r",
                        case_id, ed.predicate, ed.object_iri,
                    )
                    continue

            kept.append(ed)
        return kept

    @staticmethod
    def _break_prevails_cycles(
        edges: List[DefeasibilityEdge], case_id: int,
    ) -> List[DefeasibilityEdge]:
        """Acyclic prevailsOver, the test of the SHACL rule.

        A prevailsOver edge lies on a cycle when its loser reaches its winner
        through prevailsOver (A over B and B over A, or longer). The rankings of
        a cycle contradict one another, so each such edge is replaced by a
        competesWith edge with the same quote: prevailsOver is a subproperty of
        competesWith, so the competition the edges entail stands and only the
        ranking goes. A defeasibleUnder that loses its defeat is then dropped by
        the joint-emission invariant.
        """
        adj: Dict[str, Set[str]] = {}
        for e in edges:
            if e.predicate == "prevailsOver":
                adj.setdefault(e.subject_iri, set()).add(e.object_iri)

        def reaches(start: str, goal: str) -> bool:
            seen, stack = set(), [start]
            while stack:
                node = stack.pop()
                if node == goal:
                    return True
                if node in seen:
                    continue
                seen.add(node)
                stack.extend(adj.get(node, ()))
            return False

        out: List[DefeasibilityEdge] = []
        for e in edges:
            if e.predicate == "prevailsOver" and reaches(e.object_iri, e.subject_iri):
                logger.warning(
                    "Case %s: prevailsOver %r -> %r lies on a cycle; kept as "
                    "competesWith (acyclic prevailsOver)",
                    case_id, e.subject_iri, e.object_iri,
                )
                out.append(e.model_copy(update={"predicate": "competesWith"}))
                continue
            out.append(e)
        return out

    @staticmethod
    def _drop_cross_party_pairs(
        edges: List[DefeasibilityEdge],
        obligations: List[ObligationContext],
        case_id: int,
    ) -> List[DefeasibilityEdge]:
        """Drop a competesWith or prevailsOver edge between two obligations whose
        parties are both known and share none: the two relations link duties of
        the same agent (proethica-core v2.10.25), and a conflict between the
        duties of two parties is not one of them. The test is that of the SHACL
        rule CompetingObligationsSameAgentShape; a pair with an unknown party is
        kept and left to that rule. A defeasibleUnder edge that loses its
        competitor here is dropped later by the joint-emission check."""
        parties = {ob.iri: set(ob.party_iris) for ob in obligations}
        kept: List[DefeasibilityEdge] = []
        for e in edges:
            if e.predicate in ("competesWith", "prevailsOver"):
                a, b = parties.get(e.subject_iri), parties.get(e.object_iri)
                if a and b and not (a & b):
                    logger.warning(
                        "Case %s: dropped %s edge between obligations of different "
                        "parties: %s -> %s", case_id, e.predicate,
                        e.subject_iri, e.object_iri,
                    )
                    continue
            kept.append(e)
        return kept

    @staticmethod
    def _warn_met_losers(edges, obligations, case_id: int) -> None:
        """Specification-vs-defeat review signal.

        A duty the board found SATISFIED was presumptively not subordinated: a
        prevailsOver edge whose loser has compliancestatus met (or a
        defeasibleUnder edge on a met obligation) usually means the extractor
        cast scope-specification as defeat. Warn-only, never drop: the
        discharged-then-superseded pattern legitimately pairs met with yielding, so
        the call needs a human or the prompt-side rubric, not a hard guard.
        """
        status = {
            ob.iri: (ob.compliance_status or "").strip().lower()
            for ob in obligations
        }
        for e in edges:
            flagged = (
                e.object_iri if e.predicate == "prevailsOver"
                else e.subject_iri if e.predicate == "defeasibleUnder"
                else None
            )
            if flagged and status.get(flagged) == "met":
                logger.warning(
                    "Case %s: %s edge against a compliancestatus=met obligation "
                    "(review for specification-cast-as-defeat): %s",
                    case_id, e.predicate, flagged,
                )

    @staticmethod
    def _enforce_joint_emission(
        edges: List[DefeasibilityEdge],
        case_id: int,
    ) -> List[DefeasibilityEdge]:
        """Joint-emission invariant.

        defeasibleUnder links the DEFEATED obligation of a prevailsOver edge to
        the State under which it yields (proethica-core v2.10.25), so a
        defeasibleUnder edge is kept only when a prevailsOver edge of the same
        extraction has its subject as object: the test of the SHACL rule
        DefeasibleSubjectIsDefeatedShape. An obligation that only competes has
        not yielded. The prompt asks the LLM to name the defeat first.
        """
        defeated: Set[str] = {e.object_iri for e in edges if e.predicate == "prevailsOver"}
        kept: List[DefeasibilityEdge] = []
        for e in edges:
            if e.predicate == "defeasibleUnder" and e.subject_iri not in defeated:
                logger.warning(
                    "Case %s: dropped defeasibleUnder edge -- no prevailsOver edge "
                    "of this extraction defeats its subject (joint-emission "
                    "invariant): %r",
                    case_id, e.subject_iri,
                )
                continue
            kept.append(e)
        return kept

    # ------------------------------------------------------------------
    # Symmetric closure + dedupe
    # ------------------------------------------------------------------

    @staticmethod
    def _close_symmetric_competesWith(
        edges: List[DefeasibilityEdge],
    ) -> List[DefeasibilityEdge]:
        """For each (A competesWith B) emit (B competesWith A) if absent.

        owl:SymmetricProperty is asserted in the core ontology, but RDF
        graphs do not materialize the inverse on disk. We materialize it
        here so SPARQL queries that match on the subject position see
        both endpoints of every competition pair. The PROV-O provenance
        of the inverse points back to the same source quote.
        """
        existing: Set[Tuple[str, str]] = {
            (e.subject_iri, e.object_iri)
            for e in edges
            if e.predicate == "competesWith"
        }
        closure: List[DefeasibilityEdge] = []
        for e in edges:
            if e.predicate != "competesWith":
                continue
            inverse_key = (e.object_iri, e.subject_iri)
            if inverse_key in existing:
                continue
            closure.append(
                DefeasibilityEdge(
                    predicate="competesWith",
                    subject_iri=e.object_iri,
                    object_iri=e.subject_iri,
                    source_field=e.source_field,
                    source_text=e.source_text,
                    confidence=e.confidence,
                    source_individual_iri=e.source_individual_iri,
                    source_section=e.source_section,
                )
            )
            existing.add(inverse_key)
        return list(edges) + closure

    @staticmethod
    def _dedupe_edges(edges: List[DefeasibilityEdge]) -> List[DefeasibilityEdge]:
        """Drop duplicate (predicate, subject, object) triples.

        Keeps the highest-confidence instance when duplicates exist. Used
        in case the LLM emits the same edge multiple times under different
        source fields.
        """
        best: Dict[Tuple[str, str, str], DefeasibilityEdge] = {}
        for e in edges:
            key = (e.predicate, e.subject_iri, e.object_iri)
            current = best.get(key)
            if current is None or e.confidence > current.confidence:
                best[key] = e
        return list(best.values())
