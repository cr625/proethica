"""Attach the reviewed choices to the existing analyses on the case reader."""
import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path

_DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "reviews" / "decision-perspective"
log = logging.getLogger(__name__)


def _questions_sha256(indexed):
    questions = {key: " ".join(dp["decision_question"].split()) for key, dp in indexed.items()}
    return hashlib.sha256(json.dumps(questions, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@lru_cache(maxsize=1)
def _reviewed_sources(directory):
    """Index the opinion fingerprints from the original narrative review."""
    sources = {}
    for path in directory.glob("*.json"):
        for key, record in json.loads(path.read_text(encoding="utf-8")).items():
            # An opinion can have separate narrative and argument reviews.
            digest = record["source_sha256"]
            if sources.setdefault(key, digest) != digest:
                sources[key] = None
    return sources


def narrative_context(case_id, ber, decisions):
    """Match the original decisions to the opinion reviewed for this case."""
    if not decisions or not ber:
        return None
    key = str(case_id)
    try:
        source = _reviewed_sources(_DIRECTORY.parent / "narratives").get(key)
        indexed = {dp["focus_id"]: dp for dp in decisions}
        if not source or len(indexed) != len(decisions):
            return None
        return dict(case_id=key, ber=ber, source_sha256=source,
                    questions_sha256=_questions_sha256(indexed), decision_ids=list(indexed))
    except (KeyError, AttributeError, OSError, TypeError, ValueError):
        log.exception("Cannot check narrative source for case %s", case_id)
        return None


def narrative_preview(review, conclusions, *, include_draft=False):
    """Use the combined reader only for a matching review and Board record."""
    if not review or not conclusions:
        return None
    try:
        path = _DIRECTORY.parent / "narrative" / f"{int(review['case_id'])}.json"
        trial = json.loads(path.read_text(encoding="utf-8"))
        if trial.get('status') != 'reviewed' and not include_draft:
            return None
        for key in ("case_id", "ber", "source_sha256", "questions_sha256"):
            if trial[key] != review[key]:
                return None
        digest = hashlib.sha256("\n".join(conclusions).encode()).hexdigest()
        if trial["conclusion_sha256"] != digest:
            return None
        moments = trial["moments"]
        arguments = trial["arguments"]
        if not moments or sorted(k for item in moments for k in item["arguments"]) != sorted(arguments):
            return None
        # Keep a single card for each argument. Other decisions can refer to it.
        for moment in moments:
            related = moment.get('related_arguments', [])
            if not isinstance(related, list):
                return None
            if len(set(related)) != len(related) or any(
                key not in arguments or key in moment['arguments'] for key in related
            ):
                return None
        for argument in arguments.values():
            entities = argument.get('related_entities', [])
            if not isinstance(entities, list):
                return None
            if entities:
                seen = set()
                for pair in [argument['duty'], *entities]:
                    if (not isinstance(pair, list) or len(pair) != 2
                            or not all(isinstance(s, str) and s.strip() for s in pair)
                            or pair[1] in seen):
                        return None
                    seen.add(pair[1])
        refs = [dp for arg in arguments.values() for dp in arg["analyses"]]
        refs.extend(trial["open_issues"])
        if sorted(refs) != sorted(review["decision_ids"]):
            return None
        return trial
    except FileNotFoundError:
        return None
    except (KeyError, AttributeError, OSError, TypeError, ValueError):
        log.exception("Cannot load narrative preview")
        return None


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
        if data["questions_sha256"] != _questions_sha256(indexed) or not data["decisions"]:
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
