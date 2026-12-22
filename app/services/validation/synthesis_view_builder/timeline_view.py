"""Timeline synthesis view for the user-study interface.

TimelineViewMixin: get_timeline_view plus its main-character helpers
(_timeline_agent_action_counts, _timeline_main_character_labels). Relocated
verbatim from builder.py; SynthesisViewBuilder inherits this mixin so self.
resolution is preserved via MRO. The main-character labeller uses the shared
citation regex / tokenizer from text_helpers.
"""
from __future__ import annotations

from typing import Any, Dict, List

from app.models import TemporaryRDFStorage
from app.services.entity.temporal_labels import reasoning_action_name, temporal_labels

from .text_helpers import _CITATION_RE, _match_tokens


class TimelineViewMixin:
    """The Timeline synthesis view + main-character helpers."""


    def get_timeline_view(self, case_id: int) -> Dict[str, Any]:
        """Get Timeline view from Step 3 temporal extraction.

        Returns Actions and Events in temporal sequence with decision-point
        nesting and causal flow. Per HyperText'26 section 3.2:
        - Actions = volitional conduct by identified participants
        - Events = occurrences outside agent control
        - Decision points synthesized in Step 4 nest beneath the Action/Event
          they originate from.

        Data source: `temporal_dynamics_enhanced` rows in `temporary_rdf_storage`
        carry typed JSON-LD with `@type` = `proeth:Action` | `proeth:Event`,
        `proeth:temporalMarker`, `proeth-scenario:isDecisionPoint`,
        `proeth-scenario:alternativeActions`, and obligation links.
        """
        # Load all temporal rows; chronological ordering uses
        # `proeth:temporalSequence` (1-based int) when present and falls back
        # to `id` for rows that carry no temporal sequence.
        temporal_entries = TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='temporal_dynamics_enhanced'
        ).order_by(TemporaryRDFStorage.id).all()

        def _temporal_sort_key(row):
            seq = (row.rdf_json_ld or {}).get('proeth:temporalSequence')
            try:
                seq_int = int(seq) if seq is not None else None
            except (TypeError, ValueError):
                seq_int = None
            # Rows with a sequence sort before rows without one; among the
            # latter, fall back to id (extraction order) as a stable tiebreak.
            return (0, seq_int) if seq_int is not None else (1, row.id)

        temporal_entries = sorted(temporal_entries, key=_temporal_sort_key)

        preferred = temporal_labels(temporal_entries)
        reviewed_actions = {}
        entries = []
        causal_flow = []

        def _uri_fragment(uri: str) -> str:
            frag = uri.split('#')[-1] if '#' in uri else ''
            for prefix in ('Action_', 'Event_'):
                if frag.startswith(prefix):
                    frag = frag[len(prefix):]
                    break
            return frag

        # Precedent-narrative happenings ("In precedent BER Case 94-8,
        # Engineer B ...") are events of CITED cases, not of this one;
        # interleaving them distorts the case's own sequence (they belong in
        # Narrative as setting, not on the timeline). Detected
        # deterministically from the extraction's own phrasing; excluded from
        # display but kept in data for the narrative phase. The exclusion is
        # surfaced in the payload, never silent.
        from app.services.extraction.precedent_filter import (
            is_precedent_narrative_temporal)

        def _is_precedent_narrative(rdf) -> bool:
            return is_precedent_narrative_temporal(
                description=str(rdf.get('proeth:description', '') or ''),
                agent=str(rdf.get('proeth:hasAgent', '') or ''))

        precedent_context_excluded = 0
        seq = 0
        for row in temporal_entries:
            rdf = row.rdf_json_ld or {}
            at_type = rdf.get('@type', '') or ''
            if 'Action' in at_type:
                kind = 'action'
            elif 'Event' in at_type:
                kind = 'event'
            else:
                # Skip Timeline-skeleton, State, and other temporal types that
                # production also excludes from the rendered timeline.
                continue
            if _is_precedent_narrative(rdf):
                precedent_context_excluded += 1
                continue
            if str(rdf.get('proeth:modality') or '').strip().lower() in (
                    'prescribed', 'projected', 'cited', 'context'):
                continue  # no event of the case story (happening_checks.OFF_TIMELINE)
            seq += 1
            alternatives = rdf.get('proeth-scenario:alternativeActions', []) or []

            fulfills = rdf.get('proeth:fulfillsObligation', []) or []
            violates = rdf.get('proeth:violatesObligation', []) or []
            raises = rdf.get('proeth:raisesObligation', []) or []

            entry_iri = rdf.get('@id', '')
            entry = {
                'sequence': seq,
                'kind': kind,
                'label': preferred.get(row.entity_label, row.entity_label),
                'entity_iri': entry_iri,
                'fragment': _uri_fragment(entry_iri),
                'temporal_marker': rdf.get('proeth:temporalMarker', ''),
                'agent': rdf.get('proeth:hasAgent', ''),
                # Per-event role context. Present on backfilled and
                # newly-extracted rows; legacy rows leave it ''
                # and the template falls back to splitting the "(role)" suffix
                # out of `agent` inline.
                'event_role_context': rdf.get('proeth:eventRoleContext', ''),
                'narrative_role': rdf.get('proeth-scenario:narrativeRole', ''),
                'description': rdf.get('proeth:description', ''),
                'alternative_count': len(alternatives) if isinstance(alternatives, list) else 0,
                'fulfills_obligations': fulfills if isinstance(fulfills, list) else [],
                'violates_obligations': violates if isinstance(violates, list) else [],
                'raises_obligations': raises if isinstance(raises, list) else [],
                'decision_points': [],  # filled below by fragment match
                'causal_reasoning': '',  # filled below by fragment match
                'causal_confidence': None,
            }
            if at_type == 'proeth:Action' and row.entity_label in preferred:
                reviewed_actions[row.case_id, row.entity_label] = len(entries)
            entries.append(entry)

            foreseen = rdf.get('proeth:foreseenUnintendedEffects', [])
            if isinstance(foreseen, list):
                for effect in foreseen:
                    causal_flow.append({
                        'from_label': row.entity_label,
                        'to_label': effect,
                        'relation': 'enables'
                    })

        # Match synthesized decision points to their temporal-entry host
        # (same URI-fragment strategy as the production step4 review helper).
        fragment_to_idx = {e['fragment']: i for i, e in enumerate(entries) if e['fragment']}
        dp_rows = TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='canonical_decision_point'
        ).order_by(TemporaryRDFStorage.created_at).all()

        for dp_row in dp_rows:
            data = dp_row.rdf_json_ld or {}
            action_uris = data.get('involved_action_uris') or []
            if not action_uris:
                single = data.get('action_uri') or ''
                if single:
                    action_uris = [single]

            matched_indices = set()
            for uri in action_uris:
                frag = _uri_fragment(uri)
                if frag in fragment_to_idx:
                    matched_indices.add(fragment_to_idx[frag])

            if not matched_indices:
                continue

            from app.services.reviewed_choices import timeline_position
            primary = timeline_position(data, action_uris, fragment_to_idx, matched_indices)
            entries[primary]['decision_points'].append({
                'focus_id': data.get('focus_id', ''),
                'focus_number': data.get('focus_number', 0),
                'entity_label': data.get('description', dp_row.entity_label),
                'options': data.get('options', []) or [],
            })

        # Causal-normative reasoning (Step 4 Phase 2B causal_normative_link
        # rows): why this happening matters normatively, joined by the URI
        # fragment of rdf_json_ld['action_id'] ('case-<id>#<Fragment>').
        # The temporal converter replaces punctuation with underscores,
        # whereas some saved references retain it. For those links also
        # require a unique reviewed action on this timeline and agreement
        # between its original name and both stored references. Queried without
        # _published_filter, like the temporal rows above: a fresh Step-4
        # re-run stores rows unpublished until the next commit.
        cnl_rows = TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='causal_normative_link'
        ).order_by(TemporaryRDFStorage.id).all()
        for row in cnl_rows:
            data = row.rdf_json_ld or {}
            idx = fragment_to_idx.get(_uri_fragment(data.get('action_id') or ''))
            if idx is None and reviewed_actions:
                name = reasoning_action_name(row)
                if name:
                    idx = reviewed_actions.get((row.case_id, name))
            if idx is None:
                continue
            reasoning = (data.get('reasoning') or '').strip()
            if reasoning:
                entries[idx]['causal_reasoning'] = reasoning
                entries[idx]['causal_confidence'] = data.get('confidence')

        # Formal-layer enrichment from the committed case graph, so the
        # event-calculus and Allen layers surface as reader-facing chips and
        # grounding rather than staying TTL-only:
        # - state_changes: proeth-core:initiates/terminates edges (the Berreby
        #   fluent transitions) render as "began/ended <State>" chips.
        # - temporal_relations: resolved Allen relations this entry
        #   participates in, with the verbatim evidence quote, for a
        #   grounding popover.
        try:
            import rdflib
            from rdflib import RDF, RDFS
            from app.services.entity.committed_case_graph import load_case_graph
            _CORE = rdflib.Namespace('http://proethica.org/ontology/core#')
            _PROETH = rdflib.Namespace('http://proethica.org/ontology/intermediate#')
            g = load_case_graph(case_id)
            frag_to_entry = {e['fragment']: e for e in entries if e['fragment']}

            def _label(node):
                return str(next(g.objects(node, RDFS.label), '')) or _uri_fragment(str(node))

            for e in entries:
                e['state_changes'] = []
                e['temporal_relations'] = []

            # A collective attribution needs evidence for both performers
            # on this action. A label match elsewhere in the case is insufficient.
            def _both_engineers_in_model(fragment):
                if not fragment:
                    return False
                action = rdflib.URIRef(f'http://proethica.org/ontology/case/{case_id}#{fragment}')
                performers = set(g.objects(action, _CORE.isPerformedBy))
                return len(performers) == 2 and all(
                    (actor, RDF.type, _CORE.Agent) in g
                    and any((role, RDF.type, _PROETH.EngineerRole) in g
                            for role in g.objects(actor, _CORE.hasRole))
                    for actor in performers
                )

            # Match individual free-text attributions against case Agent labels.
            import re as _re
            def _norm_agent(s):
                s = _re.sub(r'^(the|an|a)\s+', '', (s or '').strip().lower())
                return _re.sub(r'[^a-z0-9 ]', '', s).strip()
            agent_labels = {_norm_agent(str(l)): str(l)
                            for a in g.subjects(RDF.type, _CORE.Agent)
                            for l in g.objects(a, RDFS.label)}
            for e in entries:
                if e['kind'] != 'action' or not e['agent']:
                    e['agent_in_model'] = None  # not applicable
                    continue
                n = _norm_agent(e['agent'].split('(', 1)[0])
                if n == 'both engineers':
                    e['agent_in_model'] = _both_engineers_in_model(e['fragment'])
                    continue
                e['agent_in_model'] = bool(n) and (
                    n in agent_labels
                    or any((n in k or k in n) for k in agent_labels if len(k) > 3))
            for pred, verb in ((_CORE.initiates, 'began'), (_CORE.terminates, 'ended')):
                for s, o in g.subject_objects(pred):
                    entry = frag_to_entry.get(_uri_fragment(str(s)))
                    if entry is not None:
                        entry['state_changes'].append({'change': verb, 'state': _label(o)})
            for rel in g.subjects(RDF.type, _PROETH.TemporalRelation):
                allen = str(next(g.objects(rel, _PROETH.allenRelation), '') or '')
                fe = next(g.objects(rel, _PROETH.fromEntity), None)
                te = next(g.objects(rel, _PROETH.toEntity), None)
                if fe is None or te is None or not allen:
                    continue
                evidence = str(next(g.objects(rel, _PROETH.evidence), '') or '')
                for node, other, direction in ((fe, te, allen), (te, fe, f'{allen} (inverse)')):
                    entry = frag_to_entry.get(_uri_fragment(str(node)))
                    if entry is not None:
                        other_label = _label(other)
                        entry['temporal_relations'].append({
                            'relation': direction, 'other': preferred.get(other_label, other_label),
                            'evidence': evidence[:300]})
        except Exception:  # noqa: BLE001 - enrichment must not break the view
            import logging
            logging.getLogger(__name__).exception(
                f"Timeline formal-layer enrichment unavailable for case {case_id}")
            for e in entries:
                e.setdefault('state_changes', [])
                e.setdefault('temporal_relations', [])

        entries_with_dps = sum(1 for e in entries if e['decision_points'])
        total_dps_attached = sum(len(e['decision_points']) for e in entries)

        return {
            'view_type': 'timeline',
            'count': len(entries),
            'precedent_context_excluded': precedent_context_excluded,
            'action_count': sum(1 for e in entries if e['kind'] == 'action'),
            'event_count': sum(1 for e in entries if e['kind'] == 'event'),
            'decision_point_count': total_dps_attached,
            'entries_with_decision_points': entries_with_dps,
            'entries': entries,
            'causal_flow': causal_flow,
            'description': 'Actions and Events in temporal sequence with decision points '
                          'nested beneath their corresponding entries; causal flow shows '
                          'enables links between actions and events.'
        }

    def _timeline_agent_action_counts(self, case_id: int) -> Dict[str, int]:
        """Count timeline Actions per agent short-name.

        Returns {lowercased 2-word short-name -> number of Actions whose
        `proeth:hasAgent` resolves to that short-name}. Composite/conjunctive
        agents (still carrying a parenthetical role, "and"/"/" joiners after
        split_agent_role) are skipped: they name multiple actors and cannot be
        attributed to a single character. Events are excluded (no agent).
        """
        from collections import Counter
        rows = TemporaryRDFStorage.query.filter_by(
            case_id=case_id, extraction_type='temporal_dynamics_enhanced'
        ).all()
        counts: Counter = Counter()
        for r in rows:
            rdf = r.rdf_json_ld or {}
            if 'Action' not in (rdf.get('@type', '') or ''):
                continue
            agent = (rdf.get('proeth:hasAgent') or '').strip()
            if not agent or agent.lower() == 'unknown':
                continue
            low = agent.lower()
            # Skip composites: a clean agent has no parenthetical role left
            # (split_agent_role moves it into eventRoleContext) and no
            # conjunctive joiner.
            if '(' in agent or ' and ' in low or ' and/or ' in low or '/' in agent:
                continue
            words = agent.split()
            short = ' '.join(words[:2]).lower() if len(words) >= 2 else low
            counts[short] += 1
        return dict(counts)

    def _timeline_main_character_labels(
        self, case_id: int, characters: List[Dict[str, Any]]
    ) -> Dict[str, int]:
        """Resolve multi-action timeline agents to narrative characters.

        Returns ``{character_label: action_count}`` for every character that is
        the agent of >=2 timeline Actions, so the caller can mark it ``is_main``
        A first-two-words label match is not enough: Step-3 emits clean generic
        agent names ("City Council", "Professional Engineer") while Phase-4 characters carry
        descriptive role-derived labels ("City Municipal Government Client",
        "Part-Time City Engineer Advisory Design") that share no reliable key,
        so a raw label match promotes nothing.

        Two stages per agent:
          1. **Prefix match** — a character whose short-name (first two words,
             or three when word three is a single-letter NSPE disambiguator)
             equals the agent's short-name, or whose label starts with the
             agent string. This covers clean labels such as "Engineer A".
          2. **Token-overlap fallback** (only when stage 1 finds nothing) —
             score each character by shared tokens between the agent text
             (``hasAgent`` + its ``eventRoleContext``) and the character text
             (label + role_type + professional_position). ``eventRoleContext``
             is what bridges the synonym gap ("municipal decision-making body"
             links "City Council" to "...Municipal Government Client"). Promote
             the argmax plus exact ties, requiring a minimum overlap and at most
             two ties so a non-distinctive match (e.g. the bare token "engineer"
             shared by every engineer character) promotes nobody.

        Cited-precedent agents ("Engineer A in BER Case 19-3") are skipped: they
        name actors from other opinions, not present-case agents. `characters`
        is the already-spurious-filtered list, so cited-case characters are not
        candidates either.
        """
        MIN_OVERLAP = 2
        MAX_TIES = 2

        rows = TemporaryRDFStorage.query.filter_by(
            case_id=case_id, extraction_type='temporal_dynamics_enhanced'
        ).all()

        # Aggregate per distinct agent string: count + union of role contexts.
        agent_counts: Dict[str, int] = {}
        agent_contexts: Dict[str, set] = {}
        for r in rows:
            rdf = r.rdf_json_ld or {}
            if 'Action' not in (rdf.get('@type', '') or ''):
                continue
            agent = (rdf.get('proeth:hasAgent') or '').strip()
            if not agent or agent.lower() == 'unknown':
                continue
            low = agent.lower()
            if '(' in agent or ' and ' in low or ' and/or ' in low or '/' in agent:
                continue  # composite / conjunctive: names >1 actor
            if _CITATION_RE.search(agent):
                continue  # cited-precedent actor, not a present-case agent
            agent_counts[agent] = agent_counts.get(agent, 0) + 1
            ctx = (rdf.get('proeth:eventRoleContext') or '').strip()
            agent_contexts.setdefault(agent, set())
            if ctx:
                agent_contexts[agent].add(ctx)

        def _char_short(label: str) -> str:
            parts = label.split()
            if len(parts) >= 3 and len(parts[2]) == 1 and parts[2].isupper():
                return ' '.join(parts[:3]).lower()
            if len(parts) >= 2:
                return ' '.join(parts[:2]).lower()
            return label.lower()

        char_records = []
        for ch in characters:
            label = (ch.get('label') or '').strip()
            if not label:
                continue
            blob = ' '.join([
                label,
                ch.get('role_type') or '',
                ch.get('professional_position') or '',
            ])
            char_records.append({
                'label': label,
                'short': _char_short(label),
                'tokens': _match_tokens(blob),
            })

        promoted: Dict[str, int] = {}

        def _promote(label: str, count: int) -> None:
            promoted[label] = max(promoted.get(label, 0), count)

        for agent, count in agent_counts.items():
            if count < 2:
                continue
            agent_low = agent.lower()
            agent_short = ' '.join(agent.split()[:2]).lower()

            # Stage 1: prefix / short-name match.
            stage1 = [
                c for c in char_records
                if c['short'] == agent_short or c['label'].lower().startswith(agent_low)
            ]
            if stage1:
                for c in stage1:
                    _promote(c['label'], count)
                continue

            # Stage 2: token-overlap fallback bridged by eventRoleContext.
            agent_tokens = _match_tokens(
                agent + ' ' + ' '.join(sorted(agent_contexts.get(agent, set())))
            )
            if not agent_tokens:
                continue
            scored = [
                (len(agent_tokens & c['tokens']), c['label']) for c in char_records
            ]
            best = max((s for s, _ in scored), default=0)
            if best < MIN_OVERLAP:
                continue
            winners = [lbl for s, lbl in scored if s == best]
            if len(winners) > MAX_TIES:
                continue  # too ambiguous to attribute
            for lbl in winners:
                _promote(lbl, count)

        return promoted
