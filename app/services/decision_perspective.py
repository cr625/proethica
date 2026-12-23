"""Attach the reviewed choices to the existing analyses on the case reader."""
import hashlib
import json
import logging
from pathlib import Path

_DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "reviews" / "decision-perspective"
log = logging.getLogger(__name__)


def reviewed_perspective(case_id, decisions):
    """Leave the original view intact if a case was re-extracted or changed.

    The file groups analysis IDs for presentation. It never supplies replacement
    arguments, Board choices, or branches to the synthesis or study services.
    """
    if not decisions:
        return None
    path = _DIRECTORY / f"{int(case_id)}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["status"] != "reviewed" or data["case_id"] != str(case_id):
            return None
        indexed = {dp["focus_id"]: dp for dp in decisions}
        questions = {key: " ".join(dp["decision_question"].split()) for key, dp in indexed.items()}
        fingerprint = hashlib.sha256(
            json.dumps(questions, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        if data["questions_sha256"] != fingerprint or not data["decisions"]:
            return None

        groups = list(data["decisions"])
        if data.get("other_perspective"):
            groups.append(data["other_perspective"])
        targets = [key for group in groups for key in group["links"]]
        if len(indexed) != len(decisions) or sorted(targets) != sorted(indexed):
            return None
        for group in groups:
            group["analyses"] = [indexed[key] for key in group["links"]]
        return data
    except FileNotFoundError:
        return None
    except (KeyError, AttributeError, OSError, TypeError, ValueError):
        log.exception("Cannot load reviewed decisions for case %s", case_id)
        return None
