"""P5 governance batch test: propose guard, template persistence, revision on
destructive ops, docs toggle, info name.

Run:  python scripts/test_p5_governance.py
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
NS = "https://p5test.example.org/onto/"


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p5gov_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # [1] docs disabled by default
        assert client.get("/docs").status_code == 404, "/docs should be 404"
        info = client.get("/api/info").json()
        assert info["name"] == "Semantica Knowledge Explorer", info["name"]
        print("[1] docs off + info name OK")

        # [2] propose guard: second open proposal -> 409
        client.post("/api/ontology/create",
                    json={"mode": "scratch", "namespace": NS, "name": "T"})
        r = client.patch("/api/ontology/draft", json={
            "ontology_uri": NS, "diff": {"added_classes": ["A1"]},
            "author": "p5@test.local", "summary": "s1"})
        did1 = r.json()["draft_id"]
        r = client.post("/api/ontology/propose",
                        json={"draft_id": did1, "ontology_uri": NS, "summary": "first"})
        assert r.status_code == 200, r.text
        r = client.patch("/api/ontology/draft", json={
            "ontology_uri": NS, "diff": {"added_classes": ["A2"]},
            "author": "p5@test.local", "summary": "s2"})
        did2 = r.json()["draft_id"]
        r = client.post("/api/ontology/propose",
                        json={"draft_id": did2, "ontology_uri": NS, "summary": "second"})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["error"] == "open_proposal_exists", r.text
        open_id = r.json()["detail"]["proposal_id"]
        # resolve: reject the open one, then propose succeeds
        client.post(f"/api/ontology/proposals/{open_id}/reject")
        r = client.post("/api/ontology/propose",
                        json={"draft_id": did2, "ontology_uri": NS, "summary": "second"})
        assert r.status_code == 200, r.text
        print("[2] propose guard OK (409 -> reject -> 200)")

        # [3] destructive ops honour expected_revision
        client.post(f"/api/ontology/proposals/{r.json()['proposal_id']}/approve")
        r = client.post(f"/api/ontology/proposals/{r.json()['proposal_id']}/publish")
        assert r.status_code == 200, r.text
        client.post("/api/instances/node",
                    json={"type": "A2", "id": "G1", "content": "g"})
        got = client.get("/api/instances/node/G1").json()
        r = client.delete("/api/instances/node/G1",
                          params={"expected_revision": "sha256:stale"})
        assert r.status_code == 409, f"stale purge should 409: {r.text}"
        r = client.delete("/api/instances/node/G1",
                          params={"expected_revision": got["revision"]})
        assert r.status_code == 200, r.text
        print("[3] purge revision token OK (stale 409 / fresh 200)")

        # [4] domain template registration persists to sidecar
        r = client.post("/api/meta/domains", json={
            "domain": "p5dom", "classes": [{"name": "X"}], "properties": []})
        assert r.status_code == 200 and r.json()["persisted"], r.text
        assert os.path.isfile(os.path.join(tmp, "semantica-meta-domains.json"))

    # restart: templates restored
    session2 = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session2)) as client2:
        domains = client2.get("/api/meta/domains").json()
        assert "p5dom" in domains, f"template not restored: {domains}"
    print("[4] domain template persistence OK (survives restart)")

    shutil.rmtree(tmp, ignore_errors=True)
    print("P5 GOVERNANCE: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
