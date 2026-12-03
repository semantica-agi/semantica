# -*- coding: utf-8 -*-
"""K11 SKOS 修复验证第二轮:D9/D10-restore/D5-文件内 match/D8(断言修正)/回归守卫。"""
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


# ── D5(修正): 文件内 match 边保留 ──
os.system(f'curl -s -m 15 -X POST "{B}/api/vocabulary/import" -F "file=@{TD}/t11b.ttl" -o "{TD}/d5b.json"')
d5b = json.load(open(os.path.join(TD, "d5b.json"), encoding="utf-8"))
edges = req("/api/graph/edges?limit=2000").get("edges", [])
m2 = [e for e in edges if "vocab3/m2" in str(e.get("source", ""))]
check("D5 文件内 exactMatch 保留", any(e.get("type") == "skos:exactMatch" for e in m2),
      [(str(e.get("type")), str(e.get("target"))[-4:]) for e in m2])

# ── D6 读侧闭环(对齐存储 match 字段)──
al = req("/api/ontology/alignments", "POST", {
    "source_uri": "http://test.example/vocab3/m2", "target_uri": "http://ext.example/y1",
    "relation": "skos:exactMatch", "confidence": 0.9})
concept = req(f"/api/ontology/skos/concept/{urllib.parse.quote('http://test.example/vocab3/m2', safe='')}")
check("D6 对齐并入 concept exact_match", concept.get("exact_match") == ["http://ext.example/y1"],
      concept.get("exact_match"))

# ── D10 软删→恢复(URI 型 id,修复后 :path 路由)──
m3 = urllib.parse.quote("http://test.example/vocab3/m3", safe="")
r = req(f"/api/instances/node/{m3}", "DELETE")
check("D10 skos 删除→软删", r.get("status") == "retracted", r)
r = req(f"/api/instances/node/{m3}/restore", "POST")
check("D10 URI 型 id 恢复(:path 修复)", r.get("status") == "restored", r)

# ── D9 隐式条目 toggle ──
t = urllib.parse.quote(SCHEME, safe="")
r = req(f"/api/ontology/registry/{t}/toggle", "PATCH")
check("D9 隐式条目 toggle 物化禁用", r.get("enabled") is False, r)
r = req(f"/api/ontology/registry/{t}/toggle", "PATCH")
check("D9 再切回启用", r.get("enabled") is True, r)

# ── 回归守卫:业务决策链 + 词汇桥 ──
d = req("/api/decisions/DEC-L001-001/chain")
check("回归 决策链 31 步", len(d.get("chain", [])) == 31, len(d.get("chain", [])))
cons = req(f"/api/vocabulary/concepts?scheme={urllib.parse.quote(SCHEME, safe='')}")
check("回归 MES 桥 7 概念", len(cons) == 7, len(cons))

# ── 清理本轮测试残留(vocab3 方案+概念+对齐)──
aligns = req("/api/ontology/alignments")
for a in aligns:
    if "vocab3" in str(a.get("source_uri", "")):
        aid = urllib.parse.quote(a.get("id", ""), safe="")
        req(f"/api/ontology/alignments?id={aid}", "DELETE")
for nid in ["http://test.example/vocab3/m2", "http://test.example/vocab3/m3", "http://test.example/vocab3/s1"]:
    req(f"/api/instances/node/{urllib.parse.quote(nid, safe='')}", "DELETE")

st = req("/api/graph/stats")
print(f"清理后 stats: {st.get('node_count')}/{st.get('edge_count')}")
ok = all(p for _, p, _ in results)
print("结论:", "ALL PASS" if ok else "HAS FAIL")
sys.exit(0 if ok else 1)
