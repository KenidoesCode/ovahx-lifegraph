"""Paths and tunable constants. Every location can be redirected for tests."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("LIFEGRAPH_DATA_DIR", ROOT / "data"))
GENERATED = DATA / "generated"
SAMPLES = DATA / "samples"
REFERENCE = Path(os.environ.get("LIFEGRAPH_REFERENCE_DIR", ROOT / "data" / "reference"))
UPLOADS = DATA / "uploads"
GROUND_TRUTH = DATA / "ground_truth"
RUNTIME = DATA / "runtime"
DB_PATH = RUNTIME / "lifegraph.db"
KEY_PATH = RUNTIME / "pseudonym.key"

SEED = 20260101
# Ages are computed as of this fixed date so results never drift with the calendar.
AGE_REFERENCE_DATE = date(2026, 1, 1)
MAX_UPLOAD_BYTES = int(os.environ.get("LIFEGRAPH_MAX_UPLOAD_BYTES", 5 * 1024 * 1024))
MAX_UPLOAD_FILES = 10
DATE_SHIFT_MAX_DAYS = 180

SAMPLE_FILES = [  # processing order: richest identity data first
    "ehr_bundle_a.json", "ehr_bundle_b.json",
    "lab_north.csv", "lab_city.csv", "lab_metro.csv",
    "clinical_notes.txt",
]
DEMO_UPLOAD = "demo_upload.json"
