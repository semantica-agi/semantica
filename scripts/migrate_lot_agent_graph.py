"""Migrate lot_agent static graph snapshot → semantica explorer graph file.

Source: D:/project/lot_agent/frontend/src/pages/semantica-native/{graph-nodes,graph-edges}.json
(static inline snapshot, same schema as ContextGraph export — "移植自 semantica 源码").

Transforms (拍板 2026-11-24):
1. 过滤 type=="entity" 杂散节点及其关联边
2. rdfs:domain / rdfs:range 本体边 → 关系词条 props.domain / props.range
   (边本身保留:与 semantica 富发布路径一致的本体证据)
3. meta_domain 戳:owl:Class → "class" 种类,owl:ObjectProperty → "rel" 种类
4. 输出 {graph_id, nodes, edges} → mes_investigation_graph.json(原演示图留档不动)

Run: python scripts/migrate_lot_agent_graph.py
"""
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

LOT_DIR = r"D:\project\lot_agent\frontend\src\pages\semantica-native"
SEMATICA_DIR = r"D:\project\semantica-v2"
BACKUP_DIR = r"D:\project\lot_agent\backups"
OLD_GRAPH = os.path.join(SEMATICA_DIR, "explorer_e2e_test_graph.json")
OUT_GRAPH = os.path.join(SEMATICA_DIR, "mes_investigation_graph.json")


def main() -> int:
    with open(os.path.join(LOT_DIR, "graph-nodes.json"), encoding="utf-8") as fh:
        nodes = json.load(fh)["nodes"]
    with open(os.path.join(LOT_DIR, "graph-edges.json"), encoding="utf-8") as fh:
        edges = json.load(fh)["edges"]
    print(f"source: {len(nodes)} nodes / {len(edges)} edges")

    # ── 1) 备份现有演示图到 semantica 系统外 ──
    os.makedirs(BACKUP_DIR, exist_ok=True)
    backup_path = os.path.join(BACKUP_DIR, "semantica-demo-graph-backup-20261124.json")
    shutil.copyfile(OLD_GRAPH, backup_path)
    print(f"backup: {backup_path}")

    # ── 2) 过滤 entity 节点及其关联边 ──
    entity_ids = {n["id"] for n in nodes if n.get("type") == "entity"}
    nodes = [n for n in nodes if n.get("type") != "entity"]
    dropped_edges = [e for e in edges if e.get("source") in entity_ids or e.get("target") in entity_ids]
    edges = [e for e in edges if e.get("source") not in entity_ids and e.get("target") not in entity_ids]
    print(f"filtered: {len(entity_ids)} entity nodes, {len(dropped_edges)} dangling edges")

    # ── 3) rdfs:domain / rdfs:range 边 → 关系词条属性 ──
    node_by_id = {n["id"]: n for n in nodes}
    converted = 0
    for e in edges:
        prop = e.get("type")
        if prop not in ("rdfs:domain", "rdfs:range"):
            continue
        rel = node_by_id.get(e.get("source"))
        cls = node_by_id.get(e.get("target"))
        if rel is None or cls is None or not str(rel.get("type", "")).startswith("owl:"):
            continue
        props = rel.setdefault("properties", {})
        # 双写:domain/range 为 semantica 管理端约定键(表单端点/类型层关系图),
        # rdfs:domain/rdfs:range 保留本体语义(demo 原始数据不覆盖)
        props[prop] = cls["id"]
        short = prop.replace("rdfs:", "")
        props[short] = cls["id"]
        converted += 1
    print(f"domain/range converted to relation props: {converted}")

    # ── 4) meta_domain 种类戳 ──
    stamped = {"class": 0, "rel": 0}
    for n in nodes:
        if n.get("type") == "owl:Class":
            n.setdefault("properties", {})["meta_domain"] = "class"
            stamped["class"] += 1
        elif n.get("type") == "owl:ObjectProperty":
            n.setdefault("properties", {})["meta_domain"] = "rel"
            stamped["rel"] += 1
    print(f"meta_domain stamped: {stamped}")

    # ── 5) 输出 ──
    payload = {
        "graph_id": "mes-investigation",
        "nodes": nodes,
        "edges": edges,
    }
    with open(OUT_GRAPH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(f"written: {OUT_GRAPH} ({len(nodes)} nodes / {len(edges)} edges)")

    # ── 6) 自检:GraphSession 加载 + 三层关键断言 ──
    os.environ["SEMANTICA_ALLOW_ANONYMOUS"] = "true"
    from semantica.explorer.session import GraphSession

    session = GraphSession.from_file(OUT_GRAPH)
    stats = session.get_stats()
    n_types = stats.get("node_types", {})
    assert n_types.get("owl:Class") == 7, f"owl:Class count: {n_types}"
    assert n_types.get("owl:ObjectProperty") == 6, f"owl:ObjectProperty count: {n_types}"
    assert n_types.get("Lot") == 5 and n_types.get("QualityResult") == 7, n_types
    assert "entity" not in n_types, "entity nodes must be filtered"
    # 关系词条 domain 属性可被表单端点匹配(local name)
    follow = None
    for n in session.iter_nodes(node_type="owl:ObjectProperty"):
        if str(n.get("id", "")).endswith("HAS_HOLD_EVENT"):
            follow = n
            break
    assert follow is not None, "HAS_HOLD_EVENT term missing"
    assert follow["properties"].get("domain"), "HAS_HOLD_EVENT missing props.domain (admin key)"
    print("smoke: load OK,", sum(n_types.values()), "typed nodes,", len(stats.get("edge_types", {})), "edge types")
    print("MIGRATION OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
