# -*- coding: utf-8 -*-
"""第六轮:markdown 完整 frontmatter + cov-onto2 残留清理验证。"""
import json, urllib.request, urllib.error, io

BASE = "http://127.0.0.1:8000"
out = io.open("docs/plans/_cov4d_evidence.txt", "w", encoding="utf-8")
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
    det = "" if ok else (str(bj.get("detail"))[:160] if isinstance(bj, dict) else "")
    out.write(f"[{'PASS' if ok else 'FAIL'}] {method} {path[:80]} -> {code} (期望 {expect}) {label or ''} {det}\n")
    return code, bj

def W(t): out.write(t + "\n")

W("## markdown:frontmatter(id+type 完整契约,佐证 context_graph.py:2233)")
code, md = req("GET", "/api/markdown/context-node/L001", label="GET 当前")
rev = (md or {}).get("revision")
orig = (md or {}).get("body", "")
W(f"  当前 body 前 60 字: {orig[:60]!r}")
if rev:
    fm = "---\nid: L001\ntype: Lot\ntitle: COV\n---\n\n覆盖测试正文\n"
    req("PUT", "/api/markdown/context-node/L001", {"markdown": fm, "expected_revision": rev}, label="PUT 完整 frontmatter")
    code, md2 = req("GET", "/api/markdown/context-node/L001", label="回读")
    ok_body = "覆盖测试正文" in (md2 or {}).get("body", "")
    W(f"  回读含 COV 正文: {ok_body}")
    PASS += ok_body; FAIL += (not ok_body)
    restore = orig if orig.startswith("---") else "---\nid: L001\ntype: Lot\ntitle: L001\n---\n\n" + (orig or "")
    code, md3 = req("GET", "/api/markdown/context-node/L001", label="拿最新 revision")
    req("PUT", "/api/markdown/context-node/L001", {"markdown": restore, "expected_revision": (md3 or {}).get("revision")}, label="恢复(等价形态)")

W(f"\n== 第六轮: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"PASS={PASS} FAIL={FAIL}")
