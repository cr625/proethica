"""Read published decisions without changing the saved synthesis responses."""
import hashlib
import json
from collections import Counter
from copy import deepcopy


def response_digest(item):
    data = json.dumps(item, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(data.encode()).hexdigest()


def _published_point(row, point, prompt_id, moment):
    data = row.rdf_json_ld
    binding = row.provenance_metadata.get('board_text_review')
    field = 'narrative' if moment else 'decisions'
    source = binding.get(field) if isinstance(binding, dict) else None
    if (not isinstance(source, dict) or type(source.get('id')) is not int
            or source['id'] != prompt_id or source.get('sha256') != response_digest(point)
            or not row.is_selected or not row.is_published
            or not _key(data, moment=False, canonical=True)
            or not _key(data, moment=True, canonical=True)):
        return point
    flags = [o.get('is_board_choice') for o in data['options']]
    reasoning = data.get('toulmin')
    if (not all(isinstance(flag, bool) for flag in flags) or sum(flags) > 1
            or not isinstance(reasoning, dict) or not reasoning.get('claim')
            or not reasoning.get('data_summary') or not data.get('description')):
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


def narrative_for_display(prompt, *, include_moments=True):
    """Read the narrative for this response, leaving the extraction history intact."""
    data = json.loads(prompt.raw_response)
    if not isinstance(data, dict):
        return data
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
        if isinstance(opening, str) and opening.strip() and isinstance(data.get('scenario_seeds'), dict):
            data['scenario_seeds']['opening_context'] = opening
    moments = elements.get('decision_moments')
    if include_moments and isinstance(moments, list) and moments:
        from app.models import TemporaryRDFStorage
        rows = TemporaryRDFStorage.query.filter_by(
            case_id=prompt.case_id, extraction_type='canonical_decision_point'
        ).all()
        elements['decision_moments'] = with_reviewed_choices(moments, rows, prompt.id, moment=True)
    return data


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
    """Match a single published decision to the exact response and ordered alternatives."""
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
    for i, key in enumerate(keys):
        candidates = by_focus.get(key[0], []) if key else []
        if any(isinstance(r.provenance_metadata, dict) and 'board_text_review' in r.provenance_metadata
               for r in candidates):
            if len(candidates) == 1 and focuses[key[0]] == 1:
                result[i] = _published_point(candidates[0], points[i], prompt_id, moment)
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
