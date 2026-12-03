"""P2 hybrid decisions test: version snapshots (SQLite) + instance revisions.

Run:  python scripts/test_p2_hybrids.py
"""
import glob
import json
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
NS = "https://p2test.example.org/onto/"


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p2hyb_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)

    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # --- decision 1: publish -> SQLite snapshot, restart -> restored
        client.post("/api/ontology/create",
                    json={"mode": "scratch", "namespace": NS, "name": "P2Ontology"})
        r = client.patch("/api/ontology/draft", json={
            "ontology_uri": NS, "diff": {"added_classes": ["Widget"]},
            "author": "p2@test.local", "summary": "widget"})
        r = client.post("/api/ontology/propose",
                        json={"draft_id": r.json()["draft_id"], "ontology_uri": NS,
                              "summary": "p2"})
        pid = r.json()["proposal_id"]
        client.post(f"/api/ontology/proposals/{pid}/approve")
        r = client.post(f"/api/ontology/proposals/{pid}/publish")
        assert r.status_code == 200, r.text
        version = r.json()["version"]

        # --- decision 2: instance revision token (same session: Widget is
        # published in THIS graph; a reload would drop unpublished graph nodes)
        client.post("/api/instances/node",
                    json={"type": "Widget", "id": "W1", "content": "w"})
        got = client.get("/api/instances/node/W1").json()
        rev = got["revision"]
        assert rev.startswith("sha256:"), got

        # stale token -> 409 with current revision in detail
        r = client.patch("/api/instances/node/W1",
                         json={"properties": {"状态": "OLD"}, "expected_revision": "sha256:deadbeef"})
        assert r.status_code == 409, r.text
        assert "Revision conflict" in r.json()["detail"]

        # fresh token -> 200, response carries the NEW revision
        r = client.patch("/api/instances/node/W1",
                         json={"properties": {"状态": "RUN"}, "expected_revision": rev})
        assert r.status_code == 200, r.text
        new_rev = r.json()["revision"]
        assert new_rev != rev, "revision must change after write"

        # LWW fallback: omit token -> still 200
        r = client.patch("/api/instances/node/W1", json={"properties": {"状态": "RUN2"}})
        assert r.status_code == 200, r.text
    print("[2] revision token: stale->409, fresh->200+new revision, LWW fallback OK")

    # restart: versions restored FROM SQLITE (not sidecar)
    session2 = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session2)) as client2:
        versions = client2.get(f"/api/ontology/versions/{NS}").json()
        assert any(v["version_id"] == version for v in versions), f"version not restored: {versions}"
    print(f"[1] SQLite snapshot + restart restore OK (version {version})")

    shutil.rmtree(tmp, ignore_errors=True)
    print("P2 HYBRIDS: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
