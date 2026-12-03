# -*- coding: utf-8 -*-
"""第五轮:统一 URL 编码 + frontmatter id。"""
import json, urllib.request, urllib.error, io
from urllib.parse import quote

BASE = "http://127.0.0.1:8000"
out = io.open("docs/plans/_cov4c_evidence.txt", "w", encoding="utf-8")
PASS = FAIL = 0

def req(method, path, body=None, expect=200, label=None):
    global PASS, FAIL
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                               method=method, headers={"Content-Type": "application/json"})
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

COV_URI = "http://x/cov-onto2#ontology"
COV_ENC = quote(COV_URI, safe="")  # 全编码

W("## 批2 收尾:编码修正后的 cov-onto2 生命周期")
req("GET", f"/api/ontology/graph?uri={COV_ENC}", label="graph cov-onto2(编码)")
req("PATCH", f"/api/ontology/{COV_ENC}/toggle", label="toggle 禁用")
code, reg = req("GET", "/api/ontology/registry", label="registry 状态复查")
state = next((e.get("status") for e in (reg or []) if e.get("uri") == COV_URI), "未找到")
W(f"  toggle 后 status: {state}")
req("PATCH", f"/api/ontology/{COV_ENC}/toggle", label="toggle 恢复")
req("POST", f"/api/ontology/{COV_ENC}/refresh", label="refresh")
req("DELETE", f"/api/ontology/{COV_ENC}", label="DELETE cov-onto2 清理")
code, reg2 = req("GET", "/api/ontology/registry", label="registry 清理复查")
W(f"  cov-onto2 残留: {any(e.get('uri') == COV_URI for e in (reg2 or []))}")

W("## 批3 收尾:causal-distance 归类 + markdown frontmatter(id)")
req("GET", "/api/decisions/causal-distance?source=COV-DEC-1&target=L001", expect=200, label="causal-distance 200(空链报告,决策节点已清)")
code, md = req("GET", "/api/markdown/context-node/L001", label="markdown GET")
rev = (md or {}).get("revision")
orig = (md or {}).get("body", "")
if rev:
    fm = "---\nid: L001\ntitle: COV\n---\n\n覆盖测试正文\n"
    req("PUT", "/api/markdown/context-node/L001", {"markdown": fm, "expected_revision": rev}, label="markdown PUT(id frontmatter)")
    code, md2 = req("GET", "/api/markdown/context-node/L001", label="回读")
    W(f"  回读含 COV: {'覆盖测试正文' in (md2 or {}).get('body','')}")
    restore = orig if orig.startswith("---") else "---\nid: L001\ntitle: L001\n---\n\n" + orig
    req("PUT", "/api/markdown/context-node/L001", {"markdown": restore, "expected_revision": (md2 or {}).get("revision")}, label="markdown 恢复")

W(f"\n== 第五轮汇总: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"PASS={PASS} FAIL={FAIL}")
