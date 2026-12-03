# -*- coding: utf-8 -*-
"""全功能实测执行器:分组打全部端点,证据写入 _coverage_evidence.txt(UTF-8)。"""
import json, urllib.request, urllib.error, sys, io

BASE = "http://127.0.0.1:8000"
out = io.open("docs/_coverage_evidence.txt", "w", encoding="utf-8")
PASS = FAIL = 0

def req(method, path, body=None, expect=200, label=None, raw=False):
    global PASS, FAIL
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            code = resp.status
            try: body_json = json.load(resp)
            except Exception: body_json = None
    except urllib.error.HTTPError as e:
        code = e.code
        try: body_json = json.load(e)
        except Exception: body_json = None
    except Exception as e:
        code = 0; body_json = {"exc": str(e)}
    ok = (code == expect)
    PASS += ok; FAIL += (not ok)
    det = ""
    if not ok and isinstance(body_json, dict): det = str(body_json.get("detail", ""))[:120]
    out.write(f"[{'PASS' if ok else 'FAIL'}] {method} {path} -> {code} (期望 {expect}) {label or ''} {det}\n")
    return code, body_json

def W(text): out.write(text + "\n")

# ============ A. 元层 meta ============
W("## A. 元层 meta.py")
code, d = req("GET", "/api/meta/domains", label="domains 代号列表(契约=字符串数组)")
W(f"  代号数: {len(d or [])}")
req("GET", "/api/meta/domains/auditdemo", expect=200, label="auditdemo 详情(上轮遗留)")
req("GET", "/api/meta/domains/nonexist_xyz", expect=404, label="未知域名 404")
req("POST", "/api/meta/domains", {"domain":"audtemp","display":{"name":"临时种类"},"classes":[{"name":"AudTemp"}]}, expect=200, label="注册 AUDtemp")
req("PATCH", "/api/meta/domains/audtemp", {"display":{"color":"#123456"}}, expect=200, label="PATCH 颜色")
req("GET", "/api/meta/kinds?scope=taxonomy", label="kinds taxonomy")
req("DELETE", "/api/meta/domains/audtemp", expect=200, label="清理 AUDtemp")

# ============ B. 类型层本体中心 ============
W("## B. 本体中心 ontology.py")
req("GET", "/api/ontology/registry", label="registry")
req("GET", "/api/ontology/search?q=AuditDemo", label="search 类词条")
req("GET", "/api/ontology/search?entity_type=property", label="search 空 q 全量属性")
req("GET", "/api/ontology/graph", label="ontology graph")
req("GET", "/api/ontology/entity/AuditDemo", label="entity AuditDemo")
req("GET", "/api/ontology/entity/不存在XYZ", expect=404, label="entity 未知 404")
for p in ("/api/ontology/skos/schemes", "/api/ontology/skos/concepts"):
    req("GET", p, label="SKOS 空态")
req("POST", "/api/ontology/skos/search", {"q":"test"}, label="SKOS search")
req("GET", "/api/ontology/alignments", label="alignments 空态")
req("POST", "/api/ontology/alignments",
    {"source_uri":"AuditDemo","target_uri":"Lot","relation":"skos:relatedMatch","confidence":0.9,"source":"test"},
    label="创建测试对齐")
req("GET", "/api/ontology/alignments", label="alignments 复查")
req("DELETE", "/api/ontology/alignments", label="清理对齐")
req("GET", "/api/ontology/health", label="健康度")
req("POST", "/api/ontology/shacl/generate", {}, label="SHACL generate")
req("GET", "/api/ontology/shacl/shapes", label="SHACL shapes")
req("POST", "/api/ontology/shacl/validate", {}, label="SHACL validate")
req("GET", "/api/ontology/versions/MES_WMS", expect=200, label="版本列表")

# ============ C. 实例层 + persistence ============
W("## C. 实例层 instances.py + persistence")
req("GET", "/api/instances/form/Lot", label="form Lot")
req("GET", "/api/instances/form/AuditDemo", label="form AuditDemo(required)")
req("POST", "/api/instances/node", {"id":"COV-N1","type":"Lot","content":"覆盖测试1"}, label="创建 COV-N1")
req("GET", "/api/instances/node/COV-N1", label="详情回读")
req("PATCH", "/api/instances/node/COV-N1", {"properties":{"批次状态":"HOLD"}}, label="PATCH 属性")
req("GET", "/api/instances/node/COV-N1", label="PATCH 回读")
req("POST", "/api/instances/edge", {"source_id":"COV-N1","target_id":"L001","edge_type":"COV_LINK"}, label="建边")
req("POST", "/api/instances/edge/COV-N1->L001:COV_LINK/retract", label="软删边(容错)")
req("POST", "/api/instances/node/COV-N1/retract", label="retract")
req("POST", "/api/instances/node/COV-N1/restore", label="restore")
req("DELETE", "/api/instances/node/COV-N1", expect=200, label="purge 清理")
req("POST", "/api/graph/save", label="显式保存")

