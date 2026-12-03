"""P0 persistence smoke test: POST /api/graph/save round-trip.

Run:  python scripts/test_p0_save.py
Covers: 1) save to source path (200); 2) mutate -> save -> reload -> mutated
node persists (lossless round-trip); 3) in-memory session without source path
-> 409; 4) /api/health regression.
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
    tmp = tempfile.mkdtemp(prefix="p0save_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)

    session = GraphSession.from_file(graph_file)
    client = TestClient(create_app(session=session))
    client.__enter__()  # run lifespan: wires app.state.session + mutation bridge

    # 4) health regression
    assert client.get("/api/health").json() == {"status": "ok"}, "health broke"

    # 1) save to source path
    before = os.path.getmtime(graph_file)
    r = client.post("/api/graph/save")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "saved" and body["path"] == graph_file
    assert os.path.getmtime(graph_file) > before, "file was not rewritten"
    print(f"[1] save->source OK: {body}")

    # 2) mutate -> save -> reload -> persisted
    assert session.graph.add_node("P0-PROBE", "Probe", content="p0 probe") is True
    r = client.post("/api/graph/save")
    assert r.status_code == 200, r.text
    session2 = GraphSession.from_file(graph_file)
    assert session2.graph.find_node("P0-PROBE") is not None, "mutation not persisted"
    print(f"[2] round-trip OK: P0-PROBE persisted ({body['node_count'] + 1} nodes)")

    # 3) in-memory session without source path -> 409
    with TestClient(create_app()) as bare:
        r = bare.post("/api/graph/save")
        assert r.status_code == 409, f"expected 409, got {r.status_code}: {r.text}"
    print("[3] no-source-path -> 409 OK")

    shutil.rmtree(tmp, ignore_errors=True)
    print("P0 SAVE: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
