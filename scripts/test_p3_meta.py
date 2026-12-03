"""P3 meta-layer smoke test: domains REST + term constraints + SHACL preview.

Run:  python scripts/test_p3_meta.py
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
NS = "https://p3test.example.org/onto/"


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p3meta_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # 1) domains REST
        domains = client.get("/api/meta/domains").json()
        assert "healthcare" in domains, domains
        tpl = client.get("/api/meta/domains/healthcare").json()
        assert "classes" in tpl, tpl
        r = client.post("/api/meta/domains", json={
            "domain": "qtime",
            "classes": [{"name": "Lot", "comment": "批次"}],
            "properties": [{"name": "subjectTo", "type": "object",
                            "domain": ["Lot"], "range": ["QTimeRule"]}],
        })
        assert r.status_code == 200, r.text
        assert "qtime" in client.get("/api/meta/domains").json()
        print("[1] domains REST OK:", domains, "+ qtime registered")

        # 2) build ontology from domain template
        r = client.post("/api/meta/ontology-from-domain",
                        json={"domain": "qtime", "name": "QTimeOntology",
                              "uri": NS, "load_into_graph": True})
        assert r.status_code == 200 and r.json()["nodes_added"] >= 1, r.text
        assert session.get_node(f"{NS}Lot") is not None, "template class not in graph"
        print("[2] ontology-from-domain OK:", r.json()["nodes_added"], "nodes")

        # 3) publish term nodes then write constraint keys
        r = client.patch("/api/ontology/draft", json={
            "ontology_uri": NS, "diff": {"added_classes": ["QTimeRule"],
                                          "added_properties": ["subjectTo"]},
            "author": "p3@test.local", "summary": "props"})
        r = client.post("/api/ontology/propose",
                        json={"draft_id": r.json()["draft_id"], "ontology_uri": NS, "summary": "p3"})
        pid = r.json()["proposal_id"]
        client.post(f"/api/ontology/proposals/{pid}/approve")
        r = client.post(f"/api/ontology/proposals/{pid}/publish")
        assert r.status_code == 200, r.text
        prop_uri = "subjectTo"
        r = client.patch(f"/api/ontology/term/{prop_uri}",
                         json={"required": True, "one_of": ["A", "B", "C"], "pattern": "^Q"})
        assert r.status_code == 200, r.text
        got = client.get(f"/api/ontology/term/{prop_uri}").json()
        assert got["constraints"]["required"] is True and got["constraints"]["one_of"] == ["A", "B", "C"], got
        print("[3] term constraints OK:", got["constraints"])

        # 4) SHACL preview carries the constraints into shapes
        r = client.get(f"/api/ontology/term/{prop_uri}/shacl-preview")
        assert r.status_code == 200, r.text
        turtle = r.json()["turtle"]
        assert "sh:in" in turtle and "sh:minCount" in turtle, turtle[:500]
        print("[4] shacl-preview OK: sh:in/minCount present")

    print("P3 META: ALL PASS")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
