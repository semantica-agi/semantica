# -*- coding: utf-8 -*-
"""批 2-4:本体中心生命周期 / 决策+reason+markdown / 导入导出往返。"""
import json, urllib.request, urllib.error, io, uuid

BASE = "http://127.0.0.1:8000"
out = io.open("docs/plans/_cov4_evidence.txt", "w", encoding="utf-8")
PASS = FAIL = 0

def req(method, path, body=None, expect=200, label=None, headers=None, data_raw=None):
    global PASS, FAIL
    url = BASE + path
    data = json.dumps(body).encode() if (body is not None and data_raw is None) else data_raw
    h = {"Content-Type": "application/json"}
    if headers: h.update(headers)
    r = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            code = resp.status
            try: bj = json.load(resp)
            except Exception: bj = None
    except urllib.error.HTTPError as e:
        code = e.code
        try: bj = json.load(e)
        except Exception: bj = None
    ok = (code == expect)
    PASS += ok; FAIL += (not ok)
    det = "" if ok else (str(bj.get("detail"))[:140] if isinstance(bj, dict) else "")
    out.write(f"[{'PASS' if ok else 'FAIL'}] {method} {path[:90]} -> {code} (期望 {expect}) {label or ''} {det}\n")
    return code, bj

def W(t): out.write(t + "\n")

TTL = """@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<http://x/cov-onto> a owl:Ontology ; rdfs:label "覆盖测试本体" .
<http://x/cov-onto#CovA> a owl:Class ; rdfs:label "CovA" .
<http://x/cov-onto#CovB> a owl:Class ; rdfs:label "CovB" ."""
COV_URI = "http://x/cov-onto"

W("## 批2:本体中心全生命周期")
req("POST", "/api/ontology/preview", {"content": TTL, "format": "turtle"}, label="preview 解析预览")
req("POST", "/api/ontology/create", {"content": TTL, "format": "turtle", "name": "覆盖测试本体", "description": "COV"}, label="create 注册+落图")
req("GET", f"/api/ontology/graph?uri={COV_URI}", label="graph cov-onto")
req("PATCH", f"/{COV_URI}/toggle" if False else f"/api/ontology/{COV_URI}/toggle", label="toggle 禁用")
req("PATCH", f"/api/ontology/{COV_URI}/toggle", label="toggle 恢复")
req("POST", f"/api/ontology/{COV_URI}/refresh", label="refresh 重扫描")
req("PATCH", "/api/ontology/draft", {"ontology_uri": COV_URI, "diff": {"added_classes": ["CovExtra"]}, "author": "cov", "summary": "加类"}, label="draft 保存")
code, drafts = req("GET", f"/api/ontology/drafts/{COV_URI}", label="drafts 列表")
did = (drafts[0].get("draft_id") if drafts else None)
if did: req("GET", f"/api/ontology/draft/{did}", label="draft 读取")
req("POST", "/api/ontology/propose", {"draft_id": did, "ontology_uri": COV_URI, "summary": "COV 提案", "reviewer": "cov"}, label="propose")
code, props = req("GET", "/api/ontology/proposals", label="proposals 列表")
pid = (props[0].get("proposal_id") if props else None)
if pid:
    req("POST", f"/api/ontology/proposals/{pid}/comment", {"element_uri": f"{COV_URI}#CovA", "text": "覆盖批注", "author": "cov"}, label="comment")
    req("POST", f"/api/ontology/proposals/{pid}/approve", label="approve")
    req("POST", f"/api/ontology/proposals/{pid}/publish", label="publish(写 CovExtra 入图)")
req("GET", f"/api/ontology/versions/{COV_URI}", label="versions cov-onto")
code, vlist = req("GET", "/api/ontology/versions/MES_WMS", label="versions MES(基线参照)")
if isinstance(vlist, list) and len(vlist) >= 2:
    req("POST", "/api/ontology/versions/MES_WMS/compare", {"version1": vlist[0]["version_id"], "version2": vlist[-1]["version_id"]}, label="versions compare")
