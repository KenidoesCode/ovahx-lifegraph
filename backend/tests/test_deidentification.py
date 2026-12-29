import re
from datetime import date

import pytest
from sqlalchemy import select

from app.database import session_scope
from app.models import tables as t
from app.services.deidentification import engine, evaluation
from app.utils import security
from app.utils.normalise import age_band

from .conftest import syn_ids, truth


@pytest.mark.parametrize("text,value,label", [
    ("Patient: Kavita Menon", "Kavita Menon", "[PERSON]"),
    ("Call 9000012345 tonight", "9000012345", "[PHONE]"),
    ("Lives at 12 Lotus Street, Ashokpur", "12 Lotus Street", "[ADDRESS]"),
    ("Record MRN-100037 opened", "MRN-100037", "[RECORD_ID]"),
    ("ABHA 91-1234-5678-9012 linked", "91-1234-5678-9012", "[ABHA_ID]"),
    ("ABHA 91123456789012 linked", "91123456789012", "[ABHA_ID]"),
    ("Seen on 04/03/2025", "04/03/2025", "[DATE]"),
])
def test_recognisers(text, value, label):
    out = engine.redact(text, engine.detect(text))
    assert value not in out and label in out


def test_field_labels_on_the_next_line_survive_redaction():
    note = "Patient: Priya Verma\nDOB: 16/06/1983\nAddress: 135 Banyan Lane, Suryavan\nVisit date: 2025-08-01"
    out = engine.redact(note, engine.detect(note, ["Priya Verma"], "135 Banyan Lane, Suryavan"))
    assert out == "Patient: [PERSON]\nDOB: [DATE]\nAddress: [ADDRESS]\nVisit date: [DATE]"


def test_a_landmark_address_is_missed_and_counted():
    text = "Currently staying behind the old water tank."
    import hashlib
    inventory = {hashlib.sha256(text.encode()).hexdigest(): [
        {"type": "ADDRESS", "start": 18, "end": 43, "value": text[18:43]}]}
    row = evaluation.evaluate(text, engine.detect(text), inventory)["ADDRESS"]
    assert (row["planted"], row["detected"]) == (1, 0)


def test_evaluation_counts_false_positives_and_na():
    import hashlib
    text = "abc def"
    inv = {hashlib.sha256(text.encode()).hexdigest(): []}
    assert evaluation.evaluate(text, [(0, 3, "PERSON")], inv)["PERSON"]["false_positives"] == 1
    assert evaluation.evaluate("unknown note", [], inv) is None
    assert evaluation.ratios(0, 0, 0)["precision"] is None and evaluation.ratios(0, 0, 0)["recall"] is None


def test_age_bands():
    assert age_band(date(1970, 1, 1)) == "50–59"
    assert age_band(date(1966, 1, 2)) == "50–59" and age_band(date(1966, 1, 1)) == "60–69"


def test_dates_shift_by_one_offset_per_patient(loaded):
    designed = {p["syn_id"]: p for p in truth("patients.json")}
    from app import config
    import csv
    from app.utils.normalise import norm_name, parse_date
    by_name = {norm_name(p["name"]): p["syn_id"] for p in designed.values()}
    originals: dict = {}
    for fname in ("lab_north.csv", "lab_city.csv", "lab_metro.csv"):
        for row in csv.DictReader(open(config.GENERATED / fname)):
            name = row.get("patient_name") or row.get("PatientName") or row.get("full_name")
            day = parse_date(row.get("sample_date") or row.get("collection_date"))
            unit, value = row.get("unit") or row.get("measurement_unit"), row.get("result") or row.get("value") or row.get("result_value")
            if day and norm_name(name) in by_name:
                originals.setdefault(by_name[norm_name(name)], set()).add((value, unit, day))
    with session_scope() as s:
        ids = syn_ids(s)
        offsets = dict(s.execute(select(t.VaultPatient.patient_id, t.VaultPatient.date_offset_days)).all())
        checked = 0
        for o in s.scalars(select(t.Observation)):
            if not offsets[o.patient_id] or o.patient_id not in ids:
                continue
            shifted = date.fromisoformat(o.observed_date)
            for value, unit, day in originals.get(ids[o.patient_id], ()):
                if unit == o.original_unit and value and value.replace(".", "").isdigit() and float(value) == o.original_value \
                        and (shifted - day).days == offsets[o.patient_id]:
                    checked += 1
                    break
        total = len(s.scalars(select(t.Observation)).all())
    assert all(offsets.values()) and checked > total * 0.6  # the rest came from FHIR only


def test_pseudonym_key_is_private_and_keyed():
    security.load_key()
    from app import config
    assert config.KEY_PATH.stat().st_mode & 0o077 == 0
    assert security.keyed_hash("x") != __import__("hashlib").sha256(b"x").hexdigest()


def all_planted():
    values = set()
    for p in truth("patients.json"):
        values |= {p["name"], p["phone"], p["address"], p["mrn"], p["abha"], p["dob"]}
    for n in truth("notes.json"):
        values |= {i["value"] for i in n["identifiers"] if i["type"] != "DATE"}
    return {v.lower() for v in values}


def leaked_in(blob: str) -> list:
    """Whole-word search, so the first name "Uma" does not match inside "Human"."""
    low = blob.lower()
    return [v for v in all_planted() if re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", low)]


def test_no_identifiers_in_graph_search_or_patient_responses(loaded, client):
    with session_scope() as s:
        nodes = s.scalars(select(t.GraphNode.id)).all()
        everything = "".join(f"{n.label}{n.props}" for n in s.scalars(select(t.GraphNode)))
        everything += "".join(f"{e.props}" for e in s.scalars(select(t.GraphEdge)))
    patients = [n for n in nodes if n.startswith("patient:")]
    for node in patients[:15] + ["condition:T2DM"]:
        everything += client.get(f"/api/graph/node/{node}").text
        everything += client.get(f"/api/graph/node/{node}/neighbours").text
    for term in ("OVH", "Meera", "90000", "MRN", "Lotus"):
        hits = client.get("/api/graph/search", params={"q": term}).json()
        everything += "".join(f"{h['label']}{h['props']}" for h in hits)
    everything += client.get("/api/review").text + client.get("/api/data/patients?limit=200").text
    everything += client.get(f"/api/data/patients/{patients[0].split(':')[1]}").text
    assert leaked_in(everything) == []


def test_reported_scores_match_stored_counts(loaded, client):
    report = client.get("/api/quality/deidentification").json()
    o = report["overall"]
    assert o["planted"] == sum(len(n["identifiers"]) for n in truth("notes.json"))
    assert o["missed"] == o["planted"] - o["detected"] > 0
    assert o["precision"] == round(o["detected"] / (o["detected"] + o["false_positives"]), 4)
    assert report["by_type"]["ADDRESS"]["missed"] > 0
