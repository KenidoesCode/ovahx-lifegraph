"""Stage 2 MATCH.

HIGH CONFIDENCE (auto-link):
  H1 name, birth date and phone all equal after normalisation
  H2 name and birth date equal, phone absent on one side
  H3 birth date and phone equal, name similarity >= NAME_TYPO
REVIEW REQUIRED (never auto-linked):
  R1 name (similarity >= NAME_TYPO) and birth date equal, phones differ
  R2 name (similarity >= NAME_TYPO) and phone equal, birth date differs or is absent
  R3 birth date and phone equal, names differ moderately (>= NAME_WEAK)
  R4 any auto-link rule satisfied by two or more different patients
UNMATCHED: everything else becomes a separate patient.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

NAME_TYPO = 0.90
NAME_WEAK = 0.60

HIGH, REVIEW, UNMATCHED = "HIGH CONFIDENCE", "REVIEW REQUIRED", "UNMATCHED"


@dataclass(frozen=True)
class Known:
    patient_id: str
    name: str
    dob: str
    phone: str


@dataclass
class Result:
    classification: str
    patient_id: str | None = None  # auto-link target
    candidates: list[dict] | None = None


def similarity(a: str, b: str) -> float:
    return round(SequenceMatcher(None, a, b).ratio(), 2)


def _relation(a: str, b: str) -> str:
    if not a or not b:
        return "missing"
    return "equal" if a == b else "different"


def compare(name: str, dob: str, phone: str, other: Known) -> tuple[str, str, dict] | None:
    sim = similarity(name, other.name)
    d, p = _relation(dob, other.dob), _relation(phone, other.phone)
    evidence = {"name_similarity": sim, "birth_date": d, "phone": p}
    if name == other.name and d == "equal" and p in ("equal", "missing"):
        return HIGH, "Name and birth date equal" + (", phone equal" if p == "equal" else ", phone absent"), evidence
    if d == "equal" and p == "equal":
        if sim >= NAME_TYPO:
            return HIGH, "Birth date and phone equal, minor spelling difference", evidence
        if sim >= NAME_WEAK:
            return REVIEW, "Birth date and phone equal but names differ", evidence
        return None
    if sim >= NAME_TYPO and d == "equal":
        return REVIEW, "Name and birth date agree but phone numbers differ", evidence
    if sim >= NAME_TYPO and p == "equal":
        return REVIEW, "Name and phone agree but birth date differs or is absent", evidence
    return None


class MatchIndex:
    """Blocks candidates by birth date and phone so comparison stays near-linear."""

    def __init__(self, known: list[Known] = ()):
        self.by_dob: dict[str, list[Known]] = defaultdict(list)
        self.by_phone: dict[str, list[Known]] = defaultdict(list)
        for k in known:
            self.add(k)

    def add(self, k: Known) -> None:
        if k.dob:
            self.by_dob[k.dob].append(k)
        if k.phone:
            self.by_phone[k.phone].append(k)

    def match(self, name: str, dob: str, phone: str) -> Result:
        pool = dict.fromkeys([*self.by_dob.get(dob, []), *self.by_phone.get(phone, [])])
        high: dict[str, dict] = {}
        review: dict[str, dict] = {}
        for k in pool:
            found = compare(name, dob, phone, k)
            if not found:
                continue
            cls, reason, evidence = found
            (high if cls == HIGH else review).setdefault(
                k.patient_id, {"patient_id": k.patient_id, "reason": reason, "evidence": evidence})
        if len(high) == 1:
            return Result(HIGH, next(iter(high)))
        if len(high) > 1:
            for c in high.values():
                c["reason"] = "Evidence matches more than one patient"
            return Result(REVIEW, candidates=list(high.values()))
        if review:
            return Result(REVIEW, candidates=list(review.values()))
        return Result(UNMATCHED)
