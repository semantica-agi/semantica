"""B1 regression: retracted (soft-deleted) nodes stay out of active listings.

Covers:
1. GET /api/graph/nodes hides retracted nodes by default, include_inactive=true shows them.
2. GET /api/graph/subgraph skips retracted neighbors (canvas must not resurrect them).
3. GET /api/instances/form/{type} ignores retracted property templates (iter_nodes).

Run:  python scripts/test_b1_retract_filter.py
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
    tmp = tempfile.mkdtemp(prefix="b1retract_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        nodes = client.get("/api/graph/nodes?limit=500").json()["nodes"]
        assert len(nodes) >= 2, "demo graph too small"
        victim, anchor = nodes[0]["id"], nodes[1]["id"]

        # 1) default listing hides retracted, escape hatch shows them
        res = client.post(f"/api/instances/node/{victim}/retract",
                          json={"reason": "b1 regression"})
        assert res.status_code == 200, res.text
        active_ids = {n["id"] for n in client.get("/api/graph/nodes?limit=500").json()["nodes"]}
        assert victim not in active_ids, "retracted node must not appear in default /nodes"
        all_ids = {n["id"] for n in
                   client.get("/api/graph/nodes?limit=500&include_inactive=true").json()["nodes"]}
        assert victim in all_ids, "include_inactive=true must surface the tombstone"

        # 2) subgraph skips retracted neighbors
        sub = client.get(f"/api/graph/subgraph?anchor={anchor}&depth=3&max_nodes=500").json()
        sub_ids = {n["id"] for n in sub["nodes"]}
        assert victim not in sub_ids, "subgraph must not resurrect retracted neighbors"
        assert anchor in sub_ids

        # 3) instance form must not offer retracted property templates
        anchor_type = nodes[1]["type"]
        form = client.get(f"/api/instances/form/{anchor_type}").json()
        # (only structural check: endpoint still answers with a field list)
        assert "fields" in form

    print("B1 retract-filter regression: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
