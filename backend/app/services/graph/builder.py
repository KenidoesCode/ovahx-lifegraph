"""Stage 5 CONNECT: derive graph nodes and edges from the processed tables.

The graph is rebuilt from the tables each time, so it cannot drift from them. A node's
run_id is the run that first introduced it, which the UI uses to highlight new data.
There are deliberately no patient-to-gene or patient-to-pathway edges.
"""
from __future__ import annotations

from sqlalchemy import delete, select

from app.models import tables as t
from app.services.standardisation.mapping import CONDITIONS

REL_LABELS = {
    "HAS_CONDITION": "Has condition", "HAS_LAB_RESULT": "Has lab result",
    "RECEIVED_MEDICATION": "Received medication", "ENCODES": "Encodes",
    "ASSOCIATED_WITH": "Associated with", "PUBLISHED_RESEARCH_ASSOCIATION": "Published research association",
}


def rebuild(session) -> tuple[int, int]:
    session.flush()
    session.execute(delete(t.GraphEdge))
    session.execute(delete(t.GraphNode))
    nodes: dict[str, t.GraphNode] = {}
    edges: dict[str, t.GraphEdge] = {}

    def node(nid, ntype, label, props, run_id=0):
        if nid in nodes:
            nodes[nid].run_id = min(nodes[nid].run_id, run_id)
        else:
            nodes[nid] = t.GraphNode(id=nid, type=ntype, label=label, props=props, run_id=run_id)

    def edge(src, rel, dst, explanation, source_ref=None, run_id=0, **extra):
        eid = f"{src}|{rel}|{dst}"
        if eid not in edges:
            edges[eid] = t.GraphEdge(id=eid, source=src, target=dst, type=rel, run_id=run_id,
                                     props={"explanation": explanation, "source_refs": [], **extra})
        if source_ref:
            props = edges[eid].props
            edges[eid].props = {**props, "source_refs": [*props["source_refs"], source_ref]}

    for code, spec in CONDITIONS.items():
        node(f"condition:{code}", "condition", spec["name"], {"description": "Condition concept shared by all patient records."}, 10**9)

    for p in session.scalars(select(t.Patient).order_by(t.Patient.id)):
        node(f"patient:{p.id}", "patient", p.id,
             {"description": "Pseudonymised synthetic patient.", "age_band": p.age_band, "sex": p.sex,
              "review_pending": p.review_pending}, p.run_id)
    for c in session.scalars(select(t.Condition).order_by(t.Condition.id)):
        cid = f"condition:{c.concept}"
        node(cid, "condition", CONDITIONS[c.concept]["name"], {}, c.run_id)
        edge(f"patient:{c.patient_id}", "HAS_CONDITION", cid,
             f"A source record lists {CONDITIONS[c.concept]['name']} for {c.patient_id}.", c.source_ref, c.run_id)
    for o in session.scalars(select(t.Observation).order_by(t.Observation.id)):
        oid = f"lab:OBS-{o.id:06d}"
        name = o.standard_name or o.original_test_name
        value = o.converted_value if o.converted_value is not None else o.original_value
        unit = o.canonical_unit or o.original_unit or "(no unit)"
        node(oid, "lab", f"{name} {value:g} {unit}",
             {"description": "Laboratory observation. Date is shifted per patient.", "test": name,
              "loinc": o.standard_code, "date": o.observed_date, "value": o.converted_value, "unit": o.canonical_unit,
              "original_test_name": o.original_test_name, "original_value": o.original_value,
              "original_unit": o.original_unit, "conversion_status": o.conversion_status,
              "source_ref": o.source_ref}, o.run_id)
        edge(f"patient:{o.patient_id}", "HAS_LAB_RESULT", oid,
             f"{o.patient_id} has this measurement in source record {o.source_ref}.", o.source_ref, o.run_id)
    for m in session.scalars(select(t.Medication).order_by(t.Medication.id)):
        mid = f"medication:{m.name}"
        node(mid, "medication", m.name, {"description": "Medication concept shared by all patient records."}, m.run_id)
        edge(f"patient:{m.patient_id}", "RECEIVED_MEDICATION", mid,
             f"A medication record for {m.name} exists for {m.patient_id}. This does not show current use.",
             m.source_ref, m.run_id)
        eid = f"patient:{m.patient_id}|RECEIVED_MEDICATION|{mid}"
        statuses = sorted({*edges[eid].props.get("statuses", []), m.status})
        edges[eid].props = {**edges[eid].props, "statuses": statuses}

    for e in session.scalars(select(t.BiologicalEntity).order_by(t.BiologicalEntity.entity_id)):
        node(e.entity_id, e.entity_type, e.preferred_name,
             {"description": e.description, "source_database": e.source_database,
              "source_record_id": e.source_record_id, "source_version": e.source_version, "licence": e.licence,
              "retrieval_date": e.retrieval_date, "source_url": e.source_url,
              "verification_status": e.verification_status})
    for r in session.scalars(select(t.BiologicalRelationship).order_by(t.BiologicalRelationship.id)):
        edge(r.source_id, r.rel_type, r.target_id,
             "Population-level reference association. It says nothing about any individual patient.",
             source_database=r.source_database, source_record_id=r.source_record_id, evidence=r.evidence,
             verification_status=r.verification_status)

    for n in nodes.values():
        if n.run_id == 10**9:
            n.run_id = 0
    session.add_all(nodes.values())
    session.flush()
    session.add_all(edges.values())
    return len(nodes), len(edges)
