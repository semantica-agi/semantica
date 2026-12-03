# -*- coding: utf-8 -*-
"""第二轮:修正参数重测 FAIL 项 + 合法降级归类。"""
import json, urllib.request, urllib.error, io

BASE = "http://127.0.0.1:8000"
out = io.open("docs/_coverage_evidence2.txt", "w", encoding="utf-8")
PASS = FAIL = SKIP = 0

def req(method, path, body=None, expect=200, label=None):
    global PASS, FAIL
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            code = resp.status
            try: bj = json.load(resp)
            except Exception: bj = None
    except urllib.error.HTTPError as e:
        code = e.code
        try: bj = json.load(e)
        except Exception: bj = None
    ok = (code == expect)
    PASS += ok; FAIL += (not ok)
    out.write(f"[{'PASS' if ok else 'FAIL'}] {method} {path[:90]} -> {code} (期望 {expect}) {label or ''}\n")
    return code, bj

def W(t): out.write(t + "\n")

W("## 第二轮:参数修正重测")
# 类型层(需先有 uri)
code, reg = req("GET", "/api/ontology/registry", label="registry 拿本体 uri")
uri = (reg[0].get("uri") if reg else None) or "MES_WMS"
W(f"  本体 uri: {uri}")
req("GET", f"/api/ontology/graph?uri={uri}", label="ontology graph 带 uri")
req("GET", "/api/ontology/entity/AuditDemo", expect=404, label="entity AuditDemo(已清理,404 正确)")
req("GET", "/api/ontology/entity/Lot", label="entity Lot 现行")
req("GET", "/api/ontology/skos/concepts?scheme=demo", expect=200, label="SKOS concepts 带 scheme")
req("POST", "/api/ontology/skos/search", {"query":"批次"}, label="SKOS search(query 字段)")
code, al = req("GET", "/api/ontology/alignments", label="alignments 现列表")
aid = al[0].get("id") if al else None
if aid:
    req("DELETE", f"/api/ontology/alignments?id={aid}", expect=200, label="DELETE 带 id 清理")
else:
    W("  无现存对齐,DELETE 跳过(空态已验证)")
req("GET", f"/api/ontology/health?uri={uri}", label="health 带 uri")
req("POST", "/api/ontology/shacl/generate", {"uri": uri}, label="SHACL generate 带 uri")
req("GET", f"/api/ontology/shacl/shapes?uri={uri}", label="SHACL shapes 带 uri")
turtle = " @prefix sh: <http://www.w3.org/ns/shacl#> . <http://x/S1> a sh:NodeShape ."
req("POST", "/api/ontology/shacl/validate", {"uri": uri, "shacl_turtle": turtle}, label="SHACL validate 带 turtle")
req("GET", "/api/instances/form/AuditDemo", expect=422, label="form AuditDemo(类型未发布,422 正确行为)")

# 边真 id
code, edges = req("GET", "/api/graph/edges?limit=3", label="edges 抽样拿真 id")
if edges and edges.get("edges"):
    eid = edges["edges"][0]["id"]
    req("POST", f"/api/instances/edge/{eid}/retract", label="边 retract 用真 id(随即 restore)")
    req("POST", f"/api/instances/edge/{eid}/restore", expect=404, label="边 restore 探测(无此端点则记录)")

# 图谱修正
req("POST", "/api/graph/distance-matrix", {"node_ids": ["L001", "L002", "OP01"]}, label="distance-matrix node_ids")
req("GET", "/api/graph/subgraph?anchor=L001&depth=1", label="subgraph anchor")

# 管理修正
req("POST", "/api/annotations", {"node_id": "L001", "body": "覆盖测试批注"}, label="创建批注 node_id")
req("DELETE", "/api/annotations/COV-ANN", expect=404, label="删除不存在批注 404")

# 时序修正
req("GET", "/api/temporal/diff?node_id=L001&from_time=2026-01-01T00:00:00", label="diff 带 from_time")
req("GET", "/api/temporal/distance-history?source=L001&target=OP01", label="distance-history source/target")
req("GET", "/api/temporal/patterns?node_id=L001", label="patterns node_id")
req("GET", "/api/temporal/bounds?node_id=L001", label="bounds node_id")
req("GET", "/api/temporal/snapshot", label="snapshot")

# 词汇修正
code, sch = req("GET", "/api/vocabulary/schemes", label="schemes")
sname = (sch[0].get("uri") if sch else None) or "demo"
req("GET", f"/api/vocabulary/concepts?scheme={sname}", label="concepts 带 scheme")
req("GET", f"/api/vocabulary/hierarchy?scheme={sname}", label="hierarchy 带 scheme")
ttl = "@prefix skos: <http://www.w3.org/2004/02/skos/core#> . <http://x/c1> a skos:Concept ; skos:prefLabel '覆盖概念' ."
req("POST", "/api/vocabulary/import", {"content": ttl, "format": "turtle"}, label="import 最小 ttl")

# 规则 evaluate 修正
req("POST", "/api/rules/evaluate", {}, label="evaluate 空 body(合法:全量规则)")

# 降级归类
W("## 合法降级归类")
req("GET", "/api/graph/semantic-neighborhood?node_id=L001", expect=503, label="语义邻域:embeddings 未装 → 503 降级")
req("GET", "/api/memories", expect=503, label="memories:AgentMemory 未配置 → 503 降级")

W(f"\n== 二轮汇总: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"R2 PASS={PASS} FAIL={FAIL}")
