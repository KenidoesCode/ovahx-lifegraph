from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, or_, select

from app import config
from app.database import session_scope
from app.models import tables as t
from app.schemas import api as s
from app.services import pipeline, reset, review
from app.services.deidentification import evaluation
from app.services.export import exporter
from app.services.graph.builder import REL_LABELS
from app.services.ingestion import readers
from app.services.query_engine import engine as queries
from app.services.query_engine import parser

router = APIRouter(prefix="/api")


def fail(code: int, message: str):
    raise HTTPException(code, message)


@router.get("/health", response_model=s.Health)
def health():
    return s.Health(status="ok")


# ------------------------------------------------------------------ ingestion
def start_run(trigger, uploads):
    try:
        return s.RunStarted(run_id=pipeline.start(trigger, uploads))
    except pipeline.PipelineBusy as exc:
        fail(409, str(exc))


@router.post("/ingest/sample", response_model=s.RunStarted, status_code=202)
def ingest_sample(body: s.SampleRequest):
    if body.dataset == "sample":
        paths = [config.GENERATED / f for f in config.SAMPLE_FILES]
    else:
        paths = [config.SAMPLES / config.DEMO_UPLOAD]
    if not all(p.exists() for p in paths):
        fail(503, "Synthetic files are missing: run `make reset`")
    uploads = [pipeline.Upload(p.name, readers.SUPPORTED_EXTENSIONS[p.suffix], p.read_bytes()) for p in paths]
    return start_run(body.dataset, uploads)


@router.post("/ingest/upload", response_model=s.RunStarted, status_code=202)
def ingest_upload(files: list[UploadFile] = File(...)):
    if len(files) > config.MAX_UPLOAD_FILES:
        fail(413, f"Upload at most {config.MAX_UPLOAD_FILES} files at once")
    uploads, problems = [], []
    bundled = {*config.SAMPLE_FILES, config.DEMO_UPLOAD}
    for n, f in enumerate(files, 1):
        # Only the extension of the client's filename is trusted; names may carry identifiers or paths.
        name = PurePosixPath((f.filename or "").replace("\\", "/")).name
        ext = Path(name).suffix.lower()
        label = name if name in bundled else f"upload-{n}{ext if ext in readers.SUPPORTED_EXTENSIONS else ''}"
        kind = readers.SUPPORTED_EXTENSIONS.get(ext)
        if not kind:
            problems.append(f"File {n}: unsupported format. Use .csv, .json (FHIR R4 Bundle) or .txt (clinical notes).")
            continue
        if (f.content_type or "").split(";")[0] not in readers.ALLOWED_MIME[kind]:
            problems.append(f"File {n}: content type does not match its extension.")
            continue
        content = f.file.read(config.MAX_UPLOAD_BYTES + 1)
        if len(content) > config.MAX_UPLOAD_BYTES:
            problems.append(f"File {n}: larger than the {config.MAX_UPLOAD_BYTES // 1024 // 1024} MB limit.")
            continue
        try:
            readers.read_file(kind, content, "check")
        except readers.FileRejected as exc:
            problems.append(f"File {n}: {exc}.")
            continue
        uploads.append(pipeline.Upload(label, kind, content))
    if problems:
        fail(422, " ".join(problems) + " Nothing was imported.")
    return start_run("upload", uploads)


def run_view(session, run: t.ProcessingRun) -> s.RunView:
    descriptions = dict(pipeline.STAGES)
    stages = [s.Stage(name=x.name, description=descriptions[x.name], status=x.status, processed=x.processed,
                      total=x.total, failures=x.failures, duration_ms=x.duration_ms, log=x.log)
              for x in session.scalars(select(t.StageExecution).where(t.StageExecution.run_id == run.id)
                                       .order_by(t.StageExecution.position))]
    summary = {k: v for k, v in (run.summary or {}).items() if k != "raw_counts"}
    return s.RunView(id=run.id, trigger=run.trigger, status=run.status, started_at=run.started_at,
                     finished_at=run.finished_at, error=run.error, summary=summary, stages=stages)


