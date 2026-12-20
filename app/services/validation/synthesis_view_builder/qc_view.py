"""Questions & Conclusions (Q&C) synthesis view for the user-study interface.

QCViewMixin: get_qc_view plus the get_questions_view alias. Relocated verbatim
from builder.py; SynthesisViewBuilder inherits this mixin, so self. resolution
(sibling methods + the shared _fetch_class_definitions / _repair_paragraphs that
stay on the core class) is preserved via MRO.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from app.models import Document, TemporaryRDFStorage, db
from app.services.step4_synthesis.qc_refs import is_board_explicit


def _is_board_conclusion(label, data):
    """Use the recorded origin first, then the legacy conclusion number."""
    ref = dict(data)
    if label.startswith('Conclusion_'):
        ref.setdefault('conclusionNumber', label[len('Conclusion_'):])
    return is_board_explicit(ref, 'C')


def _order_board_answers(question):
    """Keep multiple findings for one question in the opinion's numbered order."""
    linked = question['linked_conclusions']
    slots = [i for i, c in enumerate(linked) if c['conclusion_type'] == 'board']
    if len(slots) < 2:
        return
    numbered = {}
    for i in slots:
        match = re.fullmatch(r'Conclusion_([1-9]\d*)', linked[i].get('label') or '')
        if not match or int(match[1]) in numbered:
            return  # Ambiguous numbering. Preserve every item in its original place.
        numbered[int(match[1])] = linked[i]
    for i, number in zip(slots, sorted(numbered)):
        linked[i] = numbered[number]


def _place_board_conclusions(board_questions, unlinked):
    """Display an unpaired opinion in full without guessing between questions."""
    if len(board_questions) == 1 and len(unlinked) == 1 and not unlinked[0].get('has_target'):
        question = board_questions[0]
        if not any(c['conclusion_type'] == 'board' for c in question['linked_conclusions']):
            # The opinion stands on its own. Do not infer a link for a generated explanation.
            question['linked_conclusions'].append(dict(unlinked[0], resolution=None))
            return []
    return unlinked


_NUMBERED_HEADING = re.compile(
    r'(?<!\w)(Situation|Example)\s+([1-9]\d*)(?:[.:]|[—–])\s*', re.IGNORECASE
)


def _numbered_parts(text):
    """Split complete, consecutively numbered sections, including joined sentences."""
    if not isinstance(text, str):
        return []
    text = text.strip()
    headings = list(_NUMBERED_HEADING.finditer(text))
    if len(headings) < 2 or headings[0].start():
        return []
    parts = []
    for i, heading in enumerate(headings):
        if heading[1].lower() != headings[0][1].lower() or heading[2] != str(i + 1):
            return []
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        body = text[heading.end():end].strip()
        if not body:
            return []
        parts.append({'heading': heading[0].strip(), 'body': body})
    return parts


def _add_numbered_facts(question, conclusion, facts):
    """Keep the original answer intact even when its structure is ambiguous."""
    parts = _numbered_parts(facts)
    if not parts:
        return
    findings = _numbered_parts(conclusion['text'])
    if findings and [p['heading'] for p in findings] == [p['heading'] for p in parts]:
        conclusion['numbered_findings'] = [
            dict(finding, facts=fact['body']) for fact, finding in zip(parts, findings)
        ]
    elif (parts[0]['heading'].lower().startswith('example')
          and not _NUMBERED_HEADING.search(conclusion['text'] or '')):
        # One answer covers all examples. Do not restate it as individual rulings.
        question['numbered_examples'] = parts


def _source_facts(metadata):
    """Use only the opinion's Facts section. Text conversions can duplicate lists."""
    section = metadata
    for key in ('sections_dual', 'facts'):
        if not isinstance(section, dict):
            return ''
        section = section.get(key)
    if not isinstance(section, dict):
        return ''
    html = section.get('html')
    if isinstance(html, str) and html.strip():
        return BeautifulSoup(html, 'html.parser').get_text(' ', strip=True)
    return section.get('text') or ''


