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
