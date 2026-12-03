"""P1-form smoke test: constraint-driven instance form template.

Covers: TermConstraints.domain write/clear (V1 semantics: partial PATCH keeps
other keys), GET /api/instances/form/{type} grouping by props.domain, unknown
type 422. Run: python scripts/test_p1_form.py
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
    tmp = tempfile.mkdtemp(prefix="p1form_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # 1) publish Lot + batchNo/hasEvent term nodes
        ns = "https://p1form.example.org/onto/"
        r = client.post("/api/ontology/create",
                        json={"mode": "scratch", "namespace": ns, "name": "FormOnto"})
        assert r.status_code == 200, r.text
        r = client.patch("/api/ontology/draft", json={
            "ontology_uri": ns,
            "diff": {"added_classes": ["Lot"],
                     "added_properties": ["batchNo", "hasEvent"]},
            "author": "p1-form-test", "summary": "form template types"})
        assert r.status_code == 200, r.text
        draft_id = r.json()["draft_id"]
        r = client.post("/api/ontology/propose",
                        json={"draft_id": draft_id, "ontology_uri": ns, "summary": "p1form"})
        pid = r.json()["proposal_id"]
        assert client.post(f"/api/ontology/proposals/{pid}/approve").status_code == 200
        assert client.post(f"/api/ontology/proposals/{pid}/publish").status_code == 200

        # 2) attach domain + constraints (partial PATCH keeps sibling keys)
        r = client.patch("/api/ontology/term/batchNo",
                         json={"domain": "Lot", "required": True, "pattern": r"^LOT-\d+$"})
        assert r.status_code == 200 and r.json()["domain"] == "Lot", r.text
        r = client.patch("/api/ontology/term/hasEvent",
                         json={"domain": "Lot", "one_of": ["Start", "End"]})
        assert r.status_code == 200, r.text

        # 3) form template groups by domain
        r = client.get("/api/instances/form/Lot")
        assert r.status_code == 200, r.text
        fields = {f["name"]: f for f in r.json()["fields"]}
        assert set(fields) == {"batchNo", "hasEvent"}, fields
        assert fields["batchNo"]["constraints"]["required"] is True
        assert fields["batchNo"]["constraints"]["pattern"] == r"^LOT-\d+$"
        # publish 路径把属性一律写成 owl:ObjectProperty(ontology.py publish),
        # kind 只反映节点类型,不在此断言 data/object 区分
        assert fields["batchNo"]["kind"] in ("object", "data")
        assert fields["hasEvent"]["constraints"]["one_of"] == ["Start", "End"]
        print("[3] form template OK:", list(fields))

        # 4) re-patch domain only → constraints preserved (model_fields_set)
        r = client.patch("/api/ontology/term/batchNo", json={"domain": "Batch"})
        got = client.get("/api/ontology/term/batchNo").json()
        assert got["constraints"]["required"] is True and got["properties"]["domain"] == "Batch", got

        # 5) clear domain (null) → field leaves the template
        assert client.patch("/api/ontology/term/batchNo", json={"domain": None}).status_code == 200
        fields = {f["name"] for f in client.get("/api/instances/form/Lot").json()["fields"]}
        assert fields == {"hasEvent"}, fields
        print("[5] domain clear OK:", fields)

        # 6) unknown type → 422 with type-layer guidance
        r = client.get("/api/instances/form/Nonexistent")
        assert r.status_code == 422 and "type layer" in r.json()["detail"], r.text

        # 7) end-to-end: template-driven create still validates via instances API
        r = client.post("/api/instances/node",
                        json={"type": "Lot", "id": "FORM-LOT", "content": "表单批次",
                              "properties": {"batchNo": "LOT-42"}})
        assert r.status_code == 200, r.text
        node = client.get("/api/instances/node/FORM-LOT").json()
        assert node["properties"]["batchNo"] == "LOT-42", node

        shutil.rmtree(tmp, ignore_errors=True)
        print("ALL P1-FORM CHECKS PASSED")
        return 0


if __name__ == "__main__":
    sys.exit(main())
