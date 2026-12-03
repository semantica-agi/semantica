# -*- coding: utf-8 -*-
"""K11 SKOS 修复验证:D2/D8/D5/D10/D9/D1/D6 运行态全检(自建自清,不污染基线)。"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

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


# ── 迁移态 ──
st = req("/api/graph/stats")
check("迁移态 57/68", st.get("node_count") == 57 and st.get("edge_count") == 68,
      f"{st.get('node_count')}/{st.get('edge_count')}")
schemes = req("/api/vocabulary/schemes")
check("P2 schemes(新方案 id)", len(schemes) == 1 and schemes[0]["uri"] == SCHEME,
      [(s.get("label"), s.get("uri", "")[:30]) for s in schemes])
cons = req(f"/api/vocabulary/concepts?scheme={urllib.parse.quote(SCHEME, safe='')}")
labels = [c.get("pref_label") for c in cons]
check("P2 concepts 7 个+清洁标签(D3)", len(cons) == 7 and "设备" in labels, labels)
hier = req(f"/api/vocabulary/hierarchy?scheme={urllib.parse.quote(SCHEME, safe='')}")
check("P2 hierarchy 7 roots", len(hier) == 7, len(hier))

# ── D2 防护 ──
r = req("/api/vocabulary/import-from-ontology", "POST", {"ontology_uri": SCHEME})
check("D2 显式 skos 方案 URI → 422", r.get("_status") == 422, r.get("_body", "")[:100])

# ── D8 静默 0 导入守卫 ──
bad = os.path.join(TD, "badns.ttl")
with open(bad, "w", encoding="utf-8") as f:
    f.write('@prefix skos: <http://www.w3.org/2004/02/skos-core#> .\n<http://x/1> a skos:Concept .')
    f.flush()
os.system(f'curl -s -m 10 -X POST "{B}/api/vocabulary/import" -F "file=@{bad}" -o "{TD}/d8.json"')
d8 = json.load(open(os.path.join(TD, "d8.json"), encoding="utf-8"))
check("D8 错误命名空间 → 422 带提示", d8.get("_status") == 422 and "skos/core" in d8.get("_body", ""), d8.get("_body", "")[:90])

# ── D5 match 边保留 ──
t11 = os.path.join(TD, "t11.ttl")
r = req("/api/vocabulary/import", "POST", {})  # 占位
os.system(f'curl -s -m 15 -X POST "{B}/api/vocabulary/import" -F "file=@{t11}" -o "{TD}/d5.json"')
d5 = json.load(open(os.path.join(TD, "d5.json"), encoding="utf-8"))
edges = req("/api/graph/edges?limit=2000").get("edges", [])
t11_edges = [e for e in edges if "vocab2" in str(e.get("source", "")) + str(e.get("target", ""))]
types = {str(e.get("type")) for e in t11_edges}
check("D5 exactMatch 导入保留", "skos:exactMatch" in types and d5.get("nodes_added", 0) >= 2,
      sorted(t for t in types if t.startswith("skos")))

# ── D6 读侧闭环:POST 对齐 → concept match 字段 ──
al = req("/api/ontology/alignments", "POST", {
    "source_uri": "http://test.example/vocab2/m1", "target_uri": "http://ext.example/x1",
    "relation": "skos:exactMatch", "confidence": 0.9})
concept = req(f"/api/ontology/skos/concept/{urllib.parse.quote('http://test.example/vocab2/m1', safe='')}")
check("D6 对齐并入 concept match 字段", concept.get("exact_match") == ["http://ext.example/x1"],
      concept.get("exact_match"))

# ── D10 skos 删除软删+恢复 ──
m1 = urllib.parse.quote("http://test.example/vocab2/m1", safe="")
r = req(f"/api/instances/node/{m1}", "DELETE")
check("D10 skos 删除→软删 retracted", r.get("status") == "retracted", r)
rec = req("/api/recycle/summary")
check("D10 回收站 instances≥1", (rec.get("instances") or 0) >= 1, rec)
r = req(f"/api/instances/node/{m1}/restore", "POST")
check("D10 软删可恢复", r.get("status") == "restored", r)

# ── D9 隐式条目 toggle ──
t = urllib.parse.quote(SCHEME, safe="")
r = req(f"/api/ontology/registry/{t}/toggle", "PATCH")
check("D9 隐式条目 toggle 物化禁用", r.get("enabled") is False, r)
r = req(f"/api/ontology/registry/{t}/toggle", "PATCH")
check("D9 再切回启用", r.get("enabled") is True, r)

# ── D1 计数修复:registry concept_count + skos/schemes ──
reg = req("/api/ontology/registry")
mes_entry = [e for e in reg if e.get("uri") == MES]
check("D1 registry MES concept_count=7", bool(mes_entry) and mes_entry[0].get("concept_count") == 7,
      [(e.get("name"), e.get("concept_count")) for e in reg])
sk = req("/api/ontology/skos/schemes")
check("D1 skos/schemes concept_count=7", any(s.get("concept_count") == 7 for s in sk),
      [(s.get("title"), s.get("concept_count")) for s in sk])

# ── 清理:删除 D5/D6 测试概念(m1 等 vocab2 残留)──
left = req(f"/api/vocabulary/concepts?scheme={urllib.parse.quote(SCHEME, safe='')}")
# vocab2 残留节点删除(m1 已恢复为活跃)
r = req(f"/api/instances/node/{m1}", "DELETE")
print("清理 vocab2/m1(软删,留在回收站可恢复):", r.get("status"))

# ── 终态 ──
st = req("/api/graph/stats")
print(f"终态 stats: {st.get('node_count')}/{st.get('edge_count')}")

ok = all(p for _, p, _ in results)
print("结论:", "ALL PASS" if ok else "HAS FAIL")
sys.exit(0 if ok else 1)
