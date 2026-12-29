from sqlalchemy import select

from app.database import session_scope
from app.models import tables as t


def test_node_and_edge_types(loaded):
    with session_scope() as s:
        nodes = {n.id: n.type for n in s.scalars(select(t.GraphNode))}
        edges = s.scalars(select(t.GraphEdge)).all()
    assert set(nodes.values()) == {"patient", "condition", "lab", "medication", "gene", "protein", "pathway"}
    shapes = {(nodes[e.source], e.type, nodes[e.target]) for e in edges}
    assert shapes == {
        ("patient", "HAS_CONDITION", "condition"), ("patient", "HAS_LAB_RESULT", "lab"),
        ("patient", "RECEIVED_MEDICATION", "medication"), ("gene", "ENCODES", "protein"),
        ("gene", "ASSOCIATED_WITH", "pathway"), ("pathway", "ASSOCIATED_WITH", "condition"),
        ("gene", "PUBLISHED_RESEARCH_ASSOCIATION", "condition")}
    assert len({(e.source, e.target, e.type) for e in edges}) == len(edges)
    for e in edges:
        if nodes[e.source] == "patient":
            assert e.props["source_refs"], e.id


def test_reference_records_never_carry_unsourced_identifiers(loaded):
    with session_scope() as s:
        for e in s.scalars(select(t.BiologicalEntity)):
            if e.verification_status.startswith("ILLUSTRATIVE"):
                assert not any((e.source_record_id, e.source_version, e.licence, e.source_url, e.retrieval_date))
            else:
                assert e.source_record_id and e.source_url and e.retrieval_date


def test_graph_api(loaded, client):
    assert client.get("/api/graph").json()["nodes"] == []
    hit = client.get("/api/graph/search", params={"q": "Hypertension", "type": "condition"}).json()[0]
    view = client.get(f"/api/graph/node/{hit['id']}/neighbours?limit=10").json()
    assert len(view["nodes"]) == 11 and view["truncated"] > 0 and view["edges"]
    assert client.get("/api/graph/node/gene:INS").json()["related_total"] >= 3
    assert client.get("/api/graph/node/nope").status_code == 404
