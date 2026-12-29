"""Orchestrates READ -> MATCH -> DE-IDENTIFY -> STANDARDISE -> CONNECT -> SCORE.

Stages 1-4 work in memory and write only their status rows. CONNECT persists all data
in one transaction, so a failure never leaves a partial import behind.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select

from app.database import session_scope
from app.models import tables as t
from app.services.deidentification import engine as deid
from app.services.deidentification import evaluation
from app.services.graph import builder
from app.services.ingestion import readers
from app.services.matching.matcher import HIGH, REVIEW, Known, MatchIndex
from app.services.scoring import quality
from app.services.standardisation import mapping
from app.utils import security
from app.utils.normalise import age_band, norm_name

STAGES = [
    ("READ", "Parse and validate source files"),
    ("MATCH", "Link records that describe the same patient"),
    ("DE-IDENTIFY", "Pseudonymise, shift dates, redact notes"),
    ("STANDARDISE", "Map terminology and convert units"),
    ("CONNECT", "Persist records and build the knowledge graph"),
    ("SCORE", "Measure data quality"),
]
log = logging.getLogger("lifegraph.pipeline")
run_lock = threading.Lock()


class PipelineBusy(RuntimeError):
    pass


@dataclass
class Upload:
    label: str
    kind: str
    content: bytes


def create_run(trigger: str) -> int:
    with session_scope() as s:
        run = t.ProcessingRun(trigger=trigger, status="RUNNING", summary={})
        s.add(run)
        s.flush()
        s.add_all(t.StageExecution(run_id=run.id, position=i, name=name, log=[]) for i, (name, _) in enumerate(STAGES))
        return run.id


class Stage:
    """Context manager that records real status, counts and duration for one stage."""

    def __init__(self, run_id: int, name: str):
        self.run_id, self.name = run_id, name
        self.processed = self.total = self.failures = 0
        self.log: list[str] = []

    def save(self, status: str, duration: float | None = None):
        with session_scope() as s:
            row = s.scalar(select(t.StageExecution).where(t.StageExecution.run_id == self.run_id,
                                                          t.StageExecution.name == self.name))
            row.status, row.processed, row.total = status, self.processed, self.total
            row.failures, row.log, row.duration_ms = self.failures, list(self.log), duration

    def __enter__(self):
        self.start = time.perf_counter()
        self.save("RUNNING")
        return self

    def __exit__(self, exc_type, exc, tb):
        ms = round((time.perf_counter() - self.start) * 1000, 1)
        if exc_type:
            # Exception text may contain source data, so only the type is exposed.
            self.log.append(f"Stage failed ({exc_type.__name__}). No data from this run was committed.")
        self.save("FAILED" if exc_type else "SUCCESS", ms)
        return False


class Run:
    def __init__(self, run_id: int, uploads: list[Upload]):
        self.id, self.uploads = run_id, uploads
        self.files: list[dict] = []
        self.records: list[readers.RawRecord] = []
        self.file_of: dict[str, int] = {}
        self.new_patients: dict[str, dict] = {}
        self.identities: list[dict] = []
        self.candidates: list[dict] = []
        self.offsets: dict[str, int] = {}
        self.evaluations: list[dict] = []
        self.raw: dict = {}

    # 1 ---------------------------------------------------------------- READ
    def read(self, st: Stage):
        with session_scope() as s:
            seen = set(s.scalars(select(t.ImportFingerprint.sha256)))
            next_file = (s.scalar(select(func.max(t.SourceFile.id))) or 0) + 1
        st.total = len(self.uploads)
        for up in self.uploads:
            digest = hashlib.sha256(up.content).hexdigest()
            info = {"id": next_file + len(self.files), "label": up.label, "kind": up.kind, "sha256": digest,
                    "received": 0, "status": "IMPORTED", "error": None}
            self.files.append(info)
            if digest in seen:
                info["status"] = "ALREADY_IMPORTED"
                st.log.append(f"{up.label}: already imported, nothing added.")
                continue
            seen.add(digest)
            try:
                records = readers.read_file(up.kind, up.content, f"F{info['id']:03d}")
            except readers.FileRejected as exc:
                info.update(status="REJECTED", error=str(exc))
                st.failures += 1
                st.log.append(f"{up.label}: rejected. {exc}.")
                continue
            info["received"] = len(records)
            self.records += records
            self.file_of.update({r.ref: info["id"] for r in records})
            st.processed += len(records)
            bad = sum(r.status != "VALID" for r in records)
            st.failures += bad
            st.log.append(f"{up.label}: {len(records)} records, {bad} not accepted.")
        if not self.records and any(f["status"] == "REJECTED" for f in self.files):
            raise readers.FileRejected("Every file was rejected")

    # 2 ---------------------------------------------------------------- MATCH
    def match(self, st: Stage):
        with session_scope() as s:
            known = s.scalars(select(t.VaultIdentity)).all()
            pending = set(s.scalars(select(t.Patient.id).where(t.Patient.review_pending)))
            existing = set(s.scalars(select(t.Patient.id)))
            counter = s.scalar(select(func.count()).select_from(t.VaultPatient))
            self.offsets = dict(s.execute(select(t.VaultPatient.patient_id, t.VaultPatient.date_offset_days)).all())
        index = MatchIndex([Known(k.patient_id, k.name_norm, k.dob, k.phone) for k in known])
        by_token = {k.token: k.patient_id for k in known}
        kind_order = {"fhir": 0, "csv": 1, "notes": 2}
        kinds = {f["id"]: f["kind"] for f in self.files}
        todo = [r for r in self.records if r.status == "VALID" and r.identity]
        todo.sort(key=lambda r: kind_order[kinds[self.file_of[r.ref]]])
        st.total = len(todo)
        outcomes = Counter()
        for rec in todo:
            i = rec.identity
            name = norm_name(i.name)
            token = security.keyed_hash("identity", name, i.dob, i.phone)
            pid = by_token.get(token)
            if pid is None:
                result = index.match(name, i.dob, i.phone)
                if result.classification == HIGH:
                    pid = result.patient_id
                    outcomes["linked"] += 1
                else:
                    counter += 1
                    pid = f"OVH-P-{counter:04d}"
                    review = result.classification == REVIEW
                    self.new_patients[pid] = {"age_band": "unknown", "sex": "unknown", "review_pending": review}
                    self.offsets[pid] = security.date_offset(token)
                    outcomes["review" if review else "new"] += 1
                    if review:
                        pending.add(pid)
                        self.candidates += [{"provisional_id": pid, "candidate_id": c["patient_id"],
                                             "evidence": c["evidence"], "reason": c["reason"]}
                                            for c in result.candidates]
                by_token[token] = pid
                self.identities.append({"token": token, "patient_id": pid, "name_norm": name,
                                        "dob": i.dob, "phone": i.phone})
                index.add(Known(pid, name, i.dob, i.phone))
            else:
                outcomes["same"] += 1
            rec.patient_id = pid
            rec.match_class = REVIEW if pid in pending else HIGH
            patient = self.new_patients.get(pid)
            if patient:
                if patient["age_band"] == "unknown" and i.dob:
                    patient["age_band"] = age_band(date.fromisoformat(i.dob))
                if patient["sex"] == "unknown":
                    patient["sex"] = i.sex
            st.processed += 1
            if st.processed % 250 == 0:
                st.save("RUNNING")
        st.failures = outcomes["review"]
        st.log.append(f"{outcomes['new']} new patients. {outcomes['same']} records had an identical normalised identity; "
                      f"{outcomes['linked']} spelling or missing-field variants were linked by rule.")
        st.log.append(f"{outcomes['review']} identities need human review; they were NOT merged.")
        if existing:
            st.log.append(f"Matched against {len(existing)} patients already stored.")

    def shift(self, iso: str | None, pid: str) -> str | None:
        return (date.fromisoformat(iso) + timedelta(days=self.offsets[pid])).isoformat() if iso else None

    # 3 ---------------------------------------------------------------- DE-IDENTIFY
    def deidentify(self, st: Stage):
        todo = [r for r in self.records if r.status == "VALID" and r.patient_id]
        st.total = len(todo)
        truth = evaluation.load_truth()
        notes = redactions = 0
        for rec in todo:
            d = rec.data
            if "iso_date" in d:
                d["shifted_date"] = self.shift(d["iso_date"], rec.patient_id)
            if rec.kind == "note":
                i = rec.identity
                spans = deid.detect(d["text"], [i.name], i.address)
                d["redacted"] = deid.redact(d["text"], spans)
                notes += 1
                redactions += len(spans)
                counts = evaluation.evaluate(d["text"], spans, truth)
                for kind, row in (counts or {}).items():
                    self.evaluations.append({"source_ref": rec.ref, "identifier_type": kind, **row})
            elif rec.kind == "observation":
                unit = str(d.get("unit", "")).strip()
                d["safe_unit"] = unit if len(unit) <= 16 and not any(c.isdigit() and len(unit) > 8 for c in unit) else "[REDACTED]"
                if mapping.alias_key(d["test"]) not in mapping.ALIASES:
                    test = d["test"][:120]
                    d["safe_test"] = deid.redact(test, deid.detect(test, [rec.identity.name], rec.identity.address))
                else:
                    d["safe_test"] = d["test"].strip()
            st.processed += 1
            if st.processed % 200 == 0 or rec.kind == "note" and notes % 10 == 0:
                st.save("RUNNING")
        st.log.append(f"Names, phones, addresses and record numbers dropped from {len(todo)} structured records.")
        st.log.append(f"{notes} notes scanned with Presidio + spaCy; {redactions} spans redacted.")
        st.log.append("Birth dates replaced by age bands; clinical dates shifted by one offset per patient.")

    # 4 ---------------------------------------------------------------- STANDARDISE
    def standardise(self, st: Stage):
        derived = []
        todo = [r for r in self.records if r.status == "VALID" and r.patient_id]
        st.total = len(todo)
        counts = Counter()
        for rec in todo:
            d = rec.data
            if rec.kind == "observation":
                d["std"] = mapping.standardise(d["test"], d["number"], d["safe_unit"], d.get("loinc"))
                counts[d["std"].conversion_status] += 1
            elif rec.kind == "condition":
                d["concept"] = mapping.map_condition(d["codes"], d["names"])
                if not d["concept"]:
                    rec.fail("Unmapped condition")
                    st.failures += 1
            elif rec.kind == "medication":
                d["med"] = mapping.map_medication(d["name"])
                if not d["med"]:
                    rec.fail("Unmapped medication")
                    st.failures += 1
            elif rec.kind == "note":
                for name in d["conditions"]:
                    concept = mapping.map_condition([], [name])
                    if concept:
                        derived.append((rec, "condition", {"concept": concept, "shifted_date": d.get("shifted_date")}))
                for status, names in (("active", d["current"]), ("completed", d["previous"])):
                    for name in names:
                        med = mapping.map_medication(name)
                        if med:
                            derived.append((rec, "medication", {"med": med, "status": status,
                                                                "shifted_date": d.get("shifted_date")}))
            st.processed += 1
        self.derived = derived
        flagged = counts["UNKNOWN_UNIT"] + counts["MISSING_UNIT"] + counts["UNMAPPED_TEST"]
        st.failures += flagged
        st.log.append(f"Observations: {counts['CONVERTED']} converted, {counts['PRESERVED']} already canonical.")
        st.log.append(f"{counts['UNMAPPED_TEST']} unmapped tests, {counts['UNKNOWN_UNIT']} unknown units, "
                      f"{counts['MISSING_UNIT']} missing units flagged; none were guessed.")
        st.log.append(f"{len(derived)} conditions and medications extracted from note assessment/medication lines.")

    # 5 ---------------------------------------------------------------- CONNECT
    def connect(self, st: Stage):
        with session_scope() as s:
            for f in self.files:
                s.add(t.SourceFile(id=f["id"], run_id=self.id, **{k: f[k] for k in ("label", "kind", "received", "status", "error")}))
                if f["status"] == "IMPORTED":
                    s.add(t.ImportFingerprint(sha256=f["sha256"], run_id=self.id))
            for pid, p in self.new_patients.items():
                s.add(t.Patient(id=pid, run_id=self.id, **p))
                s.add(t.VaultPatient(patient_id=pid, date_offset_days=self.offsets[pid]))
            s.add_all(t.VaultIdentity(**i) for i in self.identities)
            s.flush()
            self._known_values(s)
            s.add_all(t.MatchCandidate(run_id=self.id, **c) for c in self.candidates)

            def obs_key(pid, code, name, day, value):
                return pid, code or name, day, round(value, 2)

            obs_seen = {obs_key(o.patient_id, o.standard_code, o.original_test_name, o.observed_date,
                                o.converted_value if o.converted_value is not None else o.original_value)
                        for o in s.scalars(select(t.Observation))}
            cond_seen = set(s.execute(select(t.Condition.patient_id, t.Condition.concept)).all())
            med_seen = set(s.execute(select(t.Medication.patient_id, t.Medication.name, t.Medication.status)).all())
            items = [(r, r.kind, r.data) for r in self.records if r.status == "VALID" and r.patient_id] + self.derived
            st.total = len(items)
            for rec, kind, d in items:
                pid = rec.patient_id
                st.processed += 1
                if kind == "observation":
                    std = d["std"]
                    key = obs_key(pid, std.standard_code, d["safe_test"], d["shifted_date"],
                                  std.converted_value if std.converted_value is not None else d["number"])
                    if key in obs_seen:
                        rec.fail("Same result already recorded", "DUPLICATE")
                        st.failures += 1
                        continue
                    obs_seen.add(key)
                    s.add(t.Observation(patient_id=pid, original_test_name=d["safe_test"], original_value=d["number"],
                                        original_unit=d["safe_unit"], observed_date=d["shifted_date"],
                                        source_ref=rec.ref, run_id=self.id, **std.__dict__))
                elif kind == "condition" and (pid, d["concept"]) not in cond_seen:
                    cond_seen.add((pid, d["concept"]))
                    s.add(t.Condition(patient_id=pid, concept=d["concept"], recorded_date=d.get("shifted_date"),
                                      source_ref=rec.ref, run_id=self.id))
                elif kind == "medication" and (pid, d["med"], d["status"]) not in med_seen:
                    med_seen.add((pid, d["med"], d["status"]))
                    s.add(t.Medication(patient_id=pid, name=d["med"], status=d["status"],
                                       authored_date=d.get("shifted_date"), source_ref=rec.ref, run_id=self.id))
                elif kind == "note":
                    s.add(t.ClinicalNote(patient_id=pid, redacted_text=d["redacted"], source_ref=rec.ref, run_id=self.id))
            self.raw = quality.raw_counts(self.records)
            for r in self.records:
                s.add(t.SourceRecord(ref=r.ref, file_id=self.file_of[r.ref], kind=r.kind, status=r.status,
                                     reason=r.reason, match_class=r.match_class, patient_id=r.patient_id))
            s.add_all(t.DeidEvaluation(run_id=self.id, **e) for e in self.evaluations)
            run = s.get(t.ProcessingRun, self.id)
            run.summary = self.summary()
            nodes, edges = builder.rebuild(s)
            st.log.append(f"Graph now has {nodes} nodes and {edges} edges.")

    def _known_values(self, s):
        seen = set(s.execute(select(t.VaultKnownValue.category, t.VaultKnownValue.value)).all())
        for r in self.records:
            i = r.identity
            if not i or not r.patient_id:
                continue
            for category, value in (("PERSON", i.name.strip()), ("PHONE", i.phone), ("ADDRESS", i.address.strip()),
                                    ("RECORD_ID", i.mrn.strip()), ("ABHA_ID", i.abha.strip()), ("DOB", i.dob)):
                if value and (category, value) not in seen:
                    seen.add((category, value))
                    s.add(t.VaultKnownValue(category=category, value=value, patient_id=r.patient_id))

    def summary(self) -> dict:
        status = Counter(r.status for r in self.records)
        reasons = Counter(r.reason for r in self.records if r.reason)
        return {
            "files": [{k: f[k] for k in ("label", "kind", "received", "status", "error")} for f in self.files],
            "total_records": len(self.records), "valid_records": status["VALID"],
            "invalid_records": status["INVALID"], "duplicate_records": status["DUPLICATE"],
            "unsupported_records": status["UNSUPPORTED"],
            "parsing_errors": sum(f["status"] == "REJECTED" for f in self.files),
            "reasons": dict(sorted(reasons.items())), "new_patients": len(self.new_patients),
            "review_candidates": len(self.candidates), "raw_counts": self.raw,
        }

    # 6 ---------------------------------------------------------------- SCORE
    def score(self, st: Stage):
        with session_scope() as s:
            result = quality.compute(s)
            s.add(t.QualityResult(run_id=self.id, payload=result))
        st.total = st.processed = result["records_evaluated"]
        st.failures = result["records_excluded_from_dataset"]
        st.log.append(f"Quality score {result['before']['overall']} before, {result['after']['overall']} after.")


def execute(run_id: int, uploads: list[Upload]) -> str:
    run = Run(run_id, uploads)
    status, error = "SUCCESS", None
    steps = [run.read, run.match, run.deidentify, run.standardise, run.connect, run.score]
    try:
        for (name, _), step in zip(STAGES, steps):
            with Stage(run_id, name) as st:
                step(st)
    except Exception as exc:
        status = "FAILED"
        error = str(exc) if isinstance(exc, readers.FileRejected) else f"Pipeline failed ({type(exc).__name__})"
        log.error("run %s failed: %s", run_id, type(exc).__name__)  # never log source values
    with session_scope() as s:
        row = s.get(t.ProcessingRun, run_id)
        row.status, row.error, row.finished_at = status, error, t.now()
        if not row.summary and run.files:
            row.summary = {**run.summary(), "raw_counts": {}}
    return status


def start(trigger: str, uploads: list[Upload], background: bool = True) -> int:
    if not run_lock.acquire(blocking=False):
        raise PipelineBusy("An import is already running")
    try:
        run_id = create_run(trigger)
    except Exception:
        run_lock.release()
        raise

    def work():
        try:
            execute(run_id, uploads)
        finally:
            run_lock.release()

    if background:
        threading.Thread(target=work, daemon=True).start()
    else:
        work()
    return run_id
