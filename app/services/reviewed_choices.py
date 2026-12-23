"""Read published decisions without changing the saved synthesis responses."""
import hashlib
import json
from collections import Counter
from copy import deepcopy


def response_digest(item):
    data = json.dumps(item, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(data.encode()).hexdigest()


def unresolved_excerpt(data):
    """Only the reviewed text of an existing, unresolved synthesis question."""
    text = {k: data.get(k) for k in ('focus_id', 'description', 'decision_question', 'role_label')}
    text['options'] = [
        {k: o.get(k) for k in ('option_id', 'label', 'description', 'is_board_choice')}
        for o in data['options']
    ]
    text['toulmin'] = {k: data['toulmin'].get(k) for k in (
        'claim', 'data_summary', 'warrants_summary', 'backing_provisions',
        'qualifier', 'rebuttals_summary')}
    text['board_resolution'] = ''
    return text


def _reviewed_point(row, point, prompt_id, moment):
    data = row.rdf_json_ld
    binding = row.provenance_metadata.get('board_text_review')
    field = 'narrative' if moment else 'decisions'
    source = binding.get(field) if isinstance(binding, dict) else None
    if (not isinstance(source, dict) or type(source.get('id')) is not int
            or source['id'] != prompt_id or source.get('sha256') != response_digest(point)
            or not _key(data, moment=False, canonical=True)
            or not _key(data, moment=True, canonical=True)):
        return point
    flags = [o.get('is_board_choice') for o in data['options']]
    reasoning = data.get('toulmin')
    if (not all(isinstance(flag, bool) for flag in flags) or sum(flags) > 1
            or not isinstance(reasoning, dict) or not reasoning.get('claim')
            or not reasoning.get('data_summary') or not data.get('description')):
        return point
    # The prompt can already display a choice with no published ontology node.
    # Allow an explicitly reviewed correction to that text alone, never a ruling.
    if not row.is_selected or not row.is_published:
        edit = binding.get('unresolved_excerpt')
        if (row.is_selected is not False or row.is_published is not False
                or any(flags) or data.get('board_resolution') or not isinstance(edit, dict)
                or edit.get('case_id') != row.case_id or edit.get('record_id') != row.id
                or data['focus_id'] != point.get('decision_id' if moment else 'focus_id')):
            return point
        data = unresolved_excerpt(data)
        if edit.get('sha256') != response_digest(data):
            return point
    if not moment:
        return deepcopy(data)
    options = [
        dict(label=o['label'], is_board_choice=o['is_board_choice'],
             action_uris=[o['action_uri']] if o.get('action_uri') else [])
        for o in data['options']
    ]
    return dict(point, question=data['decision_question'], description=data['description'],
                decision_maker_label=data.get('role_label'), decision_maker_uri=data.get('role_uri'),
                options=options, competing_obligations=deepcopy(data.get('competing_obligations', [])),
                board_choice=next((o['label'] for o in options if o['is_board_choice']), None))


def reader_narrative(prompt):
    """Prefer the reviewed decisions and Board record over archived copies."""
    from app.services.step4_synthesis.qc_refs import conclusion_refs
    return _reader_narrative(narrative_for_display(prompt), conclusion_refs(prompt.case_id))


def _reader_narrative(data, conclusions):
    if not isinstance(data, dict):
        return data
    elements = data.get('narrative_elements') or {}
    for block in (data, elements):
        block.pop('llm_traces', None)
    refs = [{k: item[k] for k in ('label', 'uri', 'text')} for item in conclusions]
    summary = ' '.join(item['text'] for item in refs)
    resolution = elements.get('resolution')
    if isinstance(resolution, dict):
        resolution.update(conclusions=refs, key_findings=[r['label'] for r in refs], summary=summary)
    decisions = {m.get('decision_id'): m['question']
                 for m in elements.get('decision_moments') or []
                 if m.get('decision_id') and m.get('question')}
    timeline = data.get('timeline') or {}
    events = timeline if isinstance(timeline, list) else timeline.get('events') or []
    for event in events:
        if event.get('event_type') == 'decision' and event.get('event_label') in decisions:
            event['description'] = decisions[event['event_label']]
        if event.get('event_uri') == 'board_resolution':
            event.update(description=summary, entity_uris=[r['uri'] for r in refs],
                         entity_labels=[r['label'] for r in refs])
    return data


def narrative_for_display(prompt, *, include_moments=True):
    """Read the narrative for this response, leaving the extraction history intact."""
    data = json.loads(prompt.raw_response)
    if not isinstance(data, dict):
        return data
    # Older stored responses mixed the opening with a teaching exercise.
    # Keep the original bytes for the review digest and read only narrative fields.
    legacy = data.pop('scenario_seeds', None)
    if isinstance(legacy, dict) and 'narrative_opening' not in data:
        data['narrative_opening'] = {
            key: legacy[key] for key in ('opening_context', 'protagonist_uri', 'protagonist_label')
            if key in legacy
        }
    elements = data.get('narrative_elements')
    if not isinstance(elements, dict):
        return data
    summary = getattr(prompt, 'results_summary', None)
    if isinstance(summary, str):
        try:
            summary = json.loads(summary)
        except ValueError:
            summary = None
    edit = summary.get('reviewed_narrative') if isinstance(summary, dict) else None
    if (isinstance(edit, dict) and edit.get('id') == prompt.id
            and edit.get('case_id') == prompt.case_id
            and edit.get('sha256') == hashlib.sha256(prompt.raw_response.encode()).hexdigest()):
        conflicts = edit.get('conflicts')
        existing = elements.get('conflicts')
        if (isinstance(conflicts, dict) and isinstance(existing, list)
                and all(isinstance(c, dict) for c in existing)):
            ids = [c.get('conflict_id') for c in existing]
            if all(ids.count(k) == 1 and isinstance(c, dict) and c.get('conflict_id') == k
                   and c.get('description') for k, c in conflicts.items()):
                elements['conflicts'] = [deepcopy(conflicts.get(k, c)) if isinstance(k, str) else c
                                         for k, c in zip(ids, existing)]
        opening = edit.get('opening_context')
        if isinstance(opening, str) and opening.strip() and isinstance(data.get('narrative_opening'), dict):
            data['narrative_opening']['opening_context'] = opening
        _reviewed_facts(data, elements, edit)
        if include_moments:
            _review_unresolved_moments(elements, edit.get('decision_moments'))
    moments = elements.get('decision_moments')
    if include_moments and isinstance(moments, list) and moments:
        from app.models import TemporaryRDFStorage
        rows = TemporaryRDFStorage.query.filter_by(
            case_id=prompt.case_id, extraction_type='canonical_decision_point'
        ).all()
        elements['decision_moments'] = with_reviewed_choices(moments, rows, prompt.id, moment=True)
    return data


def _reviewed_facts(data, elements, edit):
    """Apply only fields tied to this saved response, preserving the Board material."""
    profiles = edit.get('character_facts')
    characters = elements.get('characters')
    if isinstance(profiles, dict) and isinstance(characters, list):
        uris = Counter(c.get('uri') for c in characters if isinstance(c, dict)
                       and isinstance(c.get('uri'), str))
        for c in characters:
            if not isinstance(c, dict) or not isinstance(c.get('uri'), str):
                continue
            profile = profiles.get(c['uri'])
            if uris[c['uri']] != 1 or not isinstance(profile, dict):
                continue
            # A reviewed title must also identify the original character by name.
            title = profile.get('reviewed_label')
            if (isinstance(title, dict) and isinstance(c.get('label'), str)
                    and c['label'].strip() and title.get('original') == c['label']
                    and isinstance(title.get('text'), str) and title['text'].strip()):
                c['label'] = title['text'].strip()
            for key in ('professional_position', 'ethical_stance'):
                if isinstance(profile.get(key), str):
                    c[key] = profile[key]
            if profile.get('motivations') == []:
                c['motivations'] = []
    takeaways = edit.get('key_takeaways')
    if (isinstance(data.get('insights'), dict) and isinstance(takeaways, list)
            and takeaways and all(isinstance(t, str) and t.strip() for t in takeaways)):
        data['insights']['key_takeaways'] = list(takeaways)
    # A state established by a later event cannot be an opening condition.
    exclude = edit.get('exclude_opening_states')
    if isinstance(exclude, list) and all(isinstance(uri, str) and uri for uri in exclude):
        for container, key in ((elements.get('setting'), 'initial_states'),
                               (data.get('timeline'), 'initial_fluents')):
            items = container.get(key) if isinstance(container, dict) else None
            if isinstance(items, list):
                container[key] = [item for item in items if not isinstance(item, dict)
                                  or item.get('uri') not in exclude]


def _review_unresolved_moments(elements, edits):
    """Correct assumptions in narrative-only questions without assigning a choice."""
    moments = elements.get('decision_moments')
    if not isinstance(edits, dict) or not isinstance(moments, list):
        return
    for key, edit in edits.items():
        matches = [m for m in moments if isinstance(m, dict) and m.get('decision_id') == key]
        if len(matches) != 1 or not isinstance(key, str) or not isinstance(edit, dict):
            continue
        moment = matches[0]
        if (moment.get('board_choice') or edit.get('sha256') != response_digest(moment)
                or not _key(moment, moment=True)
                or any(o.get('is_board_choice') is not False for o in moment['options'])):
            continue
        fields = ('description', 'question')
        if all(isinstance(edit.get(k), str) and edit[k].strip() for k in fields):
            moment.update({k: edit[k] for k in fields})


def timeline_position(point, uris, indices, matches):
    """Use the reviewed event if it still occurs among the linked events."""
    anchor = point.get('display_event_uri')
    if isinstance(anchor, str) and anchor in uris:
        index = indices.get(anchor.split('#')[-1])
        if index in matches:
            return index
    return min(matches)


def _key(point, *, moment, canonical=False):
    if not isinstance(point, dict):
        return None
    if moment and not canonical:
        focus, question = point.get('decision_id'), point.get('question')
    else:
        focus, question = point.get('focus_id'), point.get('decision_question')
    options = point.get('options')
    if not isinstance(options, list) or not options or not all(isinstance(o, dict) for o in options):
        return None
    texts = tuple(o.get('label' if moment else 'description') for o in options)
    if not all(isinstance(v, str) and v.strip() for v in (focus, question, *texts)):
        return None
    if len(set(texts)) != len(texts):
        return None
    return focus, question, texts


def with_reviewed_choices(points, entities, prompt_id, *, moment=False):
    """Match a unique decision to the exact response and ordered alternatives."""
    if type(prompt_id) is not int:
        return points
    field = 'narrative' if moment else 'decisions'
    matches = {}
    by_focus = {}
    for row in entities:
        focus = (row.rdf_json_ld or {}).get('focus_id') if isinstance(row.rdf_json_ld, dict) else None
        if isinstance(focus, str):
            by_focus.setdefault(focus, []).append(row)
        key = _key(row.rdf_json_ld, moment=moment, canonical=True)
        if key is not None:
            matches[key] = row if key not in matches else None

    keys = [_key(point, moment=moment) for point in points]
    counts = Counter(keys)
    id_field = 'decision_id' if moment else 'focus_id'
    focuses = Counter(p[id_field] for p in points
                      if isinstance(p, dict) and isinstance(p.get(id_field), str))
    result = list(points)
    # A synthesis can identify the same decision differently from the narrative.
    # Only an explicit, unique source reference may bridge those identifiers.
    if not moment:
        aliases = {}
        for focus, rows in by_focus.items():
            for row in rows:
                meta = row.provenance_metadata
                review = meta.get('board_text_review') if isinstance(meta, dict) else None
                source = review.get(field) if isinstance(review, dict) else None
                original = source.get('source_focus') if isinstance(source, dict) else None
                if (isinstance(original, str) and original and original != focus
                        and source.get('id') == prompt_id and not focuses[focus]):
                    aliases.setdefault(original, []).extend(rows)
        for original, rows in aliases.items():
            by_focus.setdefault(original, []).extend(rows)
    for i, key in enumerate(keys):
        candidates = by_focus.get(key[0], []) if key else []
        if any(isinstance(r.provenance_metadata, dict) and 'board_text_review' in r.provenance_metadata
               for r in candidates):
            if len(candidates) == 1 and focuses[key[0]] == 1:
                result[i] = _reviewed_point(candidates[0], points[i], prompt_id, moment)
            continue
        row = matches.get(key)
        if row is None or counts[key] != 1 or not row.is_selected or not row.is_published:
            continue
        metadata = row.provenance_metadata
        sources = metadata.get('board_choice_review') if isinstance(metadata, dict) else None
        source = sources.get(field) if isinstance(sources, dict) else None
        flags = [o.get('is_board_choice') for o in row.rdf_json_ld['options']]
        if not all(isinstance(flag, bool) for flag in flags) or sum(flags) > 1:
            continue
        # A published record with every option explicitly unmarked supersedes
        # a preliminary selection. Never switch alternatives without review.
        reviewed = type(source) is int and source == prompt_id
        if not reviewed:
            if moment or sources is not None or any(flags):
                continue
            if sum(opt.get('is_board_choice') is True for opt in points[i]['options']) != 1:
                continue
        options = [dict(opt, is_board_choice=flag) for opt, flag in zip(points[i]['options'], flags)]
        result[i] = dict(points[i], options=options)
        if moment:
            result[i]['board_choice'] = next((o['label'] for o in options if o['is_board_choice']), None)
    return result
