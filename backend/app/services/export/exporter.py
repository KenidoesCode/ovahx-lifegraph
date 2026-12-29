from __future__ import annotations

import csv
import io
import json
import zipfile

from sqlalchemy import select

from app.models import tables as t
from app.services.export import scanner
from app.services.query_engine import engine as queries
from app.services.scoring import quality
from app.services.standardisation import mapping

CLASSIFICATION = "SYNTHETIC DATA — de-identified demonstration output. Not real patient information."
LIMITATIONS = [
    "Pseudonymised, not anonymised: combinations of attributes could still single out a record.",
    "De-identification of free text is imperfect; notes are excluded unless explicitly requested.",
    "Dates are shifted per patient, so calendar-time analyses across patients are invalid.",
    "Only HbA1c, serum creatinine and glucose are standardised.",
    "Not clinically validated and not assessed for regulatory compliance.",
]

# table, field, description, type, allowed, transformation, classification, limitation
DICTIONARY = [dict(zip(("table", "field", "description", "data_type", "allowed_values", "transformation",
                        "sensitivity", "limitations"), row)) for row in [
    ("patients", "patient_id", "Pseudonym", "string", "OVH-P-NNNN", "Assigned via HMAC-SHA-256 identity token", "Pseudonymous identifier", "Re-identifiable by the holder of the local linkage table"),
    ("patients", "age_band", "Age band at 2026-01-01", "string", "<30, 30–39 … 70–79, 80+, unknown", "Birth date generalised", "Quasi-identifier", "Exact age unknown"),
    ("patients", "sex", "Sex as recorded", "string", "female, male, unknown", "None", "Quasi-identifier", "Missing for CSV/note-only patients"),
    ("patients", "review_pending", "Possible duplicate awaiting human review", "boolean", "true, false", "Derived", "Non-identifying", "May represent the same person as another row"),
    ("conditions", "patient_id", "Pseudonym", "string", "OVH-P-NNNN", "Linkage", "Pseudonymous identifier", ""),
    ("conditions", "condition_code", "LifeGraph condition concept", "string", "T2DM, HTN, CKD", "Mapped from SNOMED CT, ICD-10 or listed names", "Health data", "Three concepts only"),
    ("conditions", "condition_name", "Concept name", "string", "", "Mapped", "Health data", ""),
    ("conditions", "recorded_date", "Recorded or visit date", "date", "ISO 8601 or empty", "Shifted per patient", "Quasi-identifier", "Often absent"),
    ("conditions", "source_ref", "Internal file:position reference", "string", "Fnnn:x", "Generated", "Non-identifying", ""),
    ("observations", "patient_id", "Pseudonym", "string", "OVH-P-NNNN", "Linkage", "Pseudonymous identifier", ""),
    ("observations", "original_test_name", "Test name as received", "string", "", "Unmapped names are passed through the redactor", "Health data", "Free text"),
    ("observations", "original_value", "Value as received", "number", "≥ 0", "None", "Health data", ""),
    ("observations", "original_unit", "Unit as received", "string", "", "Overlong strings redacted", "Health data", "May be empty or unknown"),
    ("observations", "standard_name", "Standard test name", "string", "", "Alias table", "Health data", "Empty if unmapped"),
    ("observations", "standard_code", "LOINC code", "string", "4548-4, 2160-0, 2345-7", "Alias table", "Health data", "Fasting status is lost for fasting glucose"),
    ("observations", "converted_value", "Value in canonical unit", "number", "", "Explicit unit factor", "Health data", "Empty if unit unknown"),
    ("observations", "canonical_unit", "Canonical unit", "string", "%, mg/dL", "Alias table", "Non-identifying", ""),
    ("observations", "conversion_status", "Outcome of standardisation", "string", "CONVERTED, PRESERVED, UNKNOWN_UNIT, MISSING_UNIT, UNMAPPED_TEST", "Derived", "Non-identifying", ""),
    ("observations", "observed_date", "Sample date", "date", "ISO 8601", "Shifted per patient", "Quasi-identifier", "Intervals preserved within a patient"),
    ("observations", "source_ref", "Internal file:position reference", "string", "Fnnn:x", "Generated", "Non-identifying", ""),
    ("medications", "patient_id", "Pseudonym", "string", "OVH-P-NNNN", "Linkage", "Pseudonymous identifier", ""),
    ("medications", "medication", "Medication name", "string", ", ".join(mapping.MEDICATIONS), "Case-normalised", "Health data", "No dose"),
    ("medications", "record_status", "Status in the source record", "string", "active, completed, unknown", "None", "Health data", "Not proof of current use"),
    ("medications", "authored_date", "Order date", "date", "ISO 8601 or empty", "Shifted per patient", "Quasi-identifier", ""),
    ("medications", "source_ref", "Internal file:position reference", "string", "Fnnn:x", "Generated", "Non-identifying", ""),
    ("clinical_notes", "patient_id", "Pseudonym", "string", "OVH-P-NNNN", "Linkage", "Pseudonymous identifier", ""),
    ("clinical_notes", "redacted_text", "Note after redaction", "string", "", "Presidio and custom recognisers", "POTENTIALLY IDENTIFYING", "Redaction can miss identifiers"),
    ("clinical_notes", "source_ref", "Internal file:position reference", "string", "Fnnn:x", "Generated", "Non-identifying", ""),
]]


