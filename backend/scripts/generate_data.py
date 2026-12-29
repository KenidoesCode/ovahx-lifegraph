"""Deterministic synthetic data generator.

Every patient is assigned a *role* first (e.g. MATCH, SHORT_INTERVAL). Records are
then written to satisfy the role, and the expected query answers are derived from
the roles, never from pipeline output.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
from datetime import date, timedelta

from app import config

FIRST = ["Aarav", "Aditi", "Akhil", "Ananya", "Arjun", "Bhavna", "Chetan", "Deepa", "Dinesh", "Divya",
         "Farhan", "Gauri", "Harish", "Isha", "Jatin", "Kavita", "Kiran", "Lakshmi", "Manoj", "Meera",
         "Mohan", "Nandini", "Nikhil", "Pooja", "Pranav", "Priya", "Rahul", "Rekha", "Rohit", "Sanjana",
         "Sameer", "Shreya", "Suresh", "Swati", "Tarun", "Uma", "Varun", "Vidya", "Yash", "Zoya"]
LAST = ["Agarwal", "Bhat", "Chauhan", "Desai", "Fernandes", "Ghosh", "Gupta", "Hegde", "Iyer", "Joshi",
        "Kapoor", "Kulkarni", "Menon", "Mishra", "Nair", "Pandey", "Patel", "Pillai", "Rao", "Reddy",
        "Saxena", "Shah", "Sharma", "Singh", "Srinivasan", "Thomas", "Trivedi", "Verma"]
STREETS = ["Lotus Street", "Neem Road", "Banyan Lane", "Jasmine Avenue", "Peacock Road", "Coral Street"]
AREAS = ["Ashokpur", "Kaveri Nagar", "Suryavan", "Nilgiri Enclave", "Chandan Vihar", "Meghdoot Colony"]
LANDMARKS = ["behind the old water tank near Sunrise temple", "opposite the blue gate beside the milk depot",
             "two houses past the banyan tree at the weaver quarter"]

ACTIVE_DRUGS = {
    "T2DM": ["Metformin", "Glimepiride", "Insulin glargine"],
    "HTN": ["Amlodipine", "Losartan", "Telmisartan", "Ramipril"],
    "CKD": ["Losartan", "Atorvastatin"],
}
CONDITION_CODES = {
    "T2DM": [("http://snomed.info/sct", "44054006", "Type 2 diabetes mellitus"),
             ("http://hl7.org/fhir/sid/icd-10", "E11", "Type II diabetes"),
             (None, None, "T2DM")],
    "HTN": [("http://snomed.info/sct", "38341003", "Hypertensive disorder"),
            ("http://hl7.org/fhir/sid/icd-10", "I10", "Essential hypertension"),
            (None, None, "HTN")],
    "CKD": [("http://snomed.info/sct", "709044004", "Chronic kidney disease"),
            ("http://hl7.org/fhir/sid/icd-10", "N18", "CKD"),
            (None, None, "Chronic renal disease")],
}
NOTE_CONDITION = {"T2DM": "Type 2 diabetes", "HTN": "Hypertension", "CKD": "Chronic kidney disease"}

TEST_NAMES = {
    "hba1c": ["HbA1c", "HBA1C", "Hb A1c", "Glycated Haemoglobin", "Glycosylated Hemoglobin", "  hba1c ", "HbAlc"],
    "creatinine": ["Creatinine", "Serum Creat", "S. Creatinine", "serum creatinine", "CREATININE", "Serum Creatnine"],
    "glucose": ["Blood Glucose", "Glucose Fasting", "Fasting Glucose", "glucose", "GLUCOSE"],
}

ROLE_COUNTS = [  # (role, count); the remainder are BACKGROUND
    ("MATCH", 12), ("AGE_AMBIGUOUS", 4), ("YOUNG", 3), ("STABLE", 15), ("NO_DIABETES", 8),
    ("SHORT_INTERVAL", 4), ("DECREASE", 4), ("BAD_UNIT", 3), ("JUST_BELOW", 1), ("BOUNDARY", 1),
    ("NEEDS_REVIEW", 1),
]


def abha(rng):
    return f"91-{rng.randrange(1000, 9999)}-{rng.randrange(1000, 9999)}-{rng.randrange(1000, 9999)}"


def dmy(d):
    return d.strftime("%d/%m/%Y")


def make_patients(rng):
    roles = [r for r, n in ROLE_COUNTS for _ in range(n)]
    roles += ["BACKGROUND"] * (200 - len(roles))
    rng.shuffle(roles)
    names = [f"{f} {l}" for f in FIRST for l in LAST]
    rng.shuffle(names)
    patients = []
    for i, role in enumerate(roles):
        if role in ("MATCH", "STABLE", "BOUNDARY", "NEEDS_REVIEW", "JUST_BELOW"):
            age = rng.randint(61, 78)
        elif role == "AGE_AMBIGUOUS":
            age = rng.randint(51, 58)
        elif role == "YOUNG":
            age = rng.randint(32, 48)
        else:
            age = rng.randint(28, 82)
        dob = date(2025 - age, rng.randint(1, 12), rng.randint(1, 28))
        conditions = []
        if role in ("NO_DIABETES",):
            conditions = [rng.choice(["HTN", "CKD"])]
        elif role == "BACKGROUND":
            conditions = rng.choice([["T2DM"], ["HTN"], ["HTN"], ["CKD"], ["T2DM", "HTN"], ["HTN", "CKD"]])
        else:
            conditions = ["T2DM"]
            if rng.random() < 0.45:
                conditions.append("HTN")
        meds = []
        for c in conditions:
            drug = rng.choice(ACTIVE_DRUGS[c])
            if drug not in [m["name"] for m in meds]:
                meds.append({"name": drug, "status": "active", "date": date(2025, rng.randint(1, 9), 10)})
        if rng.random() < 0.22:
            old = rng.choice([d for d in ["Ramipril", "Amlodipine", "Glimepiride", "Telmisartan"]
                              if d not in [m["name"] for m in meds]])
            meds.append({"name": old, "status": "completed", "date": date(2023, rng.randint(1, 12), 5)})
        patients.append({
            "syn_id": f"SYN-{i + 1:04d}", "name": names[i], "dob": dob, "role": role,
            "sex": "female" if names[i].split()[0][-1] == "a" else "male",
            "phone": f"90000{i + 1:05d}",
            "address": f"{rng.randint(2, 240)} {rng.choice(STREETS)}, {rng.choice(AREAS)}",
            "mrn": f"MRN-{100000 + (i + 1) * 37}", "abha": abha(rng),
            "conditions": conditions, "medications": meds,
        })
    # Look-alike people: near-identical names, different birth date and phone. Must never merge.
    background = [p for p in patients if p["role"] == "BACKGROUND"]
    for a, b in zip(background[0:6:2], background[1:6:2]):
        b["name"] = a["name"] + "a" if not a["name"].endswith("a") else a["name"][:-1]
    return patients


def creatinine_series(rng, p):
    """(date, mg/dL) pairs that realise the patient's role."""
    base = round(rng.uniform(0.8, 1.3), 2)
    start = date(2024, rng.randint(1, 10), rng.randint(1, 27))
    later = start + timedelta(days=rng.randint(150, 420))
    role = p["role"]
    if role in ("MATCH", "AGE_AMBIGUOUS", "YOUNG", "NO_DIABETES", "NEEDS_REVIEW"):
        return [(start, base), (later, round(base * rng.uniform(1.32, 1.7), 2))]
    if role == "BOUNDARY":
        return [(start, 1.0), (start + timedelta(days=90), 1.25)]
    if role == "JUST_BELOW":
        return [(start, 1.0), (later, 1.24)]
    if role == "SHORT_INTERVAL":
        return [(start, base), (start + timedelta(days=rng.randint(20, 80)), round(base * 1.5, 2))]
    if role == "DECREASE":
        return [(start, round(base * 1.5, 2)), (later, base)]
    if role == "BAD_UNIT":
        return [(start, base), (later, round(base * 1.6, 2))]
    if role == "STABLE" or rng.random() < 0.55:
        return [(start, base), (later, round(base * rng.uniform(0.93, 1.09), 2))]
    return [(start, base)]


