import json

import pytest
from sqlalchemy import func, select

from app import config
from app.database import session_scope
from app.models import tables as t
from app.services import pipeline
from app.services.ingestion import readers

from .conftest import fresh, run, sample_uploads

CSV = "patient_name,DOB,phone,test,result,unit,sample_date\n"
ROW = "Test Person,1960-01-01,9000099999,Creatinine,1.0,mg/dL,2025-01-01\n"


def counts():
    with session_scope() as s:
        return {m.__tablename__: s.scalar(select(func.count()).select_from(m))
                for m in (t.Patient, t.Observation, t.Condition, t.Medication, t.ClinicalNote, t.GraphEdge)}


def test_all_three_formats_ingest(loaded):
    kinds = {f["kind"]: f["status"] for f in loaded.summary["files"]}
    assert kinds == {"fhir": "IMPORTED", "csv": "IMPORTED", "notes": "IMPORTED"}
    assert loaded.summary["reasons"]["Unsupported FHIR resource: Encounter"] == 1
    assert loaded.summary["total_records"] == sum(loaded.summary[k] for k in (
        "valid_records", "invalid_records", "duplicate_records", "unsupported_records"))


def test_every_rejected_row_has_a_reason(loaded):
    with session_scope() as s:
        bad = s.scalars(select(t.SourceRecord).where(t.SourceRecord.status != "VALID")).all()
    assert bad and all(r.reason for r in bad)


@pytest.mark.parametrize("row,reason", [
    (",1960-01-01,9000099999,Creatinine,1.0,mg/dL,2025-01-01", "Missing patient identifier"),
    ("A B,,,Creatinine,1.0,mg/dL,2025-01-01", "Missing patient identifier"),
    ("A B,1960-01-01,,Creatinine,,mg/dL,2025-01-01", "Missing observation value"),
    ("A B,1960-01-01,,Creatinine,pending,mg/dL,2025-01-01", "Ambiguous or non-numeric value"),
    ("A B,1960-01-01,,Creatinine,1.0,mg/dL,31/02/2025", "Invalid date"),
])
def test_invalid_rows(row, reason):
    [rec] = readers.read_file("csv", (CSV + row + "\n").encode(), "F")
    assert (rec.status, rec.reason) == ("INVALID", reason)


@pytest.mark.parametrize("kind,content", [
    ("fhir", b"{not json"), ("fhir", b'{"resourceType": "Patient"}'), ("csv", b"a,b\n1,2\n"),
    ("csv", b"\x00\x01\x02"), ("csv", b"\xff\xfe\x00"), ("notes", b"free text without a header"), ("csv", b""),
])
def test_malformed_files_are_rejected(kind, content):
    with pytest.raises(readers.FileRejected):
        readers.read_file(kind, content, "F")


def test_duplicate_rows_are_stored_once(empty_db):
    result = run([pipeline.Upload("a.csv", "csv", (CSV + ROW + ROW).encode())])
    assert result.summary["duplicate_records"] == 1
    assert counts()["observations"] == 1


def test_reimport_adds_nothing(loaded):
    before = counts()
    again = run(sample_uploads())
    assert again.status == "SUCCESS"
    assert {f["status"] for f in again.summary["files"]} == {"ALREADY_IMPORTED"}
    assert counts() == before


def test_same_records_in_a_differently_formatted_file_add_nothing(empty_db):
    run([pipeline.Upload("a.csv", "csv", (CSV + ROW).encode())])
    run([pipeline.Upload("b.csv", "csv", (CSV + ROW + "\n\n").encode())])
    assert (counts()["patients"], counts()["observations"]) == (1, 1)


def test_failure_during_persistence_leaves_data_untouched(loaded, monkeypatch):
    from app.services.graph import builder
    before = counts()

    def boom(_):
        raise RuntimeError("secret Test Person")
    monkeypatch.setattr(builder, "rebuild", boom)
    result = run([pipeline.Upload("a.csv", "csv", (CSV + ROW).encode())])
    assert result.status == "FAILED" and "Test Person" not in result.error
    assert counts() == before
    with session_scope() as s:
        stages = {x.name: x.status for x in s.scalars(select(t.StageExecution).where(t.StageExecution.run_id == result.id))}
    assert stages == {"READ": "SUCCESS", "MATCH": "SUCCESS", "DE-IDENTIFY": "SUCCESS",
                      "STANDARDISE": "SUCCESS", "CONNECT": "FAILED", "SCORE": "PENDING"}
    monkeypatch.undo()
    assert run([pipeline.Upload("a.csv", "csv", (CSV + ROW).encode())]).status == "SUCCESS"


def test_upload_api_limits(client, monkeypatch):
    fresh()
    send = lambda name, data, mime="text/csv": client.post("/api/ingest/upload", files=[("files", (name, data, mime))])
    assert "unsupported format" in send("a.exe", b"x").json()["detail"]
    assert "content type" in send("a.csv", CSV.encode(), "image/png").json()["detail"]
    assert "Malformed JSON" in send("a.json", b"{", "application/json").json()["detail"]
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 10)
    assert "larger than" in send("a.csv", (CSV + ROW).encode()).json()["detail"]
    assert counts()["patients"] == 0


def test_filename_is_never_trusted(client):
    fresh()
    res = client.post("/api/ingest/upload", files=[("files", ("../../Rahul_Sharma.csv", (CSV + ROW).encode(), "text/csv"))])
    run_id = res.json()["run_id"]
    pipeline.run_lock.acquire(); pipeline.run_lock.release()
    body = client.get(f"/api/ingest/runs/{run_id}").text
    assert "upload-1.csv" in body and "Rahul" not in body


def test_persists_across_restart(loaded):
    from app import database
    before = counts()
    database.dispose()
    database.init_db()
    assert counts() == before
