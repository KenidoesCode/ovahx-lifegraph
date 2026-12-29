"""Stage 1 READ: parse CSV, a FHIR R4 subset and delimited clinical notes into RawRecords."""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.utils.normalise import norm_phone, parse_date

SUPPORTED_EXTENSIONS = {".csv": "csv", ".json": "fhir", ".txt": "notes"}
ALLOWED_MIME = {
    "csv": {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain", "application/octet-stream", ""},
    "fhir": {"application/json", "application/fhir+json", "text/plain", "application/octet-stream", ""},
    "notes": {"text/plain", "application/octet-stream", ""},
}
FHIR_SUPPORTED = ("Patient", "Condition", "Observation", "MedicationRequest")

CSV_ALIASES = {
    "name": ("patient_name", "patientname", "full_name"),
    "dob": ("dob", "date_of_birth", "birthdate"),
    "phone": ("phone", "mobile_number", "contact"),
    "test": ("test", "test_name", "investigation"),
    "value": ("result", "value", "result_value"),
    "unit": ("unit", "measurement_unit"),
    "date": ("sample_date", "collection_date"),
    "mrn": ("mrn", "record_no"),
    "address": ("address",),
    "abha": ("abha_id",),
}


class FileRejected(ValueError):
    """The whole file cannot be processed. The message never contains file content."""


@dataclass
class Identity:
    name: str = ""
    dob: str = ""  # ISO
    phone: str = ""
    address: str = ""
    mrn: str = ""
    abha: str = ""
    sex: str = "unknown"


@dataclass
class RawRecord:
    ref: str
    kind: str  # identity observation condition medication note unsupported
    status: str = "VALID"
    reason: str | None = None
    identity: Identity | None = None
    data: dict[str, Any] = field(default_factory=dict)
    patient_id: str | None = None
    match_class: str | None = None

    def fail(self, reason: str, status: str = "INVALID") -> "RawRecord":
        self.status, self.reason = status, reason
        return self


def decode(content: bytes) -> str:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileRejected("File is not valid UTF-8 text") from exc
    if "\x00" in text:
        raise FileRejected("Binary content is not supported")
    return text


def check_identity(rec: RawRecord) -> RawRecord:
    i = rec.identity
    if rec.status == "VALID" and (not i or not i.name.strip() or not (i.dob or i.phone)):
        rec.fail("Missing patient identifier")
    return rec


def csv_columns(header: list[str]) -> dict[str, str]:
    lower = {h.strip().lower(): h for h in header if h}
    cols = {k: next((lower[a] for a in aliases if a in lower), None) for k, aliases in CSV_ALIASES.items()}
    if not all(cols[k] for k in ("name", "test", "value", "date")):
        raise FileRejected("Unrecognised file structure: CSV needs patient name, test, value and date columns")
    return cols


def read_csv(text: str, prefix: str) -> list[RawRecord]:
    try:
        reader = csv.DictReader(io.StringIO(text), strict=True)
        cols = csv_columns(reader.fieldnames or [])
        rows = list(reader)
    except csv.Error as exc:
        raise FileRejected("Malformed CSV") from exc
    out = []
    for n, row in enumerate(rows, 1):
        get = lambda k: (row.get(cols[k]) or "").strip() if cols[k] else ""
        dob = parse_date(get("dob"))
        ident = Identity(get("name"), dob.isoformat() if dob else "", norm_phone(get("phone")),
                         get("address"), get("mrn"), get("abha"))
        rec = RawRecord(f"{prefix}:R{n}", "observation", identity=ident,
                        data={"test": get("test"), "value": get("value"), "unit": get("unit"),
                              "date": get("date"), "loinc": None})
        if None in row:
            rec.fail("Row has more fields than the header")
        out.append(check_observation(check_identity(rec)))
    return out


def check_observation(rec: RawRecord) -> RawRecord:
    if rec.status != "VALID":
        return rec
    d = rec.data
    if not d["test"]:
        return rec.fail("Missing test name")
    if d["value"] in ("", None):
        return rec.fail("Missing observation value")
    try:
        number = float(d["value"])
    except (TypeError, ValueError):
        return rec.fail("Ambiguous or non-numeric value")
    if not (0 <= number < 1e7):
        return rec.fail("Value out of accepted range")
    d["number"] = number
    parsed = parse_date(d["date"])
    if not parsed:
        return rec.fail("Invalid date")
    d["iso_date"] = parsed.isoformat()
    return rec


def _fhir_identity(res: dict) -> Identity:
    name = (res.get("name") or [{}])[0]
    full = name.get("text") or " ".join([*(name.get("given") or []), name.get("family") or ""]).strip()
    phone = next((t.get("value", "") for t in res.get("telecom") or [] if t.get("system") == "phone"), "")
    ids = {i.get("system"): i.get("value", "") for i in res.get("identifier") or []}
    dob = parse_date(res.get("birthDate", ""))
    return Identity(full, dob.isoformat() if dob else "", norm_phone(phone),
                    (res.get("address") or [{}])[0].get("text", ""), ids.get("urn:synthetic:mrn", ""),
                    ids.get("urn:synthetic:abha-style", ""), str(res.get("gender") or "unknown")[:10])


def read_fhir(text: str, prefix: str) -> list[RawRecord]:
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise FileRejected("Malformed JSON") from exc
    if not isinstance(doc, dict) or doc.get("resourceType") != "Bundle" or not isinstance(doc.get("entry"), list):
        raise FileRejected("Not a FHIR Bundle with an entry list")

    records: list[RawRecord] = []
    patients: dict[str, RawRecord] = {}
    clinical: list[tuple[RawRecord, dict]] = []
    seen: set[tuple[str, str]] = set()
    for n, entry in enumerate(doc["entry"], 1):
        ref = f"{prefix}:E{n}"
        res = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(res, dict) or not isinstance(res.get("resourceType"), str):
            records.append(RawRecord(ref, "unsupported").fail("Entry has no resource"))
            continue
        rtype = res["resourceType"]
        if rtype not in FHIR_SUPPORTED:
            safe = rtype if re.fullmatch(r"[A-Za-z]{1,40}", rtype) else "unrecognised"
            records.append(RawRecord(ref, "unsupported").fail(f"Unsupported FHIR resource: {safe}", "UNSUPPORTED"))
            continue
        key = (rtype, str(res.get("id")))
        kind = {"Patient": "identity", "Condition": "condition", "Observation": "observation",
                "MedicationRequest": "medication"}[rtype]
        rec = RawRecord(ref, kind)
        records.append(rec)
        if res.get("id") and key in seen:
            rec.fail("Repeated resource id in bundle", "DUPLICATE")
            continue
        seen.add(key)
        try:
            if rtype == "Patient":
                rec.identity = _fhir_identity(res)
                check_identity(rec)
                if res.get("id"):
                    patients[f"Patient/{res['id']}"] = rec
                    if entry.get("fullUrl"):
                        patients[entry["fullUrl"]] = rec
            else:
                clinical.append((rec, res))
        except (AttributeError, TypeError, IndexError, KeyError):
            rec.fail("Resource structure is invalid")

    for rec, res in clinical:
        try:
            owner = patients.get((res.get("subject") or {}).get("reference"))
            if owner is None or owner.status != "VALID":
                rec.fail("Missing patient identifier")
                continue
            rec.identity = owner.identity
            if rec.kind == "condition":
                code = res.get("code") or {}
                codings = code.get("coding") or []
                recorded = parse_date(res.get("recordedDate", ""))
                rec.data = {"codes": [(c.get("system"), c.get("code")) for c in codings],
                            "names": [code.get("text", "")] + [c.get("display", "") for c in codings],
                            "iso_date": recorded.isoformat() if recorded else None}
            elif rec.kind == "medication":
                concept = res.get("medicationCodeableConcept") or {}
                authored = parse_date(res.get("authoredOn", ""))
                status = res.get("status")
                rec.data = {"name": concept.get("text") or (concept.get("coding") or [{}])[0].get("display", ""),
                            "status": status if status in ("active", "completed") else "unknown",
                            "iso_date": authored.isoformat() if authored else None}
                if not rec.data["name"]:
                    rec.fail("Missing medication name")
            else:
                code = res.get("code") or {}
                codings = code.get("coding") or []
                loinc = next((c.get("code") for c in codings if c.get("system") == "http://loinc.org"), None)
                quantity = res.get("valueQuantity") or {}
                value = quantity.get("value")
                rec.data = {"test": str(code.get("text") or (codings[0].get("display") if codings else "") or loinc or ""),
                            "value": "" if value is None else value, "unit": str(quantity.get("unit") or ""),
                            "date": str(res.get("effectiveDateTime") or ""), "loinc": loinc}
                check_observation(rec)
        except (AttributeError, TypeError, IndexError, KeyError):
            rec.fail("Resource structure is invalid")
    return records


NOTE_SPLIT = re.compile(r"^=== CLINICAL NOTE .*===\s*$", re.M)


def split_notes(text: str) -> list[str]:
    parts = NOTE_SPLIT.split(text)
    if len(parts) < 2 or parts[0].strip():
        raise FileRejected("Unrecognised file structure: notes must start with '=== CLINICAL NOTE <id> ==='")
    return [p.strip() for p in parts[1:]]


def read_notes(text: str, prefix: str) -> list[RawRecord]:
    out = []
    for n, body in enumerate(split_notes(text), 1):
        def header(label: str) -> str:
            m = re.search(rf"^{label}:[ \t]*(.+)$", body, re.M)
            return m.group(1).strip() if m else ""

        dob, visit = parse_date(header("DOB")), parse_date(header("Visit date"))
        ident = Identity(header("Patient"), dob.isoformat() if dob else "", norm_phone(header("Phone")),
                         header("Address"), header("Record No"), header("ABHA"))
        split = lambda s: [x.strip() for x in s.rstrip(".").split(";") if x.strip()]
        rec = RawRecord(f"{prefix}:N{n}", "note", identity=ident, data={
            "text": body, "iso_date": visit.isoformat() if visit else None,
            "conditions": split(header("Assessment")),
            "current": split(header("Current medications")),
            "previous": split(header("Previous medications"))})
        out.append(check_identity(rec))
    return out


def read_file(kind: str, content: bytes, prefix: str) -> list[RawRecord]:
    text = decode(content)
    records = {"csv": read_csv, "fhir": read_fhir, "notes": read_notes}[kind](text, prefix)
    if not records:
        raise FileRejected("File contains no records")
    return records