def lab_rows(rng, p):
    """Ordered lab results for a patient, each with the unit it is reported in."""
    rows = []
    series = creatinine_series(rng, p)
    for idx, (d, mg) in enumerate(series):
        umol = p["role"] not in ("BOUNDARY", "JUST_BELOW") and rng.random() < 0.3
        unit = rng.choice(["umol/L", "µmol/L"]) if umol else rng.choice(["mg/dL", "mg/dl"])
        value = round(mg * 88.4, 2) if umol else mg
        if p["role"] == "BAD_UNIT" and idx == 1:
            unit = rng.choice(["", "units", "g/L"])
        rows.append({"kind": "creatinine", "date": d, "value": value, "unit": unit})
    d = date(2025, rng.randint(1, 12), rng.randint(1, 27))
    hb = rng.uniform(6.6, 9.8) if "T2DM" in p["conditions"] else rng.uniform(4.8, 5.8)
    rows.append({"kind": "hba1c", "date": d, "value": round(hb, 1), "unit": rng.choice(["%", "%", "percent"])})
    mgdl = rng.uniform(115, 220) if "T2DM" in p["conditions"] else rng.uniform(75, 110)
    if rng.random() < 0.3:
        rows.append({"kind": "glucose", "date": d, "value": round(mgdl / 18.018, 2), "unit": "mmol/L"})
    else:
        rows.append({"kind": "glucose", "date": d, "value": round(mgdl), "unit": "mg/dL"})
    return rows


