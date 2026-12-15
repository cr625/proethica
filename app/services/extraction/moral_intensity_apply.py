"""Apply Jones (1991) moral-intensity ratings to every unrated tension of a case.

Single source of truth shared by:
  * the live Phase-4 post-pass (`run_step4_task`), and
  * the corpus backfill driver.

Read the latest Phase 4 narrative, request missing ratings and preserve the
values already recorded. Save partial responses so a retry can complete them.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from itertools import count
from typing import Any

from app.services.extraction.moral_intensity import (
    JONES_DIMS,
    MoralIntensityExtractor,
    MoralIntensityTension,
    is_rated,
)

logger = logging.getLogger(__name__)


def _fill_missing_ratings(conflicts: list[dict], ratings_by_id: dict[str, dict]) -> bool:
    changed = False
    for conflict in conflicts:
        rating = ratings_by_id.get(conflict["conflict_id"]) or {}
        for dim in JONES_DIMS:
            if not conflict.get(dim) and rating.get(dim):
                conflict[dim] = rating[dim]
                changed = True
    return changed


def apply_moral_intensity(
    case_id: int,
    extractor: Any | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Rate every unrated tension in the case's phase4_narrative JSON.

    Returns counters: total, already_rated, newly_rated, missed.
    Constructs a default MoralIntensityExtractor when none is supplied.
    """
    from app.models import db
    from app.models.extraction_prompt import ExtractionPrompt

    stats = {"total": 0, "already_rated": 0, "newly_rated": 0, "missed": 0}

    row = (
        ExtractionPrompt.query
        .filter_by(case_id=case_id, concept_type="phase4_narrative")
        .order_by(ExtractionPrompt.created_at.desc(), ExtractionPrompt.id.desc())
        .first()
    )
    if not row or not row.raw_response:
        logger.warning("case %s: no phase4_narrative row", case_id)
        return stats

    original_response = row.raw_response
    try:
        data = json.loads(original_response)
    except (json.JSONDecodeError, TypeError):
        logger.error("case %s: phase4_narrative JSON failed to parse", case_id)
        return stats

    conflicts = (data.get("narrative_elements") or {}).get("conflicts") or []
    stats["total"] = len(conflicts)
    unrated = [c for c in conflicts if not is_rated(c)]
    stats["already_rated"] = stats["total"] - len(unrated)

    if dry_run or not unrated:
        return stats

    # Older records can lack IDs alongside records whose IDs must be preserved.
    known_ids = {c.get("conflict_id") for c in conflicts}
    unused_ids = (f"tension_{i}" for i in count(1) if f"tension_{i}" not in known_ids)
    for c in unrated:
        if not c.get("conflict_id"):
            c["conflict_id"] = next(unused_ids)

    if extractor is None:
        extractor = MoralIntensityExtractor()

    tensions = [
        MoralIntensityTension(
            conflict_id=c["conflict_id"],
            entity1_label=c.get("entity1_label", "?"),
            entity2_label=c.get("entity2_label", "?"),
            description=c.get("description", "") or "",
            missing_dimensions=tuple(dim for dim in JONES_DIMS if not c.get(dim)),
        )
        for c in unrated
    ]

    try:
        ratings_by_id = extractor.extract(case_id=case_id, tensions=tensions)
    except Exception as e:
        logger.error("case %s: moral-intensity LLM call failed: %s", case_id, e)
        stats["missed"] = len(unrated)
        return stats

    changed = _fill_missing_ratings(unrated, ratings_by_id)
    stats["newly_rated"] = sum(is_rated(c) for c in unrated)
    stats["missed"] = len(unrated) - stats["newly_rated"]

    if changed:
        data["moral_intensity_backfilled_at"] = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        # The model runs outside a row lock. A concurrent edit invalidates its input.
        updated = ExtractionPrompt.query.filter_by(id=row.id, raw_response=original_response).update(
            {ExtractionPrompt.raw_response: json.dumps(data)}, synchronize_session="fetch"
        )
        db.session.commit()
        if not updated:
            logger.info("case %s: narrative changed while rating; leaving it for a fresh pass", case_id)
            stats["newly_rated"] = 0
            stats["missed"] = len(unrated)
    logger.info("case %s: moral-intensity rated %d, missed %d (of %d unrated; %d already rated)",
                case_id, stats["newly_rated"], stats["missed"], len(unrated), stats["already_rated"])
    return stats
