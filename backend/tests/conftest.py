"""Each test session works in a temporary data directory; the developer's data is never touched."""
import json
import os
import shutil
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="lifegraph-test-"))
os.environ["LIFEGRAPH_DATA_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parents[2]
os.environ["LIFEGRAPH_REFERENCE_DIR"] = str(ROOT / "data" / "reference")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app import config, database  # noqa: E402
from app.models import tables as t  # noqa: E402
from app.services import pipeline, reset  # noqa: E402
from app.services.ingestion import readers  # noqa: E402
from scripts.generate_data import generate  # noqa: E402

generate()


def truth(name):
    return json.loads((config.GROUND_TRUTH / name).read_text(encoding="utf-8"))


def upload(path: Path):
    return pipeline.Upload(path.name, readers.SUPPORTED_EXTENSIONS[path.suffix], path.read_bytes())


def sample_uploads():
    return [upload(config.GENERATED / f) for f in config.SAMPLE_FILES]


def run(uploads, trigger="test"):
    run_id = pipeline.start(trigger, uploads, background=False)
    with database.session_scope() as s:
        return s.get(t.ProcessingRun, run_id)


def syn_ids(session) -> dict:
    """pseudonym -> synthetic ground-truth id, via the record numbers held in the protected layer."""
    by_mrn = {p["mrn"]: p["syn_id"] for p in truth("patients.json")}
    out = {}
    for v in session.scalars(select(t.VaultKnownValue).where(t.VaultKnownValue.category == "RECORD_ID")):
        if v.value in by_mrn:
            out[v.patient_id] = by_mrn[v.value]
    return out


def fresh():
    reset.reset_database()


@pytest.fixture
def empty_db():
    fresh()


_snapshot = {}


@pytest.fixture
def loaded():
    """The full sample dataset, restored from a snapshot so each test starts clean."""
    import sqlite3
    snap = TMP / "snapshot.db"
    if not _snapshot:
        fresh()
        result = run(sample_uploads(), "sample")
        assert result.status == "SUCCESS", result.error
        _snapshot["run"] = result
    database.dispose()
    config.RUNTIME.mkdir(parents=True, exist_ok=True)
    src, dst = (snap, config.DB_PATH) if snap.exists() else (config.DB_PATH, snap)
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    a.backup(b)
    a.close(), b.close()
    database.engine()
    return _snapshot["run"]


@pytest.fixture
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


def pytest_sessionfinish():
    database.dispose()
    shutil.rmtree(TMP, ignore_errors=True)
