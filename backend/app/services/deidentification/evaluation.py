"""Compare detector output with the planted-identifier inventory. Testing data only; no values are returned."""
from __future__ import annotations

import hashlib
import json

from app import config
from app.services.deidentification.engine import TYPE_NAMES


def load_truth() -> dict[str, list[dict]]:
    path = config.GROUND_TRUTH / "notes.json"
    if not path.exists():
        return {}
    return {n["sha256"]: n["identifiers"] for n in json.loads(path.read_text(encoding="utf-8"))}


def evaluate(text: str, spans: list[tuple[int, int, str]], truth: dict) -> dict[str, dict] | None:
    """Counts by type, or None when the note has no ground truth (e.g. a user upload).

    A planted identifier is detected only if every one of its characters is covered.
    A false positive is a detection that overlaps no planted identifier.
    """
    planted = truth.get(hashlib.sha256(text.strip().encode()).hexdigest())
    if planted is None:
        return None
    covered = {i for s, e, _ in spans for i in range(s, e)}
    out: dict[str, dict] = {}
    row = lambda t: out.setdefault(t, {"planted": 0, "detected": 0, "false_positives": 0})
    for p in planted:
        r = row(p["type"])
        r["planted"] += 1
        r["detected"] += all(i in covered for i in range(p["start"], p["end"]))
    for s, e, kind in spans:
        if not any(s < p["end"] and e > p["start"] for p in planted):
            row(TYPE_NAMES[kind])["false_positives"] += 1
    return out


def ratios(planted: int, detected: int, false_positives: int) -> dict:
    """Precision = TP/(TP+FP), recall = TP/(TP+FN); None renders as N/A."""
    return {
        "planted": planted, "detected": detected, "missed": planted - detected,
        "false_positives": false_positives,
        "precision": round(detected / (detected + false_positives), 4) if detected + false_positives else None,
        "recall": round(detected / planted, 4) if planted else None,
    }
