"""Human decisions on ambiguous matches. Nothing here runs without an explicit request."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select, update

from app.models import tables as t
from app.services.graph import builder
from app.services.scoring import quality


class ReviewError(ValueError):
    pass


def decide(session, candidate_id: int, decision: str) -> None:
    cand = session.get(t.MatchCandidate, candidate_id)
    if cand is None or cand.status != "PENDING":
        raise ReviewError("This review item does not exist or was already decided")
    session.add(t.MatchDecision(candidate_id=cand.id, decision=decision))
    src, dst = cand.provisional_id, cand.candidate_id
    if decision == "LINK":
        if session.get(t.Patient, dst) is None:
            raise ReviewError("The candidate patient no longer exists")
        cand.status = "LINKED"
        _merge(session, src, dst)
    else:
        cand.status = "SEPARATE"
        session.flush()
        if not session.scalar(select(t.MatchCandidate.id).where(
                t.MatchCandidate.provisional_id == src, t.MatchCandidate.status == "PENDING")):
            session.get(t.Patient, src).review_pending = False
    session.flush()
    builder.rebuild(session)
    run_id = session.scalar(select(t.ProcessingRun.id).where(t.ProcessingRun.status == "SUCCESS")
                            .order_by(t.ProcessingRun.id.desc()))
    session.add(t.QualityResult(run_id=run_id or 0, payload=quality.compute(session)))


def _merge(session, src: str, dst: str) -> None:
    delta = timedelta(days=session.get(t.VaultPatient, dst).date_offset_days
                      - session.get(t.VaultPatient, src).date_offset_days)
    move = lambda d: (date.fromisoformat(d) + delta).isoformat() if d else None

    keys = {(o.standard_code or o.original_test_name, o.observed_date, o.converted_value)
            for o in session.scalars(select(t.Observation).where(t.Observation.patient_id == dst))}
    for o in session.scalars(select(t.Observation).where(t.Observation.patient_id == src)).all():
        o.patient_id, o.observed_date = dst, move(o.observed_date)
        if (o.standard_code or o.original_test_name, o.observed_date, o.converted_value) in keys:
            session.delete(o)
    have = set(session.scalars(select(t.Condition.concept).where(t.Condition.patient_id == dst)))
    for c in session.scalars(select(t.Condition).where(t.Condition.patient_id == src)).all():
        if c.concept in have:
            session.delete(c)
        else:
            c.patient_id, c.recorded_date = dst, move(c.recorded_date)
    for m in session.scalars(select(t.Medication).where(t.Medication.patient_id == src)).all():
        m.patient_id, m.authored_date = dst, move(m.authored_date)
    for model in (t.ClinicalNote, t.SourceRecord, t.VaultIdentity, t.VaultKnownValue):
        session.execute(update(model).where(model.patient_id == src).values(patient_id=dst))
    # Other open questions about the merged record are moot; questions pointing at it now point at dst.
    session.execute(update(t.MatchCandidate).where(t.MatchCandidate.provisional_id == src,
                                                   t.MatchCandidate.status == "PENDING").values(status="CLOSED"))
    session.execute(update(t.MatchCandidate).where(t.MatchCandidate.candidate_id == src,
                                                   t.MatchCandidate.status == "PENDING").values(candidate_id=dst))
    session.flush()
    session.delete(session.get(t.Patient, src))
