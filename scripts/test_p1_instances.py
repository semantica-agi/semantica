"""P1 instances smoke test: CRUD + subgraph + provenance on the demo graph.

Run:  python scripts/test_p1_instances.py
"""
import os
import shutil
import sys
import tempfile

os.environ["SEMANTICA_ALLOW_ANONYMOUS"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402

SRC = os.path.join(os.path.dirname(__file__), "..", "explorer_e2e_test_graph.json")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p1inst_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # 0) 三层贯通:先在类型层发布 Lot / PatrolEvent / HAS_EVENT,
        #    实例层才能创建它们——publish 会把 owl:Class / owl:ObjectProperty
        #    节点写进图(instances 路由据此校验类型)。
        ns = "https://p1test.example.org/onto/"
        r = client.post("/api/ontology/create",
                        json={"mode": "scratch", "namespace": ns, "name": "P1Ontology"})
        assert r.status_code == 200, r.text
        r = client.patch("/api/ontology/draft", json={
            "ontology_uri": ns,
            "diff": {"added_classes": ["Lot", "PatrolEvent"],
                     "added_properties": ["hasEvent"]},
            "author": "p1-test", "summary": "publish Q-Time types"})
        assert r.status_code == 200, r.text
        draft_id = r.json()["draft_id"]
        r = client.post("/api/ontology/propose",
                        json={"draft_id": draft_id, "ontology_uri": ns, "summary": "p1"})
        assert r.status_code == 200, r.text
        pid = r.json()["proposal_id"]
        assert client.post(f"/api/ontology/proposals/{pid}/approve").status_code == 200
        r = client.post(f"/api/ontology/proposals/{pid}/publish")
        assert r.status_code == 200, r.text
        assert r.json()["nodes_added"] >= 3, r.text

        # 1) create with published type (Lot)
        r = client.post("/api/instances/node", json={"type": "Lot", "id": "P1-LOT", "content": "P1 批次"})
        assert r.status_code == 200, r.text
        assert r.json()["id"] == "P1-LOT"

        # 2) unknown type -> 422 with guidance
        r = client.post("/api/instances/node", json={"type": "Nonexistent", "id": "X1"})
        assert r.status_code == 422 and "type layer" in r.json()["detail"], r.text

        # 3) duplicate id -> 409
        r = client.post("/api/instances/node", json={"type": "Lot", "id": "P1-LOT"})
        assert r.status_code == 409, r.text

        # 4) update properties
        r = client.patch("/api/instances/node/P1-LOT", json={"properties": {"状态": "RUN"}})
        assert r.status_code == 200, r.text
        node = client.get("/api/graph/node", params={"node_id": "P1-LOT"}).json()
        assert node["properties"].get("状态") == "RUN", node

        # 5) edge create: valid + bad endpoint + self-loop
        r = client.post("/api/instances/node",
                        json={"type": "PatrolEvent", "id": "EVT-P1", "content": "P1 巡检"})
        assert r.status_code == 200, r.text
        r = client.post("/api/instances/edge",
                        json={"source_id": "P1-LOT", "target_id": "EVT-P1",
                              "edge_type": "hasEvent"})
        assert r.status_code == 200, r.text
        r = client.post("/api/instances/edge",
                        json={"source_id": "P1-LOT", "target_id": "GHOST", "edge_type": "X"})
        assert r.status_code == 422 and "Target node not found" in r.json()["detail"], r.text
        r = client.post("/api/instances/edge",
                        json={"source_id": "P1-LOT", "target_id": "P1-LOT", "edge_type": "X"})
        assert r.status_code == 422, r.text

        # 6) subgraph anchored on the new lot: must include the neighbor
        r = client.get("/api/graph/subgraph", params={"anchor": "P1-LOT", "depth": 1})
        assert r.status_code == 200, r.text
        sub = r.json()
        ids = {n["id"] for n in sub["nodes"]}
        assert "P1-LOT" in ids and "EVT-P1" in ids, sub
        assert any(e["type"] == "hasEvent" for e in sub["edges"]), sub["edges"]

        # 7) retract = soft delete: node still findable, WS fired, inactive
        r = client.post("/api/instances/node/P1-LOT/retract", json={"reason": "p1 test"})
        assert r.status_code == 200, r.text
        assert session.get_node("P1-LOT") is not None, "retract must not hard-delete"
        active = session.get_active_nodes(node_type="Lot")
        assert all(n["id"] != "P1-LOT" for n in active), "retracted node still active"

        # 8) purge = hard delete
        r = client.delete("/api/instances/node/P1-LOT")
        assert r.status_code == 200, r.text
        assert session.get_node("P1-LOT") is None, "purge did not remove node"

        # 9) provenance recorded
        prov = session.provenance_manager.get_provenance("P1-LOT")
        assert prov, f"no provenance for P1-LOT: {prov}"

    print("P1 INSTANCES: ALL PASS")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