def identity_variant(rng, p):
    name = p["name"]
    first, last = name.split(" ", 1)
    name = rng.choice([name, name, name.upper(), f"  {first}   {last} ", f"{last}, {first}", name.lower()])
    phone = rng.choice([p["phone"], f"+91 {p['phone'][:5]} {p['phone'][5:]}", f"{p['phone'][:5]}-{p['phone'][5:]}"])
    return name, phone


def write_csvs(rng, rows_by_file, out):
    schemas = {
        "lab_north.csv": (["patient_name", "DOB", "phone", "mrn", "test", "result", "unit", "sample_date"],
                          ["name", "dob", "phone", "mrn", "test", "value", "unit", "date"], "%Y-%m-%d"),
        "lab_city.csv": (["PatientName", "date_of_birth", "mobile_number", "test_name", "value",
                          "measurement_unit", "collection_date"],
                         ["name", "dob", "phone", "test", "value", "unit", "date"], "%d/%m/%Y"),
        "lab_metro.csv": (["full_name", "birthDate", "phone", "address", "abha_id", "investigation",
                           "result_value", "unit", "collection_date"],
                          ["name", "dob", "phone", "address", "abha", "test", "value", "unit", "date"], "%d-%b-%Y"),
    }
    for fname, (header, keys, fmt) in schemas.items():
        rows = rows_by_file[fname]
        with open(out / fname, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            for r in rows:
                r = dict(r)
                for k in ("dob", "date"):
                    if isinstance(r[k], date):
                        r[k] = r[k].strftime(fmt)
                w.writerow([r[k] for k in keys])


def fhir_entries(rng, p, obs_rows):
    pid = f"pat-{p['syn_id'][-4:]}"
    name, phone = identity_variant(rng, p)
    first, last = p["name"].split(" ", 1)
    ident = [{"system": "urn:synthetic:mrn", "value": p["mrn"]},
             {"system": "urn:synthetic:abha-style", "value": p["abha"]}]
    entries = [{"resourceType": "Patient", "id": pid, "identifier": ident,
                "name": [{"family": last, "given": [first]} if rng.random() < 0.7 else {"text": p["name"]}],
                "gender": p["sex"], "birthDate": p["dob"].isoformat(),
                "telecom": [{"system": "phone", "value": phone}],
                "address": [{"text": p["address"]}]}]
    ref = {"reference": f"Patient/{pid}"}
    for i, c in enumerate(p["conditions"]):
        system, code, display = rng.choice(CONDITION_CODES[c])
        cc = {"text": display}
        if system:
            cc["coding"] = [{"system": system, "code": code, "display": display}]
        res = {"resourceType": "Condition", "id": f"cond-{pid}-{i}", "subject": ref, "code": cc}
        if rng.random() < 0.8:
            res["recordedDate"] = f"202{rng.randint(2, 4)}-0{rng.randint(1, 9)}-15"
        entries.append(res)
    for i, m in enumerate(p["medications"]):
        entries.append({"resourceType": "MedicationRequest", "id": f"med-{pid}-{i}", "subject": ref,
                        "status": m["status"], "intent": "order", "authoredOn": m["date"].isoformat(),
                        "medicationCodeableConcept": {"text": rng.choice([m["name"], m["name"].upper(), m["name"].lower()])}})
    for i, r in enumerate(obs_rows):
        loinc = {"hba1c": "4548-4", "creatinine": "2160-0", "glucose": "2345-7"}[r["kind"]]
        code = {"text": rng.choice(TEST_NAMES[r["kind"]]).strip()}
        if rng.random() < 0.5:
            code["coding"] = [{"system": "http://loinc.org", "code": loinc}]
        entries.append({"resourceType": "Observation", "id": f"obs-{pid}-{i}", "status": "final", "subject": ref,
                        "code": code, "valueQuantity": {"value": r["value"], "unit": r["unit"]},
                        "effectiveDateTime": r["date"].isoformat() + rng.choice(["", "T09:30:00+05:30"])})
    return entries


def bundle(resources):
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]}


