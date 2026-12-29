import json

from sqlalchemy import select

from app.database import session_scope
from app.models import tables as t
from app.services.matching.matcher import HIGH, REVIEW, UNMATCHED, Known, MatchIndex
from app.services.query_engine import engine as queries

from .conftest import syn_ids, truth

K = Known("P1", "meera rao", "1960-01-01", "9000000001")


def match(name, dob, phone, known=(K,)):
    return MatchIndex(list(known)).match(name, dob, phone)


def test_rules():
    assert match("meera rao", "1960-01-01", "9000000001").classification == HIGH
    assert match("meera rao", "1960-01-01", "").classification == HIGH
    assert match("meera raoo", "1960-01-01", "9000000001").classification == HIGH
    assert match("meera rao", "1960-01-01", "9111111111").classification == REVIEW
    assert match("meera rao", "1961-01-01", "9000000001").classification == REVIEW
    assert match("meena raj", "1960-01-01", "9000000001").classification == REVIEW
    assert match("meera rao", "1975-05-05", "9111111111").classification == UNMATCHED  # name alone
    assert match("arjun rao", "1990-02-02", "9000000001").classification == UNMATCHED  # shared family phone


def test_two_possible_owners_means_review():
    twin = Known("P2", "meera rao", "1960-01-01", "9000000002")
    result = match("meera rao", "1960-01-01", "", (K, twin))
    assert result.classification == REVIEW and len(result.candidates) == 2


def test_one_person_across_three_sources_is_one_patient(loaded):
    with session_scope() as s:
        ids = syn_ids(s)
        kinds: dict = {}
        for ref_patient, kind in s.execute(select(t.SourceRecord.patient_id, t.SourceFile.kind)
                                           .join(t.SourceFile, t.SourceFile.id == t.SourceRecord.file_id)):
            kinds.setdefault(ref_patient, set()).add(kind)
        three = [p for p, k in kinds.items() if k == {"fhir", "csv", "notes"}]
        assert len(three) >= 20
        pending = set(s.scalars(select(t.Patient.id).where(t.Patient.review_pending)))
        owners = [ids[p] for p in ids if p not in pending]
    assert len(owners) == len(set(owners)) == 200  # no splits, no merges among settled records


def test_ambiguous_records_are_queued_not_merged(loaded):
    with session_scope() as s:
        pending = s.scalars(select(t.MatchCandidate)).all()
        assert len(pending) == 7 and all(c.status == "PENDING" for c in pending)
        assert all(c.provisional_id != c.candidate_id for c in pending)


def test_review_link_and_keep(loaded, client):
    queue = client.get("/api/review").json()
    assert "name_similarity" in queue[0]["evidence"]
    with session_scope() as s:
        ids = syn_ids(s)
    role = {p["syn_id"]: p["role"] for p in truth("patients.json")}
    target = next(c for c in queue if role.get(ids.get(c["candidate"]["patient_id"])) == "NEEDS_REVIEW")
    other = next(c for c in queue if c["id"] != target["id"])
    assert client.post(f"/api/review/{target['id']}", json={"decision": "LINK"}).status_code == 200
    assert client.post(f"/api/review/{other['id']}", json={"decision": "KEEP_SEPARATE"}).status_code == 200
    assert client.post(f"/api/review/{target['id']}", json={"decision": "LINK"}).status_code == 409
    with session_scope() as s:
        assert s.get(t.Patient, target["incoming"]["patient_id"]) is None
        assert s.get(t.Patient, other["incoming"]["patient_id"]).review_pending is False
        ids = syn_ids(s)
        found = sorted(ids[r["patient_id"]] for r in queries.kidney(s)["results"])
        assert len(s.scalars(select(t.MatchDecision)).all()) == 2
    assert found == truth("expected_queries.json")["kidney"]["match_after_review_link"]
