"""Stage 4 STANDARDISE: explicit alias, code and unit tables. Nothing is guessed or fuzzy-matched."""
from __future__ import annotations

import re
from dataclasses import dataclass

GLUCOSE_MGDL_PER_MMOLL = 18.018
CREATININE_UMOLL_PER_MGDL = 88.4

# The LOINC codes below are mass-concentration codes, so the canonical unit is mg/dL.
TESTS = {
    "4548-4": {"name": "Haemoglobin A1c", "unit": "%", "units": {"%": 1.0}},
    "2160-0": {"name": "Serum creatinine", "unit": "mg/dL",
               "units": {"mg/dL": 1.0, "umol/L": 1 / CREATININE_UMOLL_PER_MGDL}},
    "2345-7": {"name": "Glucose (serum/plasma)", "unit": "mg/dL",
               "units": {"mg/dL": 1.0, "mmol/L": GLUCOSE_MGDL_PER_MMOLL}},
}

# source name -> (code, confidence). TYPO entries are reviewed, enumerated misspellings.
ALIASES = {
    "hba1c": ("4548-4", "EXACT"), "hb a1c": ("4548-4", "SYNONYM"),
    "glycated haemoglobin": ("4548-4", "SYNONYM"), "glycosylated hemoglobin": ("4548-4", "SYNONYM"),
    "hbalc": ("4548-4", "TYPO"),
    "serum creatinine": ("2160-0", "EXACT"), "creatinine": ("2160-0", "SYNONYM"),
    "serum creat": ("2160-0", "SYNONYM"), "s creatinine": ("2160-0", "SYNONYM"),
    "serum creatnine": ("2160-0", "TYPO"),
    "glucose": ("2345-7", "EXACT"), "blood glucose": ("2345-7", "SYNONYM"),
    # Fasting status is not represented by 2345-7, so these are broader mappings.
    "glucose fasting": ("2345-7", "BROADER"), "fasting glucose": ("2345-7", "BROADER"),
}
CANONICAL_NAMES = {"HbA1c", "Serum creatinine", "Glucose"}

UNIT_ALIASES = {"%": "%", "percent": "%", "mg/dl": "mg/dL", "mmol/l": "mmol/L",
                "umol/l": "umol/L", "µmol/l": "umol/L", "μmol/l": "umol/L"}


@dataclass
class Standardised:
    standard_name: str | None
    standard_code: str | None
    converted_value: float | None
    canonical_unit: str | None
    conversion_status: str  # CONVERTED PRESERVED UNKNOWN_UNIT MISSING_UNIT UNMAPPED_TEST
    mapping_confidence: str  # EXACT SYNONYM TYPO BROADER CODED NONE


def alias_key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def standardise(test: str, value: float, unit: str, loinc: str | None = None) -> Standardised:
    hit = ALIASES.get(alias_key(test))
    if loinc in TESTS:
        if hit and hit[0] != loinc:  # code and name disagree: reject rather than choose
            return Standardised(None, None, None, None, "UNMAPPED_TEST", "NONE")
        code, confidence = loinc, "CODED"
    elif hit and not loinc:
        code, confidence = hit
    else:
        return Standardised(None, None, None, None, "UNMAPPED_TEST", "NONE")
    spec = TESTS[code]
    canon = UNIT_ALIASES.get(unit.strip().lower())
    if not unit.strip():
        return Standardised(spec["name"], code, None, None, "MISSING_UNIT", confidence)
    if canon not in spec["units"]:
        return Standardised(spec["name"], code, None, None, "UNKNOWN_UNIT", confidence)
    factor = spec["units"][canon]
    status = "PRESERVED" if canon == spec["unit"] else "CONVERTED"
    return Standardised(spec["name"], code, round(value * factor, 4), spec["unit"], status, confidence)


def convert(value: float, code: str, from_unit: str, to_unit: str) -> float:
    """Convert between any two recognised units of one test. Raises on an unknown unit."""
    units = TESTS[code]["units"]
    src, dst = UNIT_ALIASES.get(from_unit.lower()), UNIT_ALIASES.get(to_unit.lower())
    if src not in units or dst not in units:
        raise ValueError("Unrecognised unit")
    return value * units[src] / units[dst]


CONDITIONS = {
    "T2DM": {"name": "Type 2 diabetes",
             "codes": {("http://snomed.info/sct", "44054006"), ("http://hl7.org/fhir/sid/icd-10", "E11")},
             "aliases": {"type 2 diabetes", "type 2 diabetes mellitus", "type ii diabetes", "t2dm"}},
    "HTN": {"name": "Hypertension",
            "codes": {("http://snomed.info/sct", "38341003"), ("http://hl7.org/fhir/sid/icd-10", "I10")},
            "aliases": {"hypertension", "essential hypertension", "hypertensive disorder", "htn"}},
    "CKD": {"name": "Chronic kidney disease",
            "codes": {("http://snomed.info/sct", "709044004"), ("http://hl7.org/fhir/sid/icd-10", "N18")},
            "aliases": {"chronic kidney disease", "chronic renal disease", "ckd"}},
}
MEDICATIONS = ["Amlodipine", "Atorvastatin", "Glimepiride", "Insulin glargine", "Losartan",
               "Metformin", "Ramipril", "Telmisartan"]


def map_condition(codes: list, names: list[str]) -> str | None:
    found = {c for c, spec in CONDITIONS.items()
             if any(tuple(x) in spec["codes"] for x in codes)
             or any(alias_key(n) in {alias_key(a) for a in spec["aliases"]} for n in names if n)}
    return found.pop() if len(found) == 1 else None


def map_medication(name: str) -> str | None:
    key = alias_key(name)
    return next((m for m in MEDICATIONS if alias_key(m) == key), None)