class NoteBuilder:
    """Builds note text and records the exact span of every planted identifier."""

    def __init__(self):
        self.text = ""
        self.ids = []

    def add(self, s):
        self.text += s
        return self

    def pii(self, kind, value):
        self.ids.append({"type": kind, "value": value, "location": "note_text",
                         "start": len(self.text), "end": len(self.text) + len(value)})
        return self.add(value)


def make_note(rng, p, note_id, visit):
    first = p["name"].split()[0]
    b = NoteBuilder()
    b.add("Patient: ").pii("PERSON", p["name"]).add("\nDOB: ").pii("DATE", dmy(p["dob"]))
    b.add("\nPhone: ").pii("PHONE", p["phone"]).add("\nRecord No: ").pii("RECORD_ID", p["mrn"])
    b.add("\nABHA: ").pii("ABHA_ID", p["abha"]).add("\nAddress: ").pii("ADDRESS", p["address"])
    b.add("\nVisit date: ").pii("DATE", visit.isoformat()).add("\n\n")
    b.pii("PERSON", first).add(rng.choice([
        " attended the clinic for routine follow-up. ", " was reviewed in the outpatient department. ",
        " returned for review of blood sugar and blood pressure records. "]))
    relative = f"{rng.choice(FIRST)} {p['name'].split()[-1]}"
    style = rng.randrange(5)
    if style == 0:
        b.add("Accompanied by ").pii("PERSON", relative).add(", who manages the medicines at home. ")
    elif style == 1:
        b.add("Family contact number ").pii("PHONE", f"+91 98000 {rng.randrange(10000, 99999)}").add(" was noted. ")
    elif style == 2:
        b.add("Referred by Dr. ").pii("PERSON", f"{rng.choice(FIRST)} {rng.choice(LAST)}").add(". ")
    elif style == 3:
        b.add("Currently staying ").pii("ADDRESS", rng.choice(LANDMARKS)).add(". ")
    else:
        b.add("Previous report was filed on ").pii("DATE", dmy(visit - timedelta(days=120)))
        b.add(" under ").pii("RECORD_ID", f"MRN-{rng.randrange(500000, 599999)}").add(". ")
    b.add(rng.choice([
        "Diet and walking advice discussed. Medication history reviewed. ",
        "Serum creatinine and HbA1c results were reviewed with the family. ",
        "No new complaints today. Home glucose readings were discussed. "]))
    b.add("\n\nAssessment: " + "; ".join(NOTE_CONDITION[c] for c in p["conditions"]) + ".")
    current = [m["name"] for m in p["medications"] if m["status"] == "active"]
    previous = [m["name"] for m in p["medications"] if m["status"] == "completed"]
    b.add("\nCurrent medications: " + "; ".join(current) + ".")
    if previous:
        b.add("\nPrevious medications: " + "; ".join(previous) + ".")
    b.add("\n")
    return {"record_id": note_id, "text": b.text, "identifiers": b.ids,
            "sha256": hashlib.sha256(b.text.strip().encode()).hexdigest()}


def expected_answers(patients):
    on = lambda p, d: any(m["name"] == d and m["status"] == "active" for m in p["medications"])
    return {
        "kidney": {
            "match": sorted(p["syn_id"] for p in patients if p["role"] in ("MATCH", "BOUNDARY")),
            "age_ambiguous": sorted(p["syn_id"] for p in patients if p["role"] == "AGE_AMBIGUOUS"),
            "match_after_review_link": sorted(p["syn_id"] for p in patients
                                              if p["role"] in ("MATCH", "BOUNDARY", "NEEDS_REVIEW")),
        },
        "medication": {d: sorted(p["syn_id"] for p in patients if "HTN" in p["conditions"] and on(p, d))
                       for d in ["Amlodipine", "Losartan", "Telmisartan", "Ramipril", "Metformin"]},
    }


