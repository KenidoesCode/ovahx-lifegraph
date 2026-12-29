"""Stage 6 SCORE.

Population: every unique (non-duplicate) laboratory record received, including rejected
ones. A rejected record counts as incomplete, invalid and unmapped *after* processing
too, so dropping rows can never raise a score.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select

from app.models import tables as t
from app.services.standardisation.mapping import CANONICAL_NAMES, TESTS
from app.utils.normalise import parse_date

METHODOLOGY = [
    ("completeness", "Completeness", "Share of the four required fields (test, value, unit, date) that are populated. After processing: code, converted value, canonical unit and date."),
    ("validity", "Validity", "Share of records with a numeric value and a date. Before: the date must already be ISO 8601 in the source."),
    ("terminology", "Terminology coverage", "Share of records identified by a supported LOINC code. Before: the source used the code or canonical name."),
    ("units", "Unit standardisation", "Share of records expressed in the canonical unit for the test."),
    ("uniqueness", "Uniqueness", "100% minus the duplicate rate within the laboratory records."),
]


def raw_counts(records) -> dict:
    """'Before' numerators, taken from records exactly as received."""
    obs = [r for r in records if r.kind == "observation"]
    c = Counter(received=len(obs))
    for r in obs:
        d = r.data
        if r.status == "DUPLICATE":
            continue
        if not d:  # a FHIR observation rejected before its fields could be read
            c["unique"] += 1
            continue
        c["unique"] += 1
        value, date_, unit, test = str(d.get("value", "")), d.get("date", ""), d.get("unit", ""), d.get("test", "")
        c["fields"] += sum(bool(str(x).strip()) for x in (test, value, unit, date_))
        try:
            float(value)
            numeric = True
        except ValueError:
            numeric = False
        c["valid"] += numeric and bool(parse_date(date_)) and date_[:4].isdigit()
        c["coded"] += bool(d.get("loinc")) or test in CANONICAL_NAMES
        c["units"] += unit in {s["unit"] for s in TESTS.values()}
    return dict(c)


def pct(n, d):
    return None if not d else round(100 * n / d, 1)


def overall(dims: dict) -> float | None:
    values = [v for v in dims.values() if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def compute(session) -> dict:
    raw = Counter()
    for run in session.scalars(select(t.ProcessingRun)):
        raw.update(run.summary.get("raw_counts", {}))
    obs = session.scalars(select(t.Observation)).all()
    n = raw["unique"]
    duplicates_in = raw["received"] - n
    keys = Counter((o.patient_id, o.standard_code or o.original_test_name, o.observed_date,
                    round(o.converted_value if o.converted_value is not None else o.original_value, 2)) for o in obs)
    remaining_dupes = sum(v - 1 for v in keys.values())

    before = {"completeness": pct(raw["fields"], 4 * n), "validity": pct(raw["valid"], n),
              "terminology": pct(raw["coded"], n), "units": pct(raw["units"], n),
              "uniqueness": pct(n, raw["received"])}
    after = {
        "completeness": pct(sum(bool(o.standard_code) + (o.converted_value is not None)
                                + bool(o.canonical_unit) + bool(o.observed_date) for o in obs), 4 * n),
        "validity": pct(len(obs), n),
        "terminology": pct(sum(bool(o.standard_code) for o in obs), n),
        "units": pct(sum(o.converted_value is not None for o in obs), n),
        "uniqueness": pct(len(obs) - remaining_dupes, len(obs)),
    }

    files = Counter()
    for pid, count in session.execute(
            select(t.SourceRecord.patient_id, func.count(func.distinct(t.SourceRecord.file_id)))
            .where(t.SourceRecord.patient_id.is_not(None)).group_by(t.SourceRecord.patient_id)):
        files[pid] = count
    linkage = Counter({"high_confidence": 0, "review_required": 0, "unmatched": 0})
    for p in session.scalars(select(t.Patient)):
        linkage["review_required" if p.review_pending else
                "high_confidence" if files[p.id] > 1 else "unmatched"] += 1
    total = sum(linkage.values())

    rejected = session.scalar(select(func.count()).select_from(t.SourceRecord)
                              .where(t.SourceRecord.status.in_(["INVALID", "UNSUPPORTED"])))
    return {
        "before": {"overall": overall(before), "dimensions": before},
        "after": {"overall": overall(after), "dimensions": after},
        "records_evaluated": n, "duplicates_removed": duplicates_in,
        "records_excluded_from_dataset": n - len(obs), "rejected_all_kinds": rejected,
        "linkage": {**linkage, "total": total, "high_confidence_pct": pct(linkage["high_confidence"], total)},
        "methodology": [{"key": k, "label": label, "definition": d} for k, label, d in METHODOLOGY],
    }
