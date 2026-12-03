# -*- coding: utf-8 -*-
"""K11 修复验证(D1/D2/D3)+ K9 回收流回归。
前置自建:域 k11demo → 类词条 K11Thing → 关系词条 k11rel(D1 主修复路径)
→ 实例 W1/W2 → 全部断言。"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import json  # noqa: E402

os.environ["SEMANTICA_ALLOW_ANONYMOUS"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402


def main() -> int:
    tmp = tempfile.mkdtemp()
    gf = os.path.join(tmp, "g.json")
    shutil.copyfile(
        os.path.join(os.path.dirname(__file__), "..", "mes_investigation_graph.json"), gf
    )
    checks = []

    # K11-D3c: 预写「D3 修复前的存量规则」(camelCase 谓词)进 tmp sidecar,
    # 验证 evaluate 的可见失败检测对存量规则生效
    legacy_sidecar = os.path.join(tmp, "semantica-rules.json")
    with open(legacy_sidecar, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "version": 1,
            "rules": [{"id": "legacy_case", "name": "legacy",
                       "definition": "IF lifecycleRel(K11-W1, ?x) THEN legacyDone(x)",
                       "enabled": True}],
        }, ensure_ascii=False))

    with TestClient(create_app(session=GraphSession.from_file(gf))) as c:
        # ── 前置:域 + 类词条 + 关系词条(K11-D1 主修复路径)──
        c.post("/api/meta/domains", json={
            "domain": "k11demo", "classes": [{"name": "K11Thing"}], "properties": []})
        r0 = c.post("/api/ontology/term-node", json={
            "kind": "k11demo", "name": "K11Thing", "comment": "类词条"})
        checks.append(("S0 类词条节点(类型发布)", r0.status_code == 200))
        r1 = c.post("/api/ontology/term-node", json={
            "kind": "k11demo", "name": "k11rel", "domain": "K11Thing",
            "range": "K11Thing", "comment": "K11 关系"})
        n1 = r1.json()
        kinds = c.get("/api/meta/kinds").json()
        k11 = [x for x in kinds if x.get("key") == "k11demo"][0]
        got = c.get("/api/instances/node/k11rel").json()
        checks += [
            ("D1a camelCase自定义关系词条→ObjectProperty",
             r1.status_code == 200 and n1.get("type") == "owl:ObjectProperty"),
            ("D1b meta_domain 归属=k11demo",
             (got.get("properties") or {}).get("meta_domain") == "k11demo"),
            ("D1c kinds聚合可见 property_names 含 k11rel",
             "k11rel" in (k11.get("property_names") or [])),
        ]

        # ── D2: object 约束 → 真实边 ──
        c.post("/api/instances/node", json={
            "type": "K11Thing", "id": "K11-W1", "content": "W1"})
        c.post("/api/instances/node", json={
            "type": "K11Thing", "id": "K11-W2", "content": "W2"})
        fields = c.get("/api/instances/form/K11Thing").json().get("fields", [])
        fname = fields[0]["name"] if fields else "k11rel"
        r2 = c.post("/api/instances/node", json={
            "type": "K11Thing", "id": "K11-W3", "content": "W3",
            "properties": {fname: "K11-W2"}})
        nb = c.get("/api/graph/node/K11-W3/neighbors").json()
        nb_all = nb.get("neighbors", nb) if isinstance(nb, dict) else nb
        r4 = c.post("/api/instances/node", json={
            "type": "K11Thing", "id": "K11-W4", "content": "W4",
            "properties": {fname: "不存在对象XYZ"}})
        nb4 = c.get("/api/graph/node/K11-W4/neighbors").json()
        checks += [
            ("D2a 带引用创建 200", r2.status_code == 200),
            ("D2b 真实边落图(K11-W2 可达)", "K11-W2" in __import__("json").dumps(nb_all)),
            ("D2c 悬空引用容忍(200+无边)",
             r4.status_code == 200
             and "不存在对象XYZ" not in __import__("json").dumps(nb4)),
        ]

        # ── D3c(存量规则可见失败):legacy_case 预写于 sidecar ──
        # 先造一条 lifecycleRel 边,使类型宇宙含该谓词(检测「大小写失配」的前提)
        c.post("/api/instances/edge", json={
            "source_id": "L001", "target_id": "L002", "edge_type": "lifecycleRel"})
        ev0 = c.post("/api/rules/evaluate", json={}).json()
        leg = [x for x in ev0["results"] if x["rule_id"] == "legacy_case"][0]
        checks.append(("D3c-0 存量规则大小写失配→可见error",
                       isinstance(leg.get("error"), str) and "大小写" in leg["error"]))

        # ── D3: 谓词规范化(条件小写/结论保case)+ 可见失败 ──
        rr = c.post("/api/rules", json={
            "name": "K11case", "definition":
                "IF K11REL(K11-W3, ?x) THEN lifecycleDone(done_k11)",
            "actions": [{"type": "assert", "fact": "lifecycleDone(done_k11)"}]})
        rid = rr.json()["rule"]["id"]
        stored = [x for x in c.get("/api/rules").json()["rules"]
                  if x["id"] == rid][0]["definition"]
        ev = c.post("/api/rules/evaluate", json={"ids": [rid]}).json()
        my = [x for x in ev["results"] if x["rule_id"] == rid][0]
        n2 = c.get("/api/instances/node/done_k11").json()
        checks += [
            ("D3a 存储定义: 谓词已规范化为小写", "k11rel(K11-W3" in stored),
            ("D3b 存储定义: 结论保case(lifecycleDone)", "lifecycleDone(done_k11)" in stored),
            ("D3c API路径大小写已无害(创建即规范化,无error)",
             my.get("error") is None),
        ]
        # 小写谓词改写后 → 命中+推理节点(结论保case)
        c.patch(f"/api/rules/{rid}", json={"definition":
                "IF k11rel(K11-W3, ?x) THEN lifecycleDone(done_k11)"})
        ev2 = c.post("/api/rules/evaluate", json={"ids": [rid]}).json()
        my2 = [x for x in ev2["results"] if x["rule_id"] == rid][0]
        n2 = c.get("/api/instances/node/done_k11").json()
        checks += [
            ("D3d 小写谓词命中 matched=1", ev2.get("matched") == 1 and not my2.get("error")),
            ("D3e done_k11 创建且 type 保case",
             n2.get("type") == "lifecycleDone"
             and (n2.get("properties") or {}).get("inferred") is True),
        ]

    ok = True
    for name, passed in checks:
        print(("PASS" if passed else "FAIL") + " - " + name)
        ok = ok and passed
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
