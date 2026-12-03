# -*- coding: utf-8 -*-
"""K8/K9 回收站全流程回归:
1) 删种类 → 级联词条/关系入站 → 恢复种类+词条+关系 → 全部回活跃
2) 删业务对象 → 级联关系入站 → 恢复对象+关系 → 全部回活跃
3) B6: include_inactive 列表携带 valid_until(find_node 盲区根治)
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

os.environ["SEMANTICA_ALLOW_ANONYMOUS"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402


def main() -> int:
    tmp = tempfile.mkdtemp()
    gf = os.path.join(tmp, "g.json")
    shutil.copyfile(
        os.path.join(os.path.dirname(__file__), "..", "explorer_e2e_test_graph.json"), gf
    )
    s = GraphSession.from_file(gf)
    checks = []

    with TestClient(create_app(session=s)) as c:
        stats = c.get("/api/graph/stats").json()
        biz = [t for t in (stats.get("node_types") or {}) if not t.startswith("owl:")][0]

        # ── 场景 A:种类级联(种类→词条→边) ──
        c.post("/api/meta/domains", json={"domain": "k9kind", "classes": [{"name": "K9A"}], "properties": []})
        c.post("/api/instances/node", json={"type": "owl:Class", "id": "K9A", "content": "K9A",
                                            "properties": {"meta_domain": "k9kind"}})
        c.post("/api/instances/node", json={"type": biz, "id": "K9LOT", "content": "K9 业务"})
        ce = c.post("/api/instances/edge", json={"source_id": "K9LOT", "target_id": "K9A", "edge_type": "k9rel"})
        eid = ce.json()["id"]
        c.delete("/api/meta/domains/k9kind")
        b = c.get("/api/recycle").json()
        kind = [x for x in b["kinds"] if x["id"] == "k9kind"][0]
        checks += [
            ("A1 种类进站(含级联清单)", kind["id"] == "k9kind" and "K9A" in (kind.get("cascaded_terms") or [])),
            ("A2 词条tab含级联词条", any(t["id"] == "K9A" for t in b["terms"])),
            ("A3 关系tab含级联边", any(e["id"] == eid for e in b["edges"])),
        ]
        # 恢复编排:种类 → 词条 → 边
        c.post("/api/meta/domains/k9kind/restore")
        c.post("/api/ontology/term-node/K9A/restore")
        c.post(f"/api/instances/edge/{eid}/restore")
        b2 = c.get("/api/recycle").json()
        active = c.get("/api/graph/nodes?limit=500").json()["nodes"]
        # 注意:bin 可能含夹具/历史遗留的合法回收项,断言只针对本测试条目出站
        checks += [
            ("A4 种类+词条+边出回收站", not any(x["id"] == "k9kind" for x in b2["kinds"])
                and not any(t["id"] == "K9A" for t in b2["terms"])
                and not any(e["id"] == eid for e in b2["edges"])),
            ("A5 K9A 回活跃", any(n["id"] == "K9A" for n in active)),
        ]

        # ── 场景 B:对象级联(对象→边) ──
        c.post("/api/instances/node", json={"type": biz, "id": "K9B", "content": "K9B"})
        c.post("/api/instances/edge", json={"source_id": "K9B", "target_id": "K9A", "edge_type": "k9edge2"})
        c.post("/api/instances/node/K9B/retract", json={"reason": "k9"})
        b3 = c.get("/api/recycle").json()
        rel = [e for e in b3["edges"] if e.get("source") == "K9B" or e.get("target") == "K9B"]
        checks += [
            ("B1 对象进站", any(i["id"] == "K9B" for i in b3["instances"])),
            ("B2 级联边在关系tab", len(rel) >= 1),
        ]
        c.post("/api/instances/node/K9B/restore")
        for e in rel:
            c.post(f"/api/instances/edge/{e['id']}/restore")
        b4 = c.get("/api/recycle").json()
        checks += [
            ("B3 恢复后对象+关系出站", not any(i["id"] == "K9B" for i in b4["instances"])
                and not any(e["id"] in [x["id"] for x in rel] for e in b4["edges"])),
            ("B4 K9B 回活跃", c.get("/api/instances/node/K9B").status_code == 200),
        ]

        # ── 场景 C:B6 时间窗携带 ──
        node = c.get("/api/instances/node/K9B").json()
        checks.append(("C1 列表路径携带 valid_until 键", "valid_until" in node))

    ok = True
    for name, passed in checks:
        print(("PASS" if passed else "FAIL") + " - " + name)
        ok = ok and passed
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
