"""Maps typed forms of the three supported questions onto a query family. No language model."""
from __future__ import annotations

import re

from app.services.standardisation.mapping import CONDITIONS, MEDICATIONS

UNSUPPORTED = "I couldn't map that question to a supported LifeGraph query."


def parse(text: str) -> dict | None:
    q = " ".join((text or "").lower().split())
    # Negations and other thresholds would change the meaning, so refuse instead of ignoring them.
    if re.search(r"\b(not|no|without|except|never|under|below|younger|stable|improving)\b|\bnon[- ]?|n't\b", q):
        return None
    numbers = re.findall(r"\d+", re.sub(r"type[ -]?2", "", q))
    conditions = [code for code, spec in CONDITIONS.items()
                  if any(re.search(rf"\b{re.escape(a)}\b", q) for a in spec["aliases"])
                  or (code == "T2DM" and re.search(r"\bdiabet(es|ic)\b", q))]
    drugs = [m for m in MEDICATIONS if re.search(rf"\b{m.lower()}\b", q)]

    if re.search(r"\b(genes?|pathways?)\b", q):
        if len(conditions) == 1 and not drugs and not numbers:
            return {"family": "biology", "condition": conditions[0]}
        return None
    if "T2DM" in conditions and re.search(r"\b(kidney|creatinine|renal)\b", q) and re.search(
            r"\b(worsen\w*|declin\w*|deteriorat\w*|rising|increas\w*)\b", q):
        if len(conditions) == 1 and not drugs and numbers in ([], ["50"]):
            return {"family": "kidney"}
        return None
    if conditions == ["HTN"] and len(drugs) == 1 and not numbers and re.search(r"\bpatients?\b", q):
        return {"family": "medication", "medication": drugs[0]}
    return None
