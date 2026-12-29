"""All tables. Names starting with vault_ hold identifying data and are never serialised by any API."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- protected linkage layer
class VaultIdentity(Base):
    """One distinct (name, dob, phone) identity seen in any source, mapped to a pseudonym."""
    __tablename__ = "vault_identities"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)  # HMAC of the identity triple
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    name_norm: Mapped[str] = mapped_column(String(200), index=True)
    dob: Mapped[str] = mapped_column(String(10), index=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)


class VaultPatient(Base):
    __tablename__ = "vault_patients"
    patient_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    date_offset_days: Mapped[int] = mapped_column(Integer)


class VaultKnownValue(Base):
    """Original identifier strings seen in structured fields; used only by the export privacy scanner."""
    __tablename__ = "vault_known_values"
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(300))
    patient_id: Mapped[str] = mapped_column(String(16))
    __table_args__ = (UniqueConstraint("category", "value"),)


# ---------------------------------------------------------------- de-identified application layer
class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    age_band: Mapped[str] = mapped_column(String(10))
    sex: Mapped[str] = mapped_column(String(10), default="unknown")
    review_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    run_id: Mapped[int] = mapped_column(Integer)


class SourceFile(Base):
    __tablename__ = "source_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))
    run_id: Mapped[int] = mapped_column(ForeignKey("processing_runs.id"))
    received: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(String(200))


class ImportFingerprint(Base):
    __tablename__ = "import_fingerprints"
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(String(30), default=now)


class SourceRecord(Base):
    """Row-level processing status. `ref` is a non-identifying file:position reference."""
    __tablename__ = "source_records"
    ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    file_id: Mapped[int] = mapped_column(ForeignKey("source_files.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(12), index=True)  # VALID INVALID DUPLICATE UNSUPPORTED
    reason: Mapped[str | None] = mapped_column(String(200))
    match_class: Mapped[str | None] = mapped_column(String(20))
    patient_id: Mapped[str | None] = mapped_column(String(16), index=True)


class Condition(Base):
    __tablename__ = "conditions"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    concept: Mapped[str] = mapped_column(String(16), index=True)
    recorded_date: Mapped[str | None] = mapped_column(String(10))
    source_ref: Mapped[str] = mapped_column(String(32))
    run_id: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("patient_id", "concept"),)


class Observation(Base):
    __tablename__ = "observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    original_test_name: Mapped[str] = mapped_column(String(120))
    original_value: Mapped[float] = mapped_column(Float)
    original_unit: Mapped[str] = mapped_column(String(20))
    standard_name: Mapped[str | None] = mapped_column(String(60))
    standard_code: Mapped[str | None] = mapped_column(String(12), index=True)
    converted_value: Mapped[float | None] = mapped_column(Float)
    canonical_unit: Mapped[str | None] = mapped_column(String(12))
    conversion_status: Mapped[str] = mapped_column(String(20))
    mapping_confidence: Mapped[str] = mapped_column(String(10))
    observed_date: Mapped[str] = mapped_column(String(10))  # date-shifted
    source_ref: Mapped[str] = mapped_column(String(32))
    run_id: Mapped[int] = mapped_column(Integer)


class Medication(Base):
    __tablename__ = "medications"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    name: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(12))  # active completed unknown
    authored_date: Mapped[str | None] = mapped_column(String(10))
    source_ref: Mapped[str] = mapped_column(String(32))
    run_id: Mapped[int] = mapped_column(Integer)


class ClinicalNote(Base):
    """Only the redacted text is ever stored."""
    __tablename__ = "clinical_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    redacted_text: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str] = mapped_column(String(32))
    run_id: Mapped[int] = mapped_column(Integer)


class BiologicalEntity(Base):
    __tablename__ = "biological_entities"
    entity_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(10))
    preferred_name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    source_database: Mapped[str] = mapped_column(String(60))
    source_record_id: Mapped[str | None] = mapped_column(String(40))
    source_version: Mapped[str | None] = mapped_column(String(80))
    licence: Mapped[str | None] = mapped_column(String(120))
    retrieval_date: Mapped[str | None] = mapped_column(String(10))
    source_url: Mapped[str | None] = mapped_column(String(300))
    verification_status: Mapped[str] = mapped_column(String(40))


class BiologicalRelationship(Base):
    __tablename__ = "biological_relationships"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(String(60), index=True)
    target_id: Mapped[str] = mapped_column(String(60), index=True)
    rel_type: Mapped[str] = mapped_column(String(40))
    source_database: Mapped[str] = mapped_column(String(60))
    source_record_id: Mapped[str | None] = mapped_column(String(40))
    evidence: Mapped[str | None] = mapped_column(String(300))
    verification_status: Mapped[str] = mapped_column(String(40))
    __table_args__ = (UniqueConstraint("source_id", "target_id", "rel_type"),)


class GraphNode(Base):
    __tablename__ = "graph_nodes"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    type: Mapped[str] = mapped_column(String(12), index=True)
    label: Mapped[str] = mapped_column(String(160))
    props: Mapped[dict] = mapped_column(JSON)
    run_id: Mapped[int] = mapped_column(Integer, default=0)


class GraphEdge(Base):
    __tablename__ = "graph_edges"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    source: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id"), index=True)
    target: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    props: Mapped[dict] = mapped_column(JSON)
    run_id: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (Index("ix_edge_unique", "source", "target", "type", unique=True),)


class MatchCandidate(Base):
    __tablename__ = "match_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    provisional_id: Mapped[str] = mapped_column(String(16))
    candidate_id: Mapped[str] = mapped_column(String(16))
    evidence: Mapped[dict] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")  # PENDING LINKED SEPARATE CLOSED
    run_id: Mapped[int] = mapped_column(Integer)


class MatchDecision(Base):
    __tablename__ = "match_decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("match_candidates.id"))
    decision: Mapped[str] = mapped_column(String(10))
    decided_at: Mapped[str] = mapped_column(String(30), default=now)


class ProcessingRun(Base):
    __tablename__ = "processing_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))  # RUNNING SUCCESS FAILED
    started_at: Mapped[str] = mapped_column(String(30), default=now)
    finished_at: Mapped[str | None] = mapped_column(String(30))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(String(200))


class StageExecution(Base):
    __tablename__ = "stage_executions"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("processing_runs.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")
    processed: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float | None] = mapped_column(Float)
    log: Mapped[list] = mapped_column(JSON, default=list)


class QualityResult(Base):
    __tablename__ = "quality_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class DeidEvaluation(Base):
    """Per-note counts by identifier type. Holds no identifier values."""
    __tablename__ = "deid_evaluations"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    source_ref: Mapped[str] = mapped_column(String(32))
    identifier_type: Mapped[str] = mapped_column(String(20))
    planted: Mapped[int] = mapped_column(Integer, default=0)
    detected: Mapped[int] = mapped_column(Integer, default=0)
    false_positives: Mapped[int] = mapped_column(Integer, default=0)


class ExportHistory(Base):
    __tablename__ = "export_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    format: Mapped[str] = mapped_column(String(6))
    filters: Mapped[dict] = mapped_column(JSON)
    counts: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10))  # GENERATED BLOCKED
    created_at: Mapped[str] = mapped_column(String(30), default=now)