def demo_upload():
    """Three new patients. NEW-1 must join the kidney cohort; NEW-2 and NEW-3 must not."""
    specs = [
        ("demo-1", "Raghav", "Bellare", "1956-04-12", "9111100001", ["T2DM"], "Metformin", [(1.0, "2025-01-10"), (1.48, "2025-09-22")]),
        ("demo-2", "Sunita", "Borkar", "1951-11-03", "9111100002", ["T2DM"], "Glimepiride", [(1.1, "2025-02-01"), (1.12, "2025-08-15")]),
        ("demo-3", "Imran", "Qureshi", "1968-06-21", "9111100003", ["HTN"], "Amlodipine", [(0.9, "2025-03-05")]),
    ]
    resources = []
    for i, (pid, first, last, dob, phone, conditions, drug, series) in enumerate(specs, 1):
        ref = {"reference": f"Patient/{pid}"}
        resources.append({"resourceType": "Patient", "id": pid, "name": [{"family": last, "given": [first]}],
                          "birthDate": dob, "telecom": [{"system": "phone", "value": phone}],
                          "identifier": [{"system": "urn:synthetic:mrn", "value": f"MRN-90000{i}"}],
                          "address": [{"text": f"{i} Demo Road, Ashokpur"}]})
        for c in conditions:
            s, code, display = CONDITION_CODES[c][0]
            resources.append({"resourceType": "Condition", "id": f"c-{pid}-{c}", "subject": ref,
                              "code": {"coding": [{"system": s, "code": code, "display": display}], "text": display}})
        resources.append({"resourceType": "MedicationRequest", "id": f"m-{pid}", "subject": ref, "status": "active",
                          "intent": "order", "authoredOn": "2025-01-10", "medicationCodeableConcept": {"text": drug}})
        for j, (v, d) in enumerate(series):
            resources.append({"resourceType": "Observation", "id": f"o-{pid}-{j}", "status": "final", "subject": ref,
                              "code": {"text": "Serum Creatinine"}, "valueQuantity": {"value": v, "unit": "mg/dL"},
                              "effectiveDateTime": d})
    return bundle(resources)


