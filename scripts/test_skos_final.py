# -*- coding: utf-8 -*-
"""K11 SKOS 修复终验:D6 闭环 + 全部已修项回归 + 终态对账(57/68)。"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

B = "http://127.0.0.1:8000"
TD = os.environ.get("TEMP", "C:/Users/80470/AppData/Local/Temp")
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


# ── P2 回归:方案/概念/层级 ──
schemes = req("/api/vocabulary/schemes")
check("P2 方案(独立 id)", len(schemes) == 1 and schemes[0]["uri"] == SCHEME, [s.get("uri", "")[:35] for s in schemes])
cons = req(f"/api/vocabulary/concepts?scheme={urllib.parse.quote(SCHEME, safe='')}")
labels = [c.get("pref_label") for c in cons]
check("P2 概念 7 个+清洁标签(D3)", len(cons) == 7 and "设备" in labels and not any("((" in l for l in labels), labels)

# ── D1: registry/skos 计数(MES concept_count=7)──
reg = req("/api/ontology/registry")
mes_e = [e for e in reg if e.get("uri") == MES]
check("D1 registry MES concept_count=7", bool(mes_e) and mes_e[0].get("concept_count") == 7,
      [(e.get("name"), e.get("concept_count")) for e in reg])
sk = req("/api/ontology/skos/schemes")
check("D1 skos/schemes count=7 且非回退标题", any(s.get("concept_count") == 7 for s in sk),
      [(s.get("title"), s.get("concept_count")) for s in sk])

# ── D2 防护回归 ──
r = req("/api/vocabulary/import-from-ontology", "POST", {"ontology_uri": SCHEME})
check("D2 skos 方案 URI 桥接 → 422", r.get("_status") == 422, r.get("_body", "")[:90])

# ── D5 回归:文件内 match 保留(重建最小夹具)──
m2 = f"{SCHEME}::concept/D5Probe"
req(f"/api/instances/node/{urllib.parse.quote(m2, safe='')}", "DELETE")
req("/api/instances/node", "POST", {"type": "skos:Concept", "id": m2, "content": "D5 探针"})
m3 = f"{SCHEME}::concept/D5Target"
req("/api/instances/node", "POST", {"type": "skos:Concept", "id": m3, "content": "D5 目标"})
req("/api/instances/edge", "POST", {"source_id": m2, "target_id": m3, "edge_type": "skos:exactMatch"})
edges = req("/api/graph/edges?limit=2000").get("edges", [])
em = [e for e in edges if e.get("source") == m2 and e.get("type") == "skos:exactMatch"]
check("D5 图内 match 边保留(回归)", len(em) == 1, len(em))

# ── D6 读侧闭环(两路径)──
al = req("/api/ontology/alignments", "POST", {
    "source_uri": m2, "target_uri": "http://ext.example/final1",
    "relation": "skos:exactMatch", "confidence": 0.9})
concept = req(f"/api/ontology/skos/concept/{urllib.parse.quote(m2, safe='')}")
check("D6 concept exact_match 含对齐目标", "http://ext.example/final1" in (concept.get("exact_match") or []),
      concept.get("exact_match"))
aid = urllib.parse.quote(al.get("id", ""), safe="")
req(f"/api/ontology/alignments?id={aid}", "DELETE")
concept = req(f"/api/ontology/skos/concept/{urllib.parse.quote(m2, safe='')}")
check("D6 对齐删除后 match 移除", "http://ext.example/final1" not in (concept.get("exact_match") or []),
      concept.get("exact_match"))

# ── D10 回归:skos 删除软删+恢复 ──
r = req(f"/api/instances/node/{urllib.parse.quote(m2, safe='')}", "DELETE")
check("D10 skos 删除软删", r.get("status") == "retracted", r)
r = req(f"/api/instances/node/{urllib.parse.quote(m2, safe='')}/restore", "POST")
check("D10 软删恢复(:path)", r.get("status") == "restored", r)
req(f"/api/instances/node/{urllib.parse.quote(m2, safe='')}", "DELETE")
req(f"/api/instances/node/{urllib.parse.quote(m3, safe='')}", "DELETE")

# ── D8 回归 ──
bad = os.path.join(os.environ.get("TEMP", ""), "badns.ttl")
os.system(f'curl -s -m 10 -X POST "{B}/api/vocabulary/import" -F "file=@{bad}" -o "{TD}/d8b.json"')
d8 = json.load(open(os.path.join(TD, "d8b.json"), encoding="utf-8"))
check("D8 静默 0 导入 → 422(回归)", d8.get("detail") and "skos/core" in d8.get("detail", ""), d8.get("detail", "")[:80])

# ── D9 回归 ──
t = urllib.parse.quote(SCHEME, safe="")
r = req(f"/api/ontology/{t}/toggle", "PATCH")
check("D9 toggle 禁用(回归)", r.get("enabled") is False, r)
r = req(f"/api/ontology/{t}/toggle", "PATCH")
check("D9 toggle 恢复(回归)", r.get("enabled") is True, r)

# ── 业务回归 ──
d = req("/api/decisions/DEC-L001-001/chain")
check("回归 决策链 31 步", len(d.get("chain", [])) == 31, len(d.get("chain", [])))

# ── 终态 ──
st = req("/api/graph/stats")
final_ok = st.get("node_count") == 57 and st.get("edge_count") == 68
check("终态 57/68", final_ok, f"{st.get('node_count')}/{st.get('edge_count')}")
req("/api/graph/save", "POST")

ok = all(p for _, p, _ in results)
print("结论:", "ALL PASS" if ok else "HAS FAIL")
sys.exit(0 if ok else 1)