def cohort(session, filters: dict) -> list[str]:
    ids = set(session.scalars(select(t.Patient.id)))
    if filters.get("cohort") == "kidney":
        ids &= {r["patient_id"] for r in queries.kidney(session)["results"]}
    if filters.get("condition"):
        ids &= set(session.scalars(select(t.Condition.patient_id).where(t.Condition.concept == filters["condition"])))
    if filters.get("medication"):
        ids &= set(session.scalars(select(t.Medication.patient_id).where(t.Medication.name == filters["medication"])))
    if filters.get("age_band"):
        ids &= set(session.scalars(select(t.Patient.id).where(t.Patient.age_band == filters["age_band"])))
    return sorted(ids)


def build(session, filters: dict) -> dict:
    ids = set(cohort(session, filters))
    excluded = set(filters.get("exclude_refs") or [])

    def rows(model, shape):
        out = [shape(x) for x in session.scalars(select(model).order_by(model.id)) if x.patient_id in ids]
        return [r for r in out if r["source_ref"] not in excluded]

    tables = {
        "patients": [{"patient_id": p.id, "age_band": p.age_band, "sex": p.sex, "review_pending": p.review_pending}
                     for p in session.scalars(select(t.Patient).order_by(t.Patient.id)) if p.id in ids],
        "conditions": rows(t.Condition, lambda c: {
            "patient_id": c.patient_id, "condition_code": c.concept, "condition_name": mapping.CONDITIONS[c.concept]["name"],
            "recorded_date": c.recorded_date, "source_ref": c.source_ref}),
        "observations": rows(t.Observation, lambda o: {k: getattr(o, k) for k in (
            "patient_id", "original_test_name", "original_value", "original_unit", "standard_name", "standard_code",
            "converted_value", "canonical_unit", "conversion_status", "observed_date", "source_ref")}),
        "medications": rows(t.Medication, lambda m: {
            "patient_id": m.patient_id, "medication": m.name, "record_status": m.status,
            "authored_date": m.authored_date, "source_ref": m.source_ref}),
    }
    if filters.get("include_notes"):
        tables["clinical_notes"] = rows(t.ClinicalNote, lambda n: {
            "patient_id": n.patient_id, "redacted_text": n.redacted_text, "source_ref": n.source_ref})

    mappings = sorted({(o["original_test_name"], o["standard_name"], o["standard_code"], o["canonical_unit"])
                       for o in tables["observations"] if o["standard_code"] and o["canonical_unit"]})
    score = quality.compute(session)
    metadata = {
        "export_date": t.now(), "classification": CLASSIFICATION,
        "filters": {k: v for k, v in filters.items() if v not in (None, "", [], False)},
        "record_counts": {k: len(v) for k, v in tables.items()},
        "quality_score": {"overall": score["after"]["overall"], "dimensions": score["after"]["dimensions"],
                          "scope": "Whole dataset, not only this cohort"},
        "terminology_mappings": [dict(zip(("source_name", "standard_name", "loinc", "canonical_unit"), m)) for m in mappings],
        "unit_conversions": {"creatinine": "µmol/L = mg/dL × 88.4", "glucose": "mmol/L = mg/dL ÷ 18.018"},
        "known_limitations": LIMITATIONS,
    }
    dictionary = [d for d in DICTIONARY if d["table"] in tables]
    return {"metadata": metadata, "data_dictionary": dictionary, "tables": tables,
            "findings": scanner.scan(tables, scanner.identifier_inventory(session))}


def to_json(bundle: dict) -> bytes:
    return json.dumps({k: bundle[k] for k in ("metadata", "data_dictionary", "tables")},
                      indent=2, ensure_ascii=False).encode()


def _cell(v):
    # Neutralise spreadsheet formula injection in text cells.
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def csv_text(rows: list[dict], fields: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fields)
    w.writeheader()
    w.writerows({k: _cell(v) for k, v in r.items()} for r in rows)
    return buf.getvalue()


def to_csv_zip(bundle: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rows in bundle["tables"].items():
            fields = [d["field"] for d in bundle["data_dictionary"] if d["table"] == name]
            z.writestr(f"{name}.csv", csv_text(rows, fields))
        z.writestr("data_dictionary.csv", csv_text(bundle["data_dictionary"], list(DICTIONARY[0])))
        z.writestr("export_metadata.json", json.dumps(bundle["metadata"], indent=2, ensure_ascii=False))
    return buf.getvalue()