def generate(seed: int = config.SEED) -> dict:
    rng = random.Random(seed)
    for d in (config.GENERATED, config.GROUND_TRUTH, config.SAMPLES):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    patients = make_patients(rng)

    fhir_a, fhir_b, notes = [], [], []
    csv_rows = {f: [] for f in ("lab_north.csv", "lab_city.csv", "lab_metro.csv")}
    not_in_fhir = {p["syn_id"] for i, p in enumerate(patients) if i % 7 == 3}
    with_note = set(not_in_fhir) | {p["syn_id"] for i, p in enumerate(patients) if i % 5 == 0}

    for p in patients:
        rows = lab_rows(rng, p)
        csv_part = list(rows)
        if p["syn_id"] not in not_in_fhir:
            # The newest creatinine only exists in the hospital system for some patients.
            fhir_obs = []
            if len(rows) > 3 and rng.random() < 0.35 and p["role"] != "NEEDS_REVIEW":
                fhir_obs.append(rows[1])
                csv_part = [rows[0]] + rows[2:]
            if rng.random() < 0.25:
                fhir_obs.append(csv_part[-1])  # same result reported by two systems
            (fhir_a if len(fhir_a) < 600 else fhir_b).extend(fhir_entries(rng, p, fhir_obs))
        home = rng.choice(list(csv_rows))
        name, phone = identity_variant(rng, p)
        if p["role"] == "BACKGROUND" and rng.random() < 0.08:  # spelling slip; phone and birth date still agree
            name = p["name"] + p["name"][-1]
        for idx, r in enumerate(csv_part):
            row = {"name": name, "dob": p["dob"], "phone": phone, "mrn": p["mrn"], "address": p["address"],
                   "abha": p["abha"], "test": rng.choice(TEST_NAMES[r["kind"]]), "value": r["value"],
                   "unit": r["unit"], "date": r["date"]}
            if p["role"] == "NEEDS_REVIEW" and r["kind"] == "creatinine" and idx == 1:
                row["phone"] = "9222200001"  # changed number: evidence no longer unambiguous
                row["mrn"] = ""
            csv_rows[home].append(row)
            if rng.random() < 0.04:
                csv_rows[home].append(dict(row))  # exact duplicate row
        if p["syn_id"] in with_note:
            notes.append(make_note(rng, p, f"NOTE-{len(notes) + 1:04d}",
                                   date(2025, rng.randint(1, 12), rng.randint(1, 27))))

    # Extra ambiguous identities, invalid rows and unmapped tests.
    pool = [p for p in patients if p["role"] == "BACKGROUND" and p["syn_id"] not in not_in_fhir][10:]
    for i, p in enumerate(pool[:6]):
        row = {"name": p["name"], "dob": p["dob"], "phone": p["phone"], "mrn": "", "address": p["address"],
               "abha": "", "test": "HbA1c", "value": round(rng.uniform(5, 8), 1), "unit": "%",
               "date": date(2025, 6, i + 1)}
        if i < 3:
            row["phone"] = f"92222001{i:02d}"
        else:
            row["dob"] = p["dob"] + timedelta(days=31)
        csv_rows["lab_north.csv"].append(row)
    bad = [("", "1.1", "mg/dL", "2025-01-05"), ("Creatinine", "", "mg/dL", "2025-01-05"),
           ("Creatinine", "pending", "mg/dL", "2025-01-05"), ("Creatinine", "<0.2", "mg/dL", "2025-01-05"),
           ("HbA1c", "7.1", "%", "31/02/2025"), ("HbA1c", "7.1", "%", "not recorded"),
           ("Serum Uric Acid", "5.4", "mg/dL", "2025-04-02"), ("Creat clearance", "80", "mL/min", "2025-04-02"),
           ("HbA1c", "53", "mmol/mol", "2025-04-02"), ("Glucose", "102", "", "2025-04-02")]
    for i, (test, value, unit, d) in enumerate(bad):
        p = pool[10 + i]
        csv_rows["lab_north.csv"].append({"name": p["name"], "dob": p["dob"], "phone": p["phone"], "mrn": p["mrn"],
                                          "test": test, "value": value, "unit": unit, "date": d,
                                          "address": p["address"], "abha": p["abha"]})
    csv_rows["lab_city.csv"].append({"name": "", "dob": date(1970, 1, 1), "phone": "", "test": "Glucose",
                                     "value": 99, "unit": "mg/dL", "date": date(2025, 2, 2), "mrn": "",
                                     "address": "", "abha": ""})
    for rows in csv_rows.values():
        rng.shuffle(rows)

    fhir_b.append({"resourceType": "Encounter", "id": "enc-unsupported-1", "status": "finished"})
    fhir_b.append(fhir_b[0])  # repeated resource

    write_csvs(rng, csv_rows, config.GENERATED)
    for name, res in (("ehr_bundle_a.json", fhir_a), ("ehr_bundle_b.json", fhir_b)):
        (config.GENERATED / name).write_text(json.dumps(bundle(res), indent=1), encoding="utf-8")
    (config.GENERATED / "clinical_notes.txt").write_text(
        "".join(f"=== CLINICAL NOTE {n['record_id']} ===\n{n['text']}\n" for n in notes), encoding="utf-8")
    (config.SAMPLES / config.DEMO_UPLOAD).write_text(json.dumps(demo_upload(), indent=1), encoding="utf-8")

    truth_patients = [{**p, "dob": p["dob"].isoformat(),
                       "medications": [{**m, "date": m["date"].isoformat()} for m in p["medications"]]}
                      for p in patients]
    gt = config.GROUND_TRUTH
    (gt / "patients.json").write_text(json.dumps(truth_patients, indent=1), encoding="utf-8")
    (gt / "notes.json").write_text(json.dumps(
        [{k: n[k] for k in ("record_id", "sha256", "identifiers")} for n in notes], indent=1), encoding="utf-8")
    (gt / "expected_queries.json").write_text(json.dumps(expected_answers(patients), indent=1), encoding="utf-8")
    return {"patients": len(patients), "notes": len(notes),
            "csv_rows": sum(map(len, csv_rows.values())), "fhir_resources": len(fhir_a) + len(fhir_b)}


if __name__ == "__main__":
    print("Synthetic data generated:", generate())