# ============ D. 图谱查询 ============
W("## D. 图谱查询 graph.py")
req("GET", "/api/graph/nodes?limit=5", label="nodes")
req("GET", "/api/graph/edges?limit=5", label="edges")
req("GET", "/api/graph/node/L001", label="node 详情")
req("GET", "/api/graph/node/L001/neighbors", label="neighbors")
req("GET", "/api/graph/path?source=L001&target=OP01", label="path")
req("POST", "/api/graph/search", {"query":"批次"}, label="search 关键词")
req("POST", "/api/graph/distance-matrix", {"sources":["L001","L002"],"targets":["OP01"]}, label="distance-matrix")
req("GET", "/api/graph/semantic-neighborhood?node_id=L001", label="semantic-neighborhood")
req("GET", "/api/graph/stats", label="stats")
req("GET", "/api/graph/subgraph?node_id=L001&depth=1", label="subgraph")

# ============ E. 分析 ============
W("## E. 分析 analytics/sparql/enrich")
req("GET", "/api/analytics", label="analytics")
req("GET", "/api/analytics/validation", label="validation")
req("POST", "/api/sparql", {"query":"SELECT ?s WHERE { ?s ?p ?o } LIMIT 3"}, label="SPARQL 合法")
req("POST", "/api/sparql", {"query":" totally broken "}, label="SPARQL 非法")
req("POST", "/api/enrich/extract", {"text":"批次 L001 在 OP01 发生 HOLD"}, label="enrich extract")
req("POST", "/api/enrich/links", {"node_id":"L001"}, label="enrich links")
req("POST", "/api/enrich/dedup", {"threshold":0.9}, label="enrich dedup")
req("POST", "/api/enrich/merge", {"primary_id":"L001","duplicate_ids":[],"dry_run":True}, label="enrich merge dry")

# ============ F. 决策 ============
W("## F. 决策 decisions.py")
req("GET", "/api/decisions", label="decisions 列表")

# ============ G. 数据增强 ============
W("## G. 数据增强 export_import.py")
req("POST", "/api/export", {}, label="export")

# ============ H. 管理 ============
W("## H. 管理 provenance/annotations/markdown/memories")
req("GET", "/api/provenance?node_id=L001", label="provenance")
req("GET", "/api/annotations", label="annotations 列表")
req("POST", "/api/annotations", {"target_id":"L001","body":"覆盖测试批注"}, label="创建批注")
req("GET", "/api/memories", label="memories")

# ============ I. 时序 ============
W("## I. 时序 temporal.py")
for p,lb in [("/snapshot","snapshot"),("/diff","diff"),("/patterns","patterns"),("/bounds","bounds"),("/distance-history","distance-history")]:
    req("GET", "/api/temporal"+p+"?node_id=L001" if p!="/snapshot" else "/api/temporal"+p, label=lb)

# ============ J. 词汇 ============
W("## J. 词汇 vocabulary.py")
req("GET", "/api/vocabulary/schemes", label="schemes")
req("GET", "/api/vocabulary/concepts", label="concepts")
req("GET", "/api/vocabulary/hierarchy?scheme=x", label="hierarchy 空态")

# ============ K. 规则 ============
W("## K. 规则 rules.py")
req("GET", "/api/rules", label="rules 空态")
req("POST", "/api/rules", {"name":"覆盖测试规则","definition":"IF subject_to(?lot, ?r) THEN cov(?lot, ?r)",
    "actions":[{"type":"emit_event","event":"cov.test"}]}, label="创建覆盖规则")
req("POST", "/api/rules/evaluate", label="evaluate")
req("DELETE", "/api/rules", label="rules DELETE 路径探测(若 404 属预期)") if False else None
code, d = req("GET", "/api/rules", label="rules 复查")
for r in (d or {}).get("rules", []):
    if r.get("name") == "覆盖测试规则":
        req("DELETE", f"/api/rules/{r['id']}", label="清理覆盖规则")

# ============ 汇总 ============
W(f"\n== 汇总: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"PASS={PASS} FAIL={FAIL}")
