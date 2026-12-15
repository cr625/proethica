"""Moral-intensity (Jones 1991) per-tension extractor.

The Phase 4 narrative requests all six ratings. This extractor requests
the dimensions still missing from a case in one batch call.

Structurally mirrors the other focused extractors (temporal_sequence,
defeasibility_edges): a small input dataclass, a single LLM call, and a
validated dict result. Shared by:
  * the live Phase-4 post-pass (`apply_moral_intensity`), and
  * the corpus backfill driver.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.utils.llm_json_utils import parse_json_object, parse_json_response

logger = logging.getLogger(__name__)

JONES_DIMS = (
    "magnitude_of_consequences",
    "social_consensus",
    "probability_of_effect",
    "temporal_immediacy",
    "proximity",
    "concentration_of_effect",
)


@dataclass
class MoralIntensityTension:
    """One ethical tension to be rated."""
    conflict_id: str
    entity1_label: str = "?"
    entity2_label: str = "?"
    description: str = ""
    missing_dimensions: tuple[str, ...] = JONES_DIMS


def is_rated(conflict: dict) -> bool:
    """A complete tension record has a value for each of the six dimensions."""
    return all(conflict.get(k) for k in JONES_DIMS)


def parse_tension_response(text: str, context: str) -> dict | list | None:
    """Keep the ratings and additional arrays together. Older prompts returned a list."""
    envelope = parse_json_object(text, context=context)
    if envelope is not None and ("ratings" in envelope or "additional" in envelope):
        return envelope
    return parse_json_response(text, context=context)


def build_prompt(tensions: list[MoralIntensityTension]) -> str:
    listed = "\n".join(
        f"[{t.conflict_id}] {t.entity1_label} vs {t.entity2_label}"
        + (f": {t.description}" if t.description else "")
        + f"\n  Fields to return: {', '.join(t.missing_dimensions)}"
        for t in tensions
    )
    return f"""Rate each of these ethical tensions from an NSPE engineering ethics case on Jones (1991) moral-intensity dimensions.

TENSIONS TO RATE:
{listed}

For each tension, return only the fields listed for its ID. Use these values:
- magnitude_of_consequences: high | medium | low
- social_consensus: high | medium | low (how widely would people agree on whether the conduct is right or wrong?)
- probability_of_effect: high | medium | low
- temporal_immediacy: immediate | near-term | long-term
- proximity: direct | indirect | remote
- concentration_of_effect: concentrated | diffuse

Example response for a tension missing all six ratings:
```json
{{
  "ratings": [
    {{
      "conflict_id": "tension_1",
      "magnitude_of_consequences": "high",
      "social_consensus": "high",
      "probability_of_effect": "medium",
      "temporal_immediacy": "immediate",
      "proximity": "direct",
      "concentration_of_effect": "concentrated"
    }}
  ]
}}
```

Rate every tension in TENSIONS TO RATE. Do not omit any. Do not add new tensions."""


class MoralIntensityExtractor:
    """Requests the missing ratings for the supplied tensions in one call."""

    def __init__(self):
        self.last_prompt = None
        self.last_raw_response = None

    def extract(self, case_id: int, tensions: list[MoralIntensityTension]) -> dict[str, dict]:
        """Return {conflict_id -> {dim: value, ...}} for the supplied tensions.

        Only non-empty dimension values are kept, so a partial LLM answer
        degrades gracefully (the caller treats an absent id as "missed").
        """
        if not tensions:
            return {}

        from app.utils.llm_utils import get_llm_client, streaming_completion
        from model_config import ModelConfig

        client = get_llm_client()
        if not client:
            raise RuntimeError("LLM client not available")

        prompt = build_prompt(tensions)
        self.last_prompt = prompt
        logger.info("moral-intensity rate: case %s, %d tensions", case_id, len(tensions))

        response_text = streaming_completion(
            client,
            model=ModelConfig.get_claude_model("default"),
            max_tokens=1500,
            prompt=prompt,
            temperature=0.2,
        )
        self.last_raw_response = response_text
        parsed = parse_tension_response(response_text, context="moral_intensity")

        if isinstance(parsed, dict):
            ratings = parsed.get("ratings") or []
        elif isinstance(parsed, list):
            ratings = parsed
        else:
            ratings = []

        by_id: dict[str, dict] = {}
        for r in ratings:
            cid = r.get("conflict_id")
            if cid:
                by_id[cid] = {k: r.get(k) for k in JONES_DIMS if r.get(k)}
        return by_id
