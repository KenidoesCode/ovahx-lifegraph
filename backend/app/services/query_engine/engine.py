"""Three deterministic query families over the processed tables."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from sqlalchemy import select

from app.models import tables as t
from app.services.standardisation.mapping import CONDITIONS, MEDICATIONS

AGE_THRESHOLD, MIN_INCREASE_PCT, MIN_INTERVAL_DAYS = 50, 25.0, 90
CREATININE = "2160-0"
UNDER = {"<30", "30–39", "40–49"}
STRADDLING = {"50–59", "unknown"}
DEMO_RULE = "Demo rule only — not clinical guidance."

TEMPLATES = [
    {"id": "kidney", "text": "Which diabetic patients over 50 have worsening kidney results?", "parameter": None},
    {"id": "medication", "text": "Which patients with hypertension are on a chosen drug?", "parameter": "medication",
     "options": MEDICATIONS},
    {"id": "biology", "text": "Which pathways and genes are associated with a chosen condition?",
     "parameter": "condition", "options": [{"value": k, "label": v["name"]} for k, v in CONDITIONS.items()]},
]


class QueryError(ValueError):
    pass


def kidney(session) -> dict:
    diabetic = {c.patient_id: c for c in session.scalars(select(t.Condition).where(t.Condition.concept == "T2DM"))}
    patients = {p.id: p for p in session.scalars(select(t.Patient))}
    series: dict[str, dict[str, t.Observation]] = defaultdict(dict)
    for o in session.scalars(select(t.Observation).where(
            t.Observation.standard_code == CREATININE, t.Observation.converted_value.is_not(None))
            .order_by(t.Observation.id)):
        series[o.patient_id][o.observed_date] = o  # same-day repeats: the later record wins

    matches, ambiguous, excluded = [], [], Counter()
    for pid in sorted(diabetic):
        days = sorted(series.get(pid, {}))
        if len(days) < 2:
            excluded["Fewer than two eligible creatinine measurements"] += 1
            continue
        first, last = series[pid][days[0]], series[pid][days[-1]]
        interval = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
        if interval < MIN_INTERVAL_DAYS:
            excluded[f"Measurements less than {MIN_INTERVAL_DAYS} days apart"] += 1
            continue
        if first.converted_value <= 0:
            excluded["Earliest value is zero"] += 1
            continue
        increase = round((last.converted_value - first.converted_value) / first.converted_value * 100, 6)
        if increase < MIN_INCREASE_PCT:
            excluded[f"Increase below {MIN_INCREASE_PCT:g}%"] += 1
            continue
        band = patients[pid].age_band
        if band in UNDER:
            excluded["Age band below the threshold"] += 1
            continue
        side = lambda o: {"value": o.converted_value, "unit": o.canonical_unit, "date": o.observed_date,
                          "original_value": o.original_value, "original_unit": o.original_unit,
                          "source_ref": o.source_ref, "node_id": f"lab:OBS-{o.id:06d}"}
        row = {
            "patient_id": pid, "age_band": band, "condition": CONDITIONS["T2DM"]["name"],
            "condition_source_ref": diabetic[pid].source_ref, "earliest": side(first), "latest": side(last),
            "interval_days": interval, "increase_pct": round(increase, 1),
            "result": "AGE AMBIGUOUS" if band in STRADDLING else "MATCH",
            "reason": (f"Creatinine rose {increase:.1f}% over {interval} days; "
                       + (f"age band {band} cannot confirm age over {AGE_THRESHOLD}." if band in STRADDLING
                          else f"age band {band} is over {AGE_THRESHOLD}.")),
            "node_ids": [f"patient:{pid}", "condition:T2DM", f"lab:OBS-{first.id:06d}", f"lab:OBS-{last.id:06d}"],
        }
        (ambiguous if band in STRADDLING else matches).append(row)
    pending = sum(1 for p in patients.values() if p.review_pending)
    limitations = [
        DEMO_RULE,
        "Age is known only as a band; the 50–59 band straddles the threshold and is listed separately.",
        "Compares only the earliest and latest value; fluctuations in between are ignored.",
    ]
    if pending:
        limitations.append(f"{pending} records await match review and are evaluated on their own until linked.")
    return {
        "family": "kidney", "question": TEMPLATES[0]["text"],
        "filters": ["Condition: Type 2 diabetes", f"Age over {AGE_THRESHOLD} (by band)",
                    f"Creatinine increase ≥ {MIN_INCREASE_PCT:g}%", f"Interval ≥ {MIN_INTERVAL_DAYS} days"],
        "rule": f"At least {MIN_INCREASE_PCT:g}% increase over at least {MIN_INTERVAL_DAYS} days.",
        "count": len(matches), "results": matches, "age_ambiguous": ambiguous,
        "excluded": dict(sorted(excluded.items())), "evaluated": len(diabetic), "limitations": limitations,
    }


def medication(session, name: str) -> dict:
    drug = next((m for m in MEDICATIONS if m.lower() == (name or "").lower()), None)
    if not drug:
        raise QueryError("Choose a medication from the supported list")
    hyper = {c.patient_id: c for c in session.scalars(select(t.Condition).where(t.Condition.concept == "HTN"))}
    records = defaultdict(list)
    for m in session.scalars(select(t.Medication).where(t.Medication.name == drug).order_by(t.Medication.id)):
        records[m.patient_id].append(m)
    bands = dict(session.execute(select(t.Patient.id, t.Patient.age_band)).all())
    matches, others = [], []
    for pid in sorted(set(records) & set(hyper)):
        active = [m for m in records[pid] if m.status == "active"]
        show = (active or records[pid])[0]
        row = {"patient_id": pid, "age_band": bands[pid], "condition": "Hypertension",
               "condition_source_ref": hyper[pid].source_ref, "medication": drug, "record_status": show.status,
               "record_date": show.authored_date, "medication_source_ref": show.source_ref,
               "result": "MATCH" if active else "NOT COUNTED",
               "reason": (f"Hypertension record and a {drug} record with status 'active'." if active else
                          f"Only a {show.status} {drug} record; not counted as currently on it."),
               "node_ids": [f"patient:{pid}", "condition:HTN", f"medication:{drug}"]}
        (matches if active else others).append(row)
    return {
        "family": "medication", "question": f"Which patients with hypertension are on {drug}?",
        "filters": ["Condition: Hypertension", f"Medication: {drug}", "Record status: active"],
        "count": len(matches), "results": matches, "not_counted": others, "evaluated": len(hyper),
        "limitations": ["'Active' is the status written in the source record; it does not prove the drug is being taken.",
                        "Doses, adherence and stop dates are not modelled.", DEMO_RULE],
    }


def biology(session, condition: str) -> dict:
    if condition not in CONDITIONS:
        raise QueryError("Choose a supported condition")
    target = f"condition:{condition}"
    entities = {e.entity_id: e for e in session.scalars(select(t.BiologicalEntity))}
    rels = session.scalars(select(t.BiologicalRelationship).order_by(t.BiologicalRelationship.id)).all()
    genes = {r.source_id: r for r in rels if r.target_id == target and r.rel_type == "PUBLISHED_RESEARCH_ASSOCIATION"}
    path_rel = {r.source_id: r for r in rels if r.target_id == target and r.rel_type == "ASSOCIATED_WITH"}

    def source(e):
        return {"id": e.entity_id, "name": e.preferred_name, "source_database": e.source_database,
                "source_record_id": e.source_record_id, "source_url": e.source_url,
                "verification_status": e.verification_status}

    def linked(e, rel):
        # A verified record says nothing about whether the link to it is verified: report both.
        return {**source(e), "link_status": rel.verification_status}

    results = []
    for gid in sorted(genes):
        rel = genes[gid]
        protein = next((entities[r.target_id] for r in rels if r.source_id == gid and r.rel_type == "ENCODES"), None)
        links = [r for r in rels if r.source_id == gid and r.target_id.startswith("pathway:")]
        member = [r.target_id for r in links]
        results.append({
            "gene": source(entities[gid]), "protein": source(protein) if protein else None,
            "pathways": [linked(entities[r.target_id], r) for r in links],
            "relationship": "Published research association",
            "relationship_status": rel.verification_status, "relationship_source": rel.source_database,
            "relationship_record_id": rel.source_record_id, "relationship_evidence": rel.evidence,
            "node_ids": [gid, target, *([protein.entity_id] if protein else []), *member],
        })
    name = CONDITIONS[condition]["name"]
    return {
        "family": "biology", "question": f"Which pathways and genes are associated with {name}?",
        "filters": [f"Condition: {name}", "Reference data only; no patient records used"],
        "count": len(results), "results": results,
        "pathways": [linked(entities[p], path_rel[p]) for p in sorted(path_rel)],
        "limitations": ["Population-level reference associations. They say nothing about any patient's genetics, "
                        "disease or pathway activity, and do not establish causation.",
                        "Check the verification status on every row before relying on it.",
                        "The collection is a small curated subset, not a systematic review."],
    }


def execute(session, family: str, medication_name: str | None = None, condition: str | None = None) -> dict:
    if family == "kidney":
        return kidney(session)
    if family == "medication":
        return medication(session, medication_name)
    if family == "biology":
        return biology(session, condition)
    raise QueryError("Unsupported query")
