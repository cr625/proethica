"""Display reviewed temporal labels without changing identifiers used for links."""


def temporal_labels(rows):
    """Map an unambiguous source label to its reviewed display text for a single case."""
    names, seen = {}, set()
    for row in rows:
        if getattr(row, 'extraction_type', None) != 'temporal_dynamics_enhanced':
            continue
        name = row.entity_label
        if not name or name in seen:
            names.pop(name, None)
            continue
        seen.add(name)
        meta = getattr(row, 'provenance_metadata', None)
        review = meta.get('temporal_label') if isinstance(meta, dict) else None
        if not isinstance(review, dict) or not review.get('evidence'):
            continue
        data = row.rdf_json_ld or {}
        text = review.get('text')
        if (review.get('case_id') == row.case_id and review.get('row') == row.id
                and review.get('original') == name and review.get('iri') == data.get('@id')
                and review.get('iri') and isinstance(text, str) and text.strip()):
            names[name] = text.strip()
    return names


def reasoning_action_name(row):
    """Return the original action name when both saved references agree."""
    data = row.rdf_json_ld
    if row.extraction_type != 'causal_normative_link' or not isinstance(data, dict):
        return None
    name = data.get('action_label')
    if not isinstance(name, str) or not name or row.entity_label != f'CausalLink_{name}':
        return None
    if data.get('action_id') == f"case-{row.case_id}#{name.replace(' ', '_')}":
        return name
    return None


def reviewed_display_labels(rows):
    """Return titles by row ID for reviewed events, actions and their reasoning."""
    preferred = temporal_labels(rows)
    labels, actions = {}, {}
    for row in rows:
        if row.extraction_type != 'temporal_dynamics_enhanced':
            continue
        title = preferred.get(row.entity_label)
        if title:
            labels[row.id] = title
            if row.rdf_json_ld.get('@type') == 'proeth:Action':
                actions[row.case_id, row.entity_label] = title

    # A generated link name embeds the original action label. Keep that name
    # for lookups and check the reference independently before displaying it.
    for row in rows:
        name = reasoning_action_name(row)
        if not name:
            continue
        title = actions.get((row.case_id, name))
        if title:
            labels[row.id] = f'{title} (Reasoning)'
    return labels