else:
    W(f"  compare 跳过:版本数 {len(vlist) if isinstance(vlist, list) else '?'} < 2(如实记录)")
req("DELETE", f"/api/ontology/{COV_URI}", label="DELETE cov-onto 注册")
# 清理 publish 写入的 CovExtra 词条(path purge 验证断点C修复的第二场景)
req("DELETE", "/api/ontology/term-node/CovExtra/purge", label="清理 CovExtra")

W("## 批3:决策 + reason + markdown")
# 决策节点:构造 json 导入(type 小写 decision)
dec_file = {"nodes": [{"id": "COV-DEC-1", "type": "decision", "content": "覆盖决策",
                       "properties": {"category": "coverage", "scenario": "测试场景", "reasoning": "测试推理",
                                       "outcome": "通过", "confidence": 0.9, "timestamp": 1764200000.0}}],
            "edges": []}
b = uuid.uuid4().hex[:8]
mp = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"cov.json\"\r\nContent-Type: application/json\r\n\r\n"
      + json.dumps(dec_file) + f"\r\n--{b}--\r\n").encode()
req("POST", "/api/import", data_raw=mp, headers={"Content-Type": f"multipart/form-data; boundary={b}"}, label="import 决策节点")
req("GET", "/api/decisions", label="decisions 列表(应含 COV-DEC-1)")
req("GET", "/api/decisions?category=coverage", label="decisions category 过滤")
req("GET", "/api/decisions/COV-DEC-1", label="decisions 详情")
req("GET", "/api/decisions/COV-DEC-1/chain", label="因果链(空态)")
req("GET", "/api/decisions/COV-DEC-1/precedents", label="先例(空态)")
req("GET", "/api/decisions/COV-DEC-1/compliance", label="合规")
req("GET", "/api/decisions/causal-distance?source_id=COV-DEC-1&target_id=L001", label="因果距离")
# 清理决策节点
req("DELETE", "/api/instances/node/COV-DEC-1", label="清理 COV-DEC-1")
# reason
req("POST", "/api/reason", {"facts": ["批次 L001 发生 HOLD"], "rules": ["发生HOLD(?x) -> 需要调查(?x)"], "mode": "forward"}, label="reason 前向推理")
# markdown:context-node L001
code, md = req("GET", "/api/markdown/context-node/L001", label="markdown GET")
rev = (md or {}).get("revision")
orig = (md or {}).get("body", "")
if rev:
    req("PUT", "/api/markdown/context-node/L001", {"markdown": orig + "\nCOV-TEST", "expected_revision": rev}, label="markdown PUT")
    code, md2 = req("GET", "/api/markdown/context-node/L001", label="markdown 回读")
    req("PUT", "/api/markdown/context-node/L001", {"markdown": orig, "expected_revision": (md2 or {}).get("revision")}, label="markdown 恢复原文")

W("## 批4:导入导出往返")
code, ex = req("POST", "/api/export", {"format": "json"}, label="export 全图")
imp_nodes = [{"id": "COV-IMP-1", "type": "entity", "content": "导入往返"}]
imp = {"nodes": imp_nodes, "edges": []}
b2 = uuid.uuid4().hex[:8]
mp2 = (f"--{b2}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"cov-imp.json\"\r\nContent-Type: application/json\r\n\r\n"
       + json.dumps(imp) + f"\r\n--{b2}--\r\n").encode()
req("POST", "/api/import", data_raw=mp2, headers={"Content-Type": f"multipart/form-data; boundary={b2}"}, label="import 最小 json")
req("POST", "/api/import", data_raw=mp2, headers={"Content-Type": f"multipart/form-data; boundary={uuid.uuid4().hex[:8]}"}, label="import 幂等(二次导入)")
req("DELETE", "/api/instances/node/COV-IMP-1", label="清理 COV-IMP-1")

W(f"\n== 批2-4 汇总: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"PASS={PASS} FAIL={FAIL}")
