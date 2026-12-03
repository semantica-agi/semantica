# -*- coding: utf-8 -*-
"""K11 SKOS 修复验证第三轮:D9 正确路由 / D6 fallback 闭环 / 终态普查与残留清理。"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

B = "http://127.0.0.1:8000"
MES = "http://cowintech.cn/ontologies/mes-investigation#ontology"
SCHEME = f"skos-scheme:{MES}"
results = []


def req(path, method="GET", body=None):
    r = urllib.request.Request(B + path, method=method)
    if body is not None:
        r.add_header("Content-Type", "application/json")
        r.data = json.dumps(body, ensure_ascii=False).encode()
    try:
        return json.load(urllib.request.urlopen(r, timeout=20))
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode()[:200]}
    except Exception as e:
        return {"_err": str(e)[:100]}


def check(name, passed, ev=""):
    results.append((name, passed, ev))
    print(("PASS" if passed else "FAIL") + " - " + name + (" | " + str(ev)[:110] if ev else ""))


# ── D9(正确路由:/api/ontology/{uri}/toggle)──
t = urllib.parse.quote(SCHEME, safe="")
r = req(f"/api/ontology/{t}/toggle", "PATCH")
check("D9 隐式条目 toggle 物化禁用(正确路由)", r.get("enabled") is False, r)
r = req(f"/api/ontology/{t}/toggle", "PATCH")
check("D9 再切回启用", r.get("enabled") is True, r)

# ── D6 fallback 闭环(vocab3/m2 已清理→重建最小夹具)──
# 重建 m2 概念(vocab3 已删,直接放 MES 方案下测读侧)
m2 = f"{SCHEME}::concept/VerificationProbe"
req(f"/api/instances/node/{urllib.parse.quote(m2, safe='')}", "DELETE")  # 幂等清场
c = req("/api/instances/node", "POST", {"type": "skos:Concept", "id": m2, "content": "验证探针"})
req(f"/api/instances/edge", "POST", {"source_id": m2, "target_id": SCHEME, "edge_type": "skos:inScheme"})
al = req("/api/ontology/alignments", "POST", {
    "source_uri": m2, "target_uri": "http://ext.example/z1",
    "relation": "skos:exactMatch", "confidence": 0.9})
concept = req(f"/api/ontology/skos/concept/{urllib.parse.quote(m2, safe='')}")
check("D6 fallback 路径对齐并入 exact_match", concept.get("exact_match") == ["http://ext.example/z1"],
      concept.get("exact_match"))

# ── 清理验证残留 ──
req(f"/api/instances/node/{urllib.parse.quote(m2, safe='')}", "DELETE")  # 软删(可恢复)
al2 = req("/api/ontology/alignments")
for a in al2:
    if a.get("source_uri") == m2:
        aid = urllib.parse.quote(a.get("id", ""), safe="")
        req(f"/api/ontology/alignments?id={aid}", "DELETE")

# ── 残留普查:列出全部非业务节点(找 m1/m3/vocab 残留)──
nodes = req("/api/graph/nodes?limit=2000&include_inactive=true").get("nodes", [])
biz_ids = {"Alzheimer's", "DEC-L001-001", "DEC-L002-001", "E001", "E002", "E003",
           "HE-L001-20261111T1030", "HE-L002-20261111T0900", "HE-L003-20261111T0800",
           "HE-L006-20261111T1100", "HE-L007-20261111T1000", "L001", "L001-OP01-20261111",
           "L001-OP02-20261111", "L001-OP03-1", "L002", "L002-OP01-20261111", "L002-OP02-1",
           "L002-OP02-20261111", "L003", "L003-OP02-20261111", "L006", "L006-OP01-20261111",
           "L006-OP02-1", "L007", "L007-OP01-20261111", "L007-OP02-1", "Metformin", "OP01",
           "OP02", "OP03", "QT-OP01-P23", "QT-OP02-P23", "QT-OP03-P23",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/Equipment",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/HAS_HOLD_EVENT",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/HAS_QUALITY_RESULT",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/HAS_TRACK_RECORD",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/HoldEvent",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/Lot",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/Operation",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/QTimeRule",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/QualityResult",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/RUNS_ON",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/SUBJECT_TO",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/TrackRecord",
           "http://cowintech.cn/ontologies/mes-investigation#ontology/WENT_THROUGH",
           "http://www.w3.org/2002/07/owl#Ontology"}
non_biz = [n["id"] for n in nodes if n["id"] not in biz_ids]
print("非业务节点(应仅剩 MES 桥 8 个):", len(non_biz))
for x in non_biz:
    print("  ", str(x)[:90])

ok = all(p for _, p, _ in results)
print("结论:", "ALL PASS" if ok else "HAS FAIL")
sys.exit(0 if ok else 1)
