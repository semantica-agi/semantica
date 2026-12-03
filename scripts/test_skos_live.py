# -*- coding: utf-8 -*-
"""SKOS 修复终验(运行态,自包含)。"""
import json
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


st = req("/api/graph/stats")
check("终态 57/68", st.get("node_count") == 57 and st.get("edge_count") == 68,
      f"{st.get('node_count')}/{st.get('edge_count')}")
schemes = req("/api/vocabulary/schemes")
check("P2 方案(独立 id)", len(schemes) == 1 and schemes[0]["uri"] == SCHEME,
      [(s.get("label"), s.get("uri", "")[:35]) for s in schemes])
cons = req(f"/api/vocabulary/concepts?scheme={urllib.parse.quote(SCHEME, safe='')}")
labels = [c.get("pref_label") for c in cons]
check("P2 概念 7+清洁标签(D3)", len(cons) == 7 and "设备" in labels and not any("((" in l for l in labels), labels)
reg = req("/api/ontology/registry")
mes_e = [e for e in reg if e.get("uri") == MES]
check("D1 registry MES concept_count=7(单条目)", len(mes_e) == 1 and mes_e[0].get("concept_count") == 7,
      [(e.get("name"), e.get("concept_count"), e.get("enabled")) for e in reg])
check("D1 重复卡片消除", len([e for e in reg if e.get("name") == "MES/WMS 智能调查本体"]) == 1,
      len(reg))
sk = req("/api/ontology/skos/schemes")
check("D1 skos/schemes count=7", any(s.get("concept_count") == 7 for s in sk),
      [(s.get("title"), s.get("concept_count")) for s in sk])
r = req("/api/vocabulary/import-from-ontology", "POST", {"ontology_uri": SCHEME})
# 清理后语义:skos-scheme URI 不在注册表 → 404 拒桥(结构闭合);类型守卫 422 为纵深防线
check("D2 skos 方案 URI 拒桥(404/422)", r.get("_status") in (404, 422), r.get("_body", "")[:90])
# D9 修复后语义:方案节点并入本体条目(D1),注册表仅本体条目可 toggle——
# 用 MES 本体条目回归 toggle;隐式本体条目物化逻辑由代码覆盖(D9 修复保留)
r = req(f"/api/ontology/{urllib.parse.quote(MES, safe='')}/toggle", "PATCH")
check("D9 本体条目 toggle 禁用", r.get("enabled") is False, r)
r = req(f"/api/ontology/{urllib.parse.quote(MES, safe='')}/toggle", "PATCH")
check("D9 本体条目 toggle 恢复", r.get("enabled") is True, r)
d = req("/api/decisions/DEC-L001-001/chain")
check("回归 决策链 31 步", len(d.get("chain", [])) == 31, len(d.get("chain", [])))

ok = all(p for _, p, _ in results)
print("结论:", "ALL PASS" if ok else "HAS FAIL")
sys.exit(0 if ok else 1)