class QCViewMixin:
    """The Q&C synthesis view for SynthesisViewBuilder."""


    def get_qc_view(self, case_id: int) -> Dict[str, Any]:
        """Get Q&C (Questions and Conclusions) view from Step 4 Phase 2B.

        Returns questions linked to their board/analytical conclusions with:
        - Question text and type classification
        - Conclusions linked to each question via answersQuestions relation
        - Entity involvement breakdown and emergence/resolution overlays
        """
        questions = self._published_filter(TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='ethical_question'
        )).order_by(
            TemporaryRDFStorage.entity_label
        ).all()

        # Also get conclusions for linking
        conclusions = self._published_filter(TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='ethical_conclusion'
        )).all()

        # Resolution patterns (Step 4 Phase 2B) carry the board's weighing
        # process per conclusion. Deliberately NOT wrapped in
        # _published_filter: resolution_pattern rows stay unpublished even on
        # committed cases (verified is_published=false corpus-wide), so the
        # study-mode gate would blank the resolution surface over correct
        # data. This mirrors the timeline mixin's unfiltered temporal query.
        rp_rows = TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='resolution_pattern'
        ).order_by(TemporaryRDFStorage.id).all()

        # Provision text lookup, keyed by code section (e.g., "II.2.a"), so
        # the cited-provision badges below can carry hover popovers with
        # the actual NSPE provision text. Conclusions store citedProvisions
        # as bare code strings; without this lookup the badges read as
        # opaque labels. Two sources are merged, in priority order:
        #   1. Per-case code_provision_reference extractions, which carry
        #      case-specific provision wording when present.
        #   2. The canonical GuidelineSection table (the static NSPE Code),
        #      which fills in any cited provision the per-case extraction
        #      did not surface. The canonical fallback resolves every cited
        #      provision that lacks a per-case extraction row except the
        #      occasional 'Preamble' citation, which is not in the table.
        from app.models.guideline_section import GuidelineSection
        provisions_rows = self._published_filter(TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='code_provision_reference'
        )).all()
        provision_text_lookup: Dict[str, str] = {}
        # Canonical NSPE Code sections (leaf rows only; e.g., III.6.a but
        # not III.6 itself).
        canonical_rows = GuidelineSection.query.all()
        for section in canonical_rows:
            code = (section.section_code or '').strip()
            text = (section.section_text or '').strip()
            if code and text:
                provision_text_lookup[code] = text
        # Parent-section synthesis. Conclusions sometimes cite a parent
        # section (e.g., III.6) where the table only stores the leaves
        # (III.6.a, III.6.b, III.6.c). For each parent code referenced,
        # concatenate the children's texts so the popover still resolves.
        children_by_parent: Dict[str, List[str]] = {}
        for section in canonical_rows:
            code = (section.section_code or '').strip()
            if '.' in code:
                parent = code.rsplit('.', 1)[0]
                if parent and parent != code:
                    children_by_parent.setdefault(parent, []).append(
                        f"{code}: {(section.section_text or '').strip()}"
                    )
        for parent, lines in children_by_parent.items():
            if parent not in provision_text_lookup and lines:
                provision_text_lookup[parent] = ' '.join(lines)
        # Per-case extractions take precedence over canonical text when
        # the case carries case-specific wording.
        for p in provisions_rows:
            code = (p.entity_label or '').strip()
            text = (p.entity_definition or '').strip()
            if code and text:
                provision_text_lookup[code] = text
        # Raw-spelling aliases: citations arrive as 'II.1.c.', 'NSPE I.1',
        # 'I.1 Public Welfare Paramount' etc. (many codes appear under more
        # than one spelling) while the lookup keys are the canonical forms
        # above. Index every entry under
        # its normalized code, then alias each cited raw form to it so the
        # template's raw-key lookups resolve.
        from app.utils.provision_codes import normalize_provision_code
        normalized_lookup = {}
        for k, v in list(provision_text_lookup.items()):
            nk = normalize_provision_code(k)
            if nk:
                normalized_lookup.setdefault(nk, v)
        for c in conclusions:
            rdf = c.rdf_json_ld if isinstance(c.rdf_json_ld, dict) else {}
            for cp in rdf.get('citedProvisions') or []:
                if cp and cp not in provision_text_lookup:
                    t = normalized_lookup.get(normalize_provision_code(cp) or '')
                    if t:
                        provision_text_lookup[cp] = t
        # Resolution patterns cite provisions under their own raw spellings
        # ('I.1.', 'III.8.'); alias those too so the resolution provision
        # chips resolve in the same lookup.
        for r in rp_rows:
            rdf = r.rdf_json_ld if isinstance(r.rdf_json_ld, dict) else {}
            for cp in rdf.get('cited_provisions') or []:
                if cp and cp not in provision_text_lookup:
                    t = normalized_lookup.get(normalize_provision_code(cp) or '')
                    if t:
                        provision_text_lookup[cp] = t

        # Join resolution patterns to conclusions through qc_refs. Stored
        # conclusion_uri keys arrive in the committed-URI form
        # ('case-9#Conclusion_1') or the legacy positional form
        # ('case-11#C1'); BOTH sides normalize through key_aliases with
        # aliases.get(k, k), or a mixed-generation store silently stops
        # joining. The reference list enumerates ALL
        # conclusion rows in id order (the alias-defining enumeration),
        # independent of the published filter above. Rows without a
        # conclusion_uri (case 4 carries three) anchor to nothing and are
        # skipped.
        from app.services.step4_synthesis.qc_refs import conclusion_refs, key_aliases
        conc_rows_all = TemporaryRDFStorage.query.filter_by(
            case_id=case_id,
            extraction_type='ethical_conclusion'
        ).order_by(TemporaryRDFStorage.id).all()
        conc_refs = conclusion_refs(case_id, rows=conc_rows_all)
        aliases = key_aliases(conc_refs, 'C')
        canon_by_conc_id = {
            row.id: aliases.get(ref['uri'] or '', ref['uri'] or '')
            for row, ref in zip(conc_rows_all, conc_refs)
        }
        resolution_by_canon: Dict[str, Dict[str, Any]] = {}
        for r in rp_rows:
            rdf = r.rdf_json_ld if isinstance(r.rdf_json_ld, dict) else {}
            raw_key = (rdf.get('conclusion_uri') or '').strip()
            if not raw_key:
                continue
            resolution_by_canon[aliases.get(raw_key, raw_key)] = {
                'weighing_process': rdf.get('weighing_process') or '',
                'determinative_principles': rdf.get('determinative_principles') or [],
                'determinative_facts': rdf.get('determinative_facts') or [],
                'resolution_conditions': rdf.get('resolution_conditions') or '',
                'resolution_narrative': rdf.get('resolution_narrative') or '',
                'confidence': rdf.get('confidence'),
                'cited_provisions': rdf.get('cited_provisions') or [],
            }

        # Build conclusion lookup by question. Each conclusion is added to
        # the FIRST question listed in its answersQuestions array — its
        # primary target. Earlier code added a conclusion to every question
        # in the array, which produced the case-5 bug where an LLM
        # commentary primarily answering sub-question Q103 (with Q1 as a
        # secondary linkage) appeared under Q1, where the reader had no
        # context for the embedded "In response to Q103:" reference.
        # answersQuestions stores integer question numbers (e.g., 1, 101,
        # 201). Questions use entity_label strings like "Question_1",
        # "Question_101". Normalize keys to entity_label format so the
        # lookup matches.
        board_labels = {
            q.entity_label for q in questions
            if (q.rdf_json_ld or {}).get('questionType', 'board_explicit') == 'board_explicit'
        }
        conclusion_map: Dict[str, list] = {}
        unlinked = []
        for conc in conclusions:
            rdf_data = conc.rdf_json_ld or {}
            answers = rdf_data.get('answersQuestions', []) or []
            conc_label = conc.entity_label or ''
            is_board = _is_board_conclusion(conc_label, rdf_data)
            primary_q = answers[0] if answers else None
            key = f"Question_{primary_q}" if isinstance(primary_q, int) else str(primary_q)
            item = {
                'id': conc.id,
                'label': conc.entity_label,
                'text': conc.entity_definition or rdf_data.get('conclusionText', ''),
                'conclusion_type': 'board' if is_board else 'analytical',
                'cited_provisions': rdf_data.get('citedProvisions', []),
                'also_answers': [a for a in answers[1:] if a != primary_q],
                'resolution': resolution_by_canon.get(canon_by_conc_id.get(conc.id, '')),
            }
            if is_board and key not in board_labels:
                unlinked.append(dict(item, has_target=bool(answers)))
            elif answers:
                conclusion_map.setdefault(key, []).append(item)

        # Secondary linkages: conclusions whose answersQuestions cites this
        # question after its primary target. The primary-only conclusion_map
        # is correct for full-text embedding, but on its own it makes
        # discussed-but-not-primarily-answered questions look unanswered.
        # These render as reference chips, never embedded text.
        secondary_map: Dict[str, list] = {}
        for conc in conclusions:
            rdf_data = conc.rdf_json_ld or {}
            answers = rdf_data.get('answersQuestions', []) or []
            for a in answers[1:]:
                key = f"Question_{a}" if isinstance(a, int) else str(a)
                secondary_map.setdefault(key, []).append({
                    'label': conc.entity_label,
                    'text': conc.entity_definition or rdf_data.get('conclusionText', ''),
                    'is_board': _is_board_conclusion(conc.entity_label or '', rdf_data),
                })

        formatted = []
        for q in questions:
            rdf_data = q.rdf_json_ld or {}
            q_number = q.entity_label  # e.g., "Question_1"
            # Real parent linkage only: sourceQuestion is the board question
            # the LLM generated this analytical question FROM (older rows lack
            # it). A number-offset heuristic (parent = n // 100) would read a
            # CATEGORY code as a parent pointer -- analytical numbering is
            # implicit=101+, tension=201+, theoretical=301+,
            # counterfactual=401+ -- and nest questions under the wrong board
            # question.
            source_q = rdf_data.get('sourceQuestion')
            parent = f"Question_{source_q}" if isinstance(source_q, int) and source_q > 0 else None
            formatted.append({
                'id': q.id,
                'number': q_number,
                'question_text': q.entity_definition,
                'question_type': rdf_data.get('questionType', 'board_explicit'),
                'parent_question': parent,
                'ethical_framework': rdf_data.get('ethicalFramework'),
                'related_provisions': rdf_data.get('relatedProvisions', []),
                'mentioned_entities': rdf_data.get('mentionedEntities', {}),
                'linked_conclusions': conclusion_map.get(q_number, []),
                'secondary_conclusions': secondary_map.get(q_number, []),
            })

        # Build grouped structure: board questions with their sub-questions,
        # split into analytical (implicit, principle_tension) and theory
        # (theoretical, counterfactual) groups for progressive disclosure.
        # Sub-questions without a persisted sourceQuestion parent go to the
        # type-grouped analytical section (cross_cutting key kept for the
        # template contract).
        board_questions = [q for q in formatted if q['question_type'] == 'board_explicit']
        for board_question in board_questions:
            _order_board_answers(board_question)
        unlinked = _place_board_conclusions(board_questions, unlinked)
        if len(board_questions) == 1 and not unlinked:
            question = board_questions[0]
            answers = [c for c in question['linked_conclusions'] if c['conclusion_type'] == 'board']
            if len(answers) == 1 and (
                _NUMBERED_HEADING.match((answers[0]['text'] or '').lstrip())
                or re.search(r'\b(?:examples|types described)\b', question['question_text'] or '', re.I)
            ):
                document = db.session.get(Document, case_id)
                if document:
                    _add_numbered_facts(question, answers[0], _source_facts(document.doc_metadata))
        board_numbers = {q['number'] for q in board_questions}
        analytical_by_parent: Dict[str, list] = {}
        theory_by_parent: Dict[str, list] = {}
        cross_cutting: list = []
        for q in formatted:
            if q['question_type'] == 'board_explicit':
                continue
            parent = q.get('parent_question')
            if not parent or parent not in board_numbers:
                cross_cutting.append(q)
                continue
            if q['question_type'] in ('implicit', 'principle_tension'):
                analytical_by_parent.setdefault(parent, []).append(q)
            else:
                theory_by_parent.setdefault(parent, []).append(q)

        return {
            'view_type': 'qc',
            'count': len(formatted),
            'questions': formatted,
            'board_questions': board_questions,
            'unlinked_board_conclusions': unlinked,
            'analytical_by_parent': analytical_by_parent,
            'theory_by_parent': theory_by_parent,
            'cross_cutting': cross_cutting,
            'provision_text_lookup': provision_text_lookup,
            'description': 'Ethical questions linked to their conclusions with emergence and '
                          'resolution overlays, showing how the board reached its findings.'
        }

    # Backwards-compatible alias while any remaining callers transition.
    get_questions_view = get_qc_view