@router.get("/ingest/runs", response_model=list[s.RunView])
def runs(limit: int = Query(20, ge=1, le=100)):
    with session_scope() as db:
        return [run_view(db, r) for r in db.scalars(select(t.ProcessingRun).order_by(t.ProcessingRun.id.desc()).limit(limit))]


@router.get("/ingest/runs/{run_id}", response_model=s.RunView)
def get_run(run_id: int):
    with session_scope() as db:
        run = db.get(t.ProcessingRun, run_id) or fail(404, "Run not found")
        return run_view(db, run)


@router.get("/ingest/runs/{run_id}/stages", response_model=list[s.Stage])
def get_stages(run_id: int):
    return get_run(run_id).stages


@router.get("/ingest/preview")
def preview(n: int = Query(1, ge=1, le=1000)):
    """The one place original text is served: a bundled synthetic sample note, for the ingest demonstration."""
    with session_scope() as db:
        source = db.scalar(select(t.SourceFile).where(t.SourceFile.label == "clinical_notes.txt",
                                                      t.SourceFile.status == "IMPORTED"))
        path = config.GENERATED / "clinical_notes.txt"
        if source is None or not path.exists():
            fail(404, "Load the sample dataset to compare a record before and after")
        notes = readers.split_notes(path.read_text(encoding="utf-8"))
        ref = f"F{source.id:03d}:N{n}"
        note = db.scalar(select(t.ClinicalNote).where(t.ClinicalNote.source_ref == ref))
        if n > len(notes) or note is None:
            fail(404, "No such sample note")
        evals = db.scalars(select(t.DeidEvaluation).where(t.DeidEvaluation.source_ref == ref)).all()
        return {"index": n, "total": len(notes), "source_ref": ref, "patient_id": note.patient_id,
                "original": notes[n - 1], "processed": note.redacted_text,
                "planted": sum(e.planted for e in evals), "detected": sum(e.detected for e in evals),
                "false_positives": sum(e.false_positives for e in evals)}


# ------------------------------------------------------------------ data and quality
def deid_summary(db) -> dict:
    by_type: dict[str, list[int]] = {}
    for e in db.scalars(select(t.DeidEvaluation)):
        row = by_type.setdefault(e.identifier_type, [0, 0, 0])
        row[0] += e.planted
        row[1] += e.detected
        row[2] += e.false_positives
    total = [sum(v[i] for v in by_type.values()) for i in range(3)] if by_type else [0, 0, 0]
    return {"overall": evaluation.ratios(*total),
            "by_type": {k: evaluation.ratios(*v) for k, v in sorted(by_type.items())},
            "notes_evaluated": db.scalar(select(func.count(func.distinct(t.DeidEvaluation.source_ref))))}


def latest_quality(db):
    row = db.scalar(select(t.QualityResult).order_by(t.QualityResult.id.desc()))
    return row.payload if row else None


@router.get("/dashboard/summary", response_model=s.Summary)
def dashboard():
    with session_scope() as db:
        count = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(*w))
        counts = {"patients": count(t.Patient), "conditions": count(t.Condition), "observations": count(t.Observation),
                  "medications": count(t.Medication), "notes": count(t.ClinicalNote),
                  "imported_records": count(t.SourceRecord), "graph_nodes": count(t.GraphNode),
                  "graph_edges": count(t.GraphEdge)}
        return s.Summary(loaded=counts["patients"] > 0, counts=counts, quality=latest_quality(db),
                         deidentification=deid_summary(db),
                         pending_reviews=count(t.MatchCandidate, t.MatchCandidate.status == "PENDING"),
                         latest_run=db.scalar(select(func.max(t.ProcessingRun.id))),
                         running=pipeline.run_lock.locked())


