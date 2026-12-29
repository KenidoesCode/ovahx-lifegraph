import json

import pytest

from app import config
from app.database import session_scope
from app.services.query_engine import engine as queries
from app.services.query_engine import parser

from .conftest import fresh, run, sample_uploads, syn_ids, truth, upload


def kidney_sets(s):
    ids, r = syn_ids(s), queries.kidney(s)
    return (sorted(ids.get(x["patient_id"], x["patient_id"]) for x in r["results"]),
            sorted(ids.get(x["patient_id"], x["patient_id"]) for x in r["age_ambiguous"]))


def test_kidney_query_returns_exactly_the_designed_cohort(loaded):
    expected = truth("expected_queries.json")["kidney"]
    with session_scope() as s:
        match, ambiguous = kidney_sets(s)
        result = queries.kidney(s)
    assert match == expected["match"] and ambiguous == expected["age_ambiguous"]
    for row in result["results"]:
        a, b = row["earliest"], row["latest"]
        assert row["increase_pct"] == round((b["value"] - a["value"]) / a["value"] * 100, 1) >= 25
        assert row["interval_days"] >= 90
    assert "Demo rule only — not clinical guidance." in result["limitations"]


@pytest.mark.parametrize("drug", ["Amlodipine", "Losartan", "Telmisartan", "Ramipril", "Metformin"])
def test_medication_query(loaded, drug):
    with session_scope() as s:
        ids, r = syn_ids(s), queries.medication(s, drug)
    assert sorted(ids[x["patient_id"]] for x in r["results"]) == truth("expected_queries.json")["medication"][drug]
    assert all(x["record_status"] != "active" for x in r["not_counted"])


def test_biology_query_matches_reference(loaded):
    data = json.loads((config.REFERENCE / "reference.json").read_text())
    for code in ("T2DM", "HTN", "CKD"):
        expected = sorted(r["source_id"] for r in data["relationships"]
                          if r["target_id"] == f"condition:{code}" and r["rel_type"] == "PUBLISHED_RESEARCH_ASSOCIATION")
        with session_scope() as s:
            r = queries.biology(s, code)
        assert [x["gene"]["id"] for x in r["results"]] == expected
        assert all(x["relationship"] == "Published research association" and x["relationship_status"]
                   for x in r["results"])
        status = {(x["source_id"], x["target_id"]): x["verification_status"] for x in data["relationships"]}
        assert all(p["link_status"] == status[(p["id"], f"condition:{code}")] for p in r["pathways"])


def test_demo_upload_changes_the_answer(empty_db):
    run(sample_uploads())
    with session_scope() as s:
        before = {r["patient_id"] for r in queries.kidney(s)["results"]}
    assert run([upload(config.SAMPLES / config.DEMO_UPLOAD)]).status == "SUCCESS"
    with session_scope() as s:
        after = {r["patient_id"] for r in queries.kidney(s)["results"]}
    assert before < after and len(after - before) == 1
    run([upload(config.SAMPLES / config.DEMO_UPLOAD)])
    with session_scope() as s:
        assert {r["patient_id"] for r in queries.kidney(s)["results"]} == after


def test_reset_restores_the_same_answers(empty_db):
    run(sample_uploads())
    with session_scope() as s:
        first = kidney_sets(s)
    fresh()
    run(sample_uploads())
    with session_scope() as s:
        assert kidney_sets(s) == first


@pytest.mark.parametrize("text,expected", [
    ("Which diabetic patients over 50 have worsening kidney results?", {"family": "kidney"}),
    ("diabetic patients with rising creatinine", {"family": "kidney"}),
    ("Which patients with hypertension are on losartan?", {"family": "medication", "medication": "Losartan"}),
    ("Which genes and pathways are associated with chronic kidney disease?", {"family": "biology", "condition": "CKD"}),
    ("pathways for type 2 diabetes", {"family": "biology", "condition": "T2DM"}),
])
def test_parser_accepts_supported_forms(text, expected):
    assert parser.parse(text) == expected


@pytest.mark.parametrize("text", [
    "What should I prescribe?", "Which diabetic patients over 70 have worsening kidney results?",
    "Which patients with hypertension are not on losartan?", "Which patients with hypertension are on a drug?",
    "Which non-diabetic patients have worsening kidney results?", "genes for asthma",
    "Which diabetic patients on metformin have worsening kidney results?", "",
])
def test_parser_refuses_what_it_cannot_honour(text):
    assert parser.parse(text) is None
