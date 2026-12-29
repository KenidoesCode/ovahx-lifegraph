import hashlib

from app import config
from scripts.generate_data import generate

from .conftest import truth


def digest():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for d in (config.GENERATED, config.SAMPLES, config.GROUND_TRUTH) for p in sorted(d.iterdir())}


def test_200_patients_and_deterministic():
    first = digest()
    assert generate()["patients"] == 200
    assert digest() == first
    assert len({p["name"] for p in truth("patients.json")}) == 200


def test_every_inventory_span_is_really_planted():
    from app.services.ingestion.readers import split_notes
    notes = {hashlib.sha256(n.encode()).hexdigest(): n
             for n in split_notes((config.GENERATED / "clinical_notes.txt").read_text())}
    for entry in truth("notes.json"):
        text = notes[entry["sha256"]]
        assert entry["identifiers"]
        for i in entry["identifiers"]:
            assert text[i["start"]:i["end"]] == i["value"]
    types = {i["type"] for e in truth("notes.json") for i in e["identifiers"]}
    assert types == {"PERSON", "PHONE", "ADDRESS", "RECORD_ID", "ABHA_ID", "DATE"}


def test_expected_cohorts_follow_the_design():
    roles = {}
    for p in truth("patients.json"):
        roles.setdefault(p["role"], []).append(p["syn_id"])
    expected = truth("expected_queries.json")["kidney"]
    assert expected["match"] == sorted(roles["MATCH"] + roles["BOUNDARY"])
    assert len(expected["match"]) == 13 and len(expected["age_ambiguous"]) == 4
