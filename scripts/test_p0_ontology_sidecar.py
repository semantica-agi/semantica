"""P0 ontology sidecar test: create/draft -> restart -> state restored.

Run:  python scripts/test_p0_ontology_sidecar.py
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
NS = "https://p0test.example.org/onto/"


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p0onto_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    sidecar = os.path.join(tmp, "semantica-ontology-model.json")

    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # create a scratch ontology
        r = client.post(
            "/api/ontology/create",
            json={"mode": "scratch", "namespace": NS, "name": "P0TestOntology"},
        )
        assert r.status_code == 200, r.text
        # save a draft against it
        r = client.patch(
            "/api/ontology/draft",
            json={
                "ontology_uri": NS,
                "diff": {"added_classes": ["Widget"]},
                "author": "p0-test",
                "summary": "add Widget class",
            },
        )
        assert r.status_code == 200, r.text
        draft_id = r.json()["draft_id"]

    # sidecar written next to the graph file
    assert os.path.isfile(sidecar), f"sidecar missing: {sidecar}"
    print(f"[1] sidecar written: {os.path.getsize(sidecar)} bytes")

    # "restart": brand-new app instance, same graph file -> state restored
    session2 = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session2)) as client2:
        reg = client2.get("/api/ontology/registry").json()
        prefix = NS.rstrip("/")
        assert any(e["uri"].startswith(prefix) for e in reg), f"registry not restored: {reg}"
        drafts = client2.get(f"/api/ontology/drafts/{NS}").json()
        assert any(d["draft_id"] == draft_id for d in drafts), f"drafts not restored: {drafts}"
    print("[2] restart restore OK: registry + drafts survive restart")

    shutil.rmtree(tmp, ignore_errors=True)
    print("P0 ONTOLOGY SIDECAR: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
