import csv
import io
import json
import zipfile

from app.database import session_scope
from app.models import tables as t
from app.services.export import exporter

from .conftest import truth
from .test_deidentification import leaked_in


def test_csv_and_json_are_complete_and_clean(loaded, client):
    body = {"cohort": "all", "condition": "HTN"}
    preview = client.post("/api/export/preview", json=body).json()
    assert preview["blocked"] is False and preview["metadata"]["record_counts"]["patients"] > 50

    doc = client.post("/api/export/json", json=body).json()
    assert set(doc) == {"metadata", "data_dictionary", "tables"}
    for key in ("export_date", "filters", "record_counts", "quality_score", "terminology_mappings",
                "known_limitations", "classification"):
        assert doc["metadata"][key]
    assert doc["metadata"]["filters"]["condition"] == "HTN"
    for table, rows in doc["tables"].items():
        fields = {d["field"] for d in doc["data_dictionary"] if d["table"] == table}
        assert all(set(r) == fields for r in rows)

    res = client.post("/api/export/csv", json=body)
    z = zipfile.ZipFile(io.BytesIO(res.content))
    assert {"patients.csv", "observations.csv", "data_dictionary.csv", "export_metadata.json"} <= set(z.namelist())
    assert len(list(csv.DictReader(io.StringIO(z.read("patients.csv").decode())))) == len(doc["tables"]["patients"])

    assert leaked_in(json.dumps(doc) + "".join(z.read(n).decode() for n in z.namelist())) == []


def test_notes_with_missed_identifiers_block_the_export_until_excluded(loaded, client):
    body = {"include_notes": True}
    res = client.post("/api/export/json", json=body)
    assert res.status_code == 422
    findings = res.json()["findings"]
    assert findings and all(f["category"] and f["record_ref"] for f in findings)
    assert leaked_in(res.text) == []
    preview = client.post("/api/export/preview", json=body)
    assert preview.json()["blocked"] and leaked_in(preview.text) == []
    body["exclude_refs"] = sorted({f["record_ref"] for f in findings})
    clean = client.post("/api/export/json", json=body)
    assert clean.status_code == 200
    assert leaked_in(clean.text) == []


def test_planted_identifier_anywhere_blocks_export(loaded, client):
    victim = truth("patients.json")[0]
    for value in (victim["name"], victim["phone"], victim["mrn"], victim["abha"], victim["address"]):
        with session_scope() as s:
            o = s.get(t.Observation, 1)
            original, o.original_test_name = o.original_test_name, f"note: {value}"
        res = client.post("/api/export/csv", json={})
        assert res.status_code == 422, value
        assert value not in res.text
        with session_scope() as s:
            s.get(t.Observation, 1).original_test_name = original
    assert client.post("/api/export/csv", json={}).status_code == 200


def test_formula_cells_are_neutralised():
    assert exporter.csv_text([{"a": "=1+1"}], ["a"]).splitlines()[1] == "'=1+1"


def test_local_only(client):
    assert client.get("/api/health", headers={"origin": "https://example.com"}).status_code == 403
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400
    bad = client.post("/api/query/execute", json={"family": "Zed Person"})
    assert bad.status_code == 422 and "Zed Person" not in bad.text