@router.get("/data/summary", response_model=s.Summary)
def data_summary():
    return dashboard()


@router.get("/data/patients")
def patients(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    with session_scope() as db:
        rows = db.scalars(select(t.Patient).order_by(t.Patient.id).offset(offset).limit(limit))
        return {"total": db.scalar(select(func.count()).select_from(t.Patient)),
                "items": [{"patient_id": p.id, "age_band": p.age_band, "sex": p.sex,
                           "review_pending": p.review_pending} for p in rows]}


@router.get("/data/patients/{patient_id}")
def patient(patient_id: str):
    with session_scope() as db:
        p = db.get(t.Patient, patient_id) or fail(404, "Patient not found")
        built = exporter.build(db, {"include_notes": False})
        return {"patient_id": p.id, "age_band": p.age_band, "sex": p.sex, "review_pending": p.review_pending,
                **{k: [r for r in v if r["patient_id"] == p.id] for k, v in built["tables"].items() if k != "patients"}}


@router.get("/quality/summary")
def quality_summary():
    with session_scope() as db:
        return latest_quality(db) or fail(404, "No data has been processed yet")


@router.get("/quality/deidentification")
def quality_deid():
    with session_scope() as db:
        return deid_summary(db)


# ------------------------------------------------------------------ match review
@router.get("/review")
def review_queue():
    with session_scope() as db:
        def card(pid):
            p = db.get(t.Patient, pid)
            if p is None:
                return {"patient_id": pid}
            n = lambda m: db.scalar(select(func.count()).select_from(m).where(m.patient_id == pid))
            refs = db.scalars(select(t.SourceRecord.ref).where(t.SourceRecord.patient_id == pid).limit(4)).all()
            return {"patient_id": pid, "age_band": p.age_band, "sex": p.sex, "observations": n(t.Observation),
                    "conditions": n(t.Condition), "medications": n(t.Medication), "source_refs": refs}

        rows = db.scalars(select(t.MatchCandidate).order_by(t.MatchCandidate.id))
        return [{"id": c.id, "status": c.status, "classification": "REVIEW REQUIRED", "reason": c.reason,
                 "evidence": c.evidence, "incoming": card(c.provisional_id), "candidate": card(c.candidate_id)}
                for c in rows]


@router.post("/review/{candidate_id}")
def review_decide(candidate_id: int, body: s.DecisionRequest):
    if not pipeline.run_lock.acquire(blocking=False):
        fail(409, "An import is running; try again when it finishes")
    try:
        with session_scope() as db:
            review.decide(db, candidate_id, body.decision)
    except review.ReviewError as exc:
        fail(409, str(exc))
    finally:
        pipeline.run_lock.release()
    return {"ok": True}


# ------------------------------------------------------------------ graph
def node_view(n: t.GraphNode, newest: int) -> s.NodeView:
    return s.NodeView(id=n.id, type=n.type, label=n.label, props=n.props, is_new=newest > 1 and n.run_id == newest)


def newest_run(db) -> int:
    # "New" means introduced by the latest import that added data, and only after the first one.
    ids = sorted(set(db.scalars(select(t.Patient.run_id))))
    return ids[-1] if len(ids) > 1 else 0


def subgraph(db, ids: list[str], truncated: int = 0) -> s.GraphView:
    newest = newest_run(db)
    nodes = db.scalars(select(t.GraphNode).where(t.GraphNode.id.in_(ids))).all()
    edges = db.scalars(select(t.GraphEdge).where(t.GraphEdge.source.in_(ids), t.GraphEdge.target.in_(ids))).all()
    return s.GraphView(
        nodes=[node_view(n, newest) for n in nodes],
        edges=[s.EdgeView(id=e.id, source=e.source, target=e.target, type=e.type, label=REL_LABELS[e.type],
                          props=e.props, is_new=newest > 1 and e.run_id == newest) for e in edges],
        truncated=truncated)


ORDER = {"condition": 0, "protein": 1, "pathway": 2, "gene": 3, "medication": 4, "lab": 5, "patient": 6}


def neighbour_ids(db, node_id: str) -> list[str]:
    pairs = db.execute(select(t.GraphEdge.source, t.GraphEdge.target).where(
        or_(t.GraphEdge.source == node_id, t.GraphEdge.target == node_id))).all()
    ids = {b if a == node_id else a for a, b in pairs}
    return sorted(ids, key=lambda i: (ORDER[{"patient": "patient", "condition": "condition", "lab": "lab",
                                             "medication": "medication", "gene": "gene", "protein": "protein",
                                             "pathway": "pathway"}[i.split(":")[0]]], i))


def require_node(db, node_id: str) -> t.GraphNode:
    return db.get(t.GraphNode, node_id) or fail(404, "Node not found")


@router.get("/graph", response_model=s.GraphView)
def graph(focus: list[str] = Query(default=[], max_length=60), expand: bool = True,
          limit: int = Query(30, ge=1, le=100)):
    """Returns only what is asked for; with no focus the graph is empty by design."""
    with session_scope() as db:
        ids, truncated = list(focus), 0
        if expand:
            for f in focus:
                around = neighbour_ids(db, f)
                ids += around[:limit]
                truncated += max(0, len(around) - limit)
        return subgraph(db, list(dict.fromkeys(ids)), truncated)


@router.get("/graph/new", response_model=s.GraphView)
def graph_new(limit: int = Query(8, ge=1, le=30)):
    """Patients introduced by the latest import, with their neighbours."""
    with session_scope() as db:
        newest = newest_run(db)
        fresh = db.scalars(select(t.Patient.id).where(t.Patient.run_id == newest).order_by(t.Patient.id)).all() if newest else []
        ids = [f"patient:{p}" for p in fresh[:limit]]
        for f in list(ids):
            ids += neighbour_ids(db, f)
        return subgraph(db, list(dict.fromkeys(ids)), max(0, len(fresh) - limit))


@router.get("/graph/search", response_model=list[s.NodeView])
def search(q: str = Query("", max_length=80), type: str | None = Query(None, max_length=12),
           limit: int = Query(12, ge=1, le=50)):
    with session_scope() as db:
        stmt = select(t.GraphNode)
        if q.strip():
            like = f"%{q.strip().replace('%', '').replace('_', '')}%"
            stmt = stmt.where(or_(t.GraphNode.label.ilike(like), t.GraphNode.id.ilike(like)))
        if type:
            stmt = stmt.where(t.GraphNode.type == type)
        newest = newest_run(db)
        return [node_view(n, newest) for n in db.scalars(stmt.order_by(t.GraphNode.type != "condition", t.GraphNode.id).limit(limit))]


@router.get("/graph/node/{node_id:path}/neighbours", response_model=s.GraphView)
def neighbours(node_id: str, limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
    with session_scope() as db:
        require_node(db, node_id)
        around = neighbour_ids(db, node_id)
        page = around[offset:offset + limit]
        return subgraph(db, [node_id, *page], max(0, len(around) - offset - len(page)))


@router.get("/graph/node/{node_id:path}", response_model=s.NodeDetail)
def node_detail(node_id: str):
    with session_scope() as db:
        node = require_node(db, node_id)
        edges = db.scalars(select(t.GraphEdge).where(
            or_(t.GraphEdge.source == node_id, t.GraphEdge.target == node_id)).order_by(t.GraphEdge.id)).all()
        others = [e.target if e.source == node_id else e.source for e in edges[:40]]
        labels = dict(db.execute(select(t.GraphNode.id, t.GraphNode.label).where(t.GraphNode.id.in_(others))).all())
        related = [{"id": o, "label": labels.get(o, o), "relationship": REL_LABELS[e.type],
                    "explanation": e.props.get("explanation"), "verification_status": e.props.get("verification_status")}
                   for e, o in zip(edges, others)]
        refs = sorted({r for e in edges for r in e.props.get("source_refs", [])})
        if node.type == "lab":
            refs = [node.props["source_ref"]]
        return s.NodeDetail(node=node_view(node, newest_run(db)), related=related, related_total=len(edges),
                            source_refs=refs[:40])


# ------------------------------------------------------------------ queries
@router.get("/query/templates")
def templates():
    return queries.TEMPLATES


@router.post("/query/execute")
def run_query(body: s.QueryRequest):
    args = {"family": body.family, "medication": body.medication, "condition": body.condition}
    if body.text is not None:
        args = parser.parse(body.text) or fail(422, parser.UNSUPPORTED)
    with session_scope() as db:
        if not db.scalar(select(func.count()).select_from(t.Patient)) and args.get("family") != "biology":
            fail(409, "No patient data yet. Load a dataset on the Ingest screen first.")
        try:
            return queries.execute(db, args.get("family"), args.get("medication"), args.get("condition"))
        except queries.QueryError as exc:
            fail(422, str(exc))


# ------------------------------------------------------------------ export
def build_export(db, body: s.ExportRequest) -> dict:
    if not db.scalar(select(func.count()).select_from(t.Patient)):
        fail(409, "No patient data yet. Load a dataset on the Ingest screen first.")
    return exporter.build(db, body.model_dump())


@router.post("/export/preview", response_model=s.ExportPreview)
def export_preview(body: s.ExportRequest):
    with session_scope() as db:
        b = build_export(db, body)
        # Rows that failed the scan are withheld from the preview.
        bad = {(f["table"], f["row"]) for f in b["findings"]}
        sample = {name: [r for i, r in enumerate(rows, 1) if (name, i) not in bad][:5]
                  for name, rows in b["tables"].items()}
        return s.ExportPreview(metadata=b["metadata"], data_dictionary=b["data_dictionary"], sample=sample,
                               findings=b["findings"], blocked=bool(b["findings"]))


def deliver(body: s.ExportRequest, fmt: str, media: str, filename: str, render):
    with session_scope() as db:
        b = build_export(db, body)
        blocked = bool(b["findings"])
        db.add(t.ExportHistory(format=fmt, filters=b["metadata"]["filters"], counts=b["metadata"]["record_counts"],
                               status="BLOCKED" if blocked else "GENERATED"))
    if blocked:
        return Response(json.dumps({"detail": "Export blocked: identifiers were found in the output.",
                                    "findings": b["findings"]}), 422, media_type="application/json")
    return Response(render(b), media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/export/csv")
def export_csv(body: s.ExportRequest):
    return deliver(body, "csv", "application/zip", "lifegraph-synthetic-export.zip", exporter.to_csv_zip)


@router.post("/export/json")
def export_json(body: s.ExportRequest):
    return deliver(body, "json", "application/json", "lifegraph-synthetic-export.json", exporter.to_json)


@router.post("/export/dictionary")
def export_dictionary():
    fields = list(exporter.DICTIONARY[0])
    return Response(exporter.csv_text(exporter.DICTIONARY, fields), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="lifegraph-data-dictionary.csv"'})


@router.get("/export/history")
def export_history():
    with session_scope() as db:
        return [{"id": e.id, "format": e.format, "filters": e.filters, "counts": e.counts, "status": e.status,
                 "created_at": e.created_at}
                for e in db.scalars(select(t.ExportHistory).order_by(t.ExportHistory.id.desc()).limit(20))]


@router.post("/system/reset")
def system_reset(body: s.ResetRequest):
    if not pipeline.run_lock.acquire(blocking=False):
        fail(409, "An import is running; try again when it finishes")
    try:
        reset.reset_database()
    finally:
        pipeline.run_lock.release()
    return {"ok": True}
