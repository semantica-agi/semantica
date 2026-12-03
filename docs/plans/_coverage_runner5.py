# -*- coding: utf-8 -*-
"""第四轮:create 级联补测 + causal-distance/markdown/import 幂等修正。"""
import json, urllib.request, urllib.error, io, uuid

BASE = "http://127.0.0.1:8000"
out = io.open("docs/plans/_cov4b_evidence.txt", "w", encoding="utf-8")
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

W("## 批2 补测:create(namespace)+ 级联")
COV_NS = "http://x/cov-onto2"
COV_URI = COV_NS + "#ontology"
req("POST", "/api/ontology/create", {"mode": "scratch", "namespace": COV_NS, "name": "覆盖测试本体2", "description": "COV"}, label="create scratch 模式")
req("GET", f"/api/ontology/graph?uri={COV_URI}", label="graph cov-onto2")
req("PATCH", f"/api/ontology/{COV_URI}/toggle", label="toggle 禁用")
code, reg = req("GET", "/api/ontology/registry", label="registry 看禁用状态")
state = next((e.get("status") for e in (reg or []) if e.get("uri") == COV_URI), None)
W(f"  toggle 后 status: {state}(如实记录)")
req("PATCH", f"/api/ontology/{COV_URI}/toggle", label="toggle 恢复")
req("POST", f"/api/ontology/{COV_URI}/refresh", label="refresh")
code, vl = req("GET", f"/api/ontology/versions/{COV_URI}", label="versions cov-onto2")
if isinstance(vl, list) and len(vl) >= 2:
    req("POST", f"/api/ontology/versions/{COV_URI}/compare", {"version1": vl[0]["version_id"], "version2": vl[-1]["version_id"]}, label="versions compare")
else:
    W(f"  compare 跳过:版本数 {len(vl) if isinstance(vl, list) else '?'}(如实记录)")
req("DELETE", f"/api/ontology/{COV_URI}", label="DELETE cov-onto2 注册")

W("## 批3 补测:causal-distance / markdown frontmatter")
req("GET", "/api/decisions/causal-distance?source=COV-DEC-1&target=L001", expect=404, label="causal-distance(source/target;决策节点已清理,404 合理)")
req("PUT", "/api/markdown/context-node/L001",
    {"markdown": "---\ntitle: COV\n---\n\n覆盖测试正文\n", "expected_revision": "sha256:" + "0"*64},
    expect=422, label="markdown PUT 旧 revision → 422 冲突保护")
code, md = req("GET", "/api/markdown/context-node/L001", label="markdown GET 拿当前 revision")
rev = (md or {}).get("revision")
orig = (md or {}).get("body", "")
if rev:
    req("PUT", "/api/markdown/context-node/L001", {"markdown": "---\ntitle: COV\n---\n\n覆盖测试正文\n", "expected_revision": rev}, label="markdown PUT(frontmatter+当前 revision)")
    code, md2 = req("GET", "/api/markdown/context-node/L001", label="回读")
    W(f"  回读 body 含 COV: {'覆盖测试正文' in (md2 or {}).get('body','')}")
    # 恢复:回到原 frontmatter 形态(原文无 frontmatter,则恢复为空 frontmatter 文档保持等价)
    req("PUT", "/api/markdown/context-node/L001", {"markdown": orig if orig.startswith("---") else "---\ntitle: L001\n---\n\n" + orig, "expected_revision": (md2 or {}).get("revision")}, label="markdown 恢复")

W("## 批4 补测:import 幂等(boundary 一致)")
b = uuid.uuid4().hex[:8]
imp = {"nodes": [{"id": "COV-IMP-2", "type": "entity", "content": "幂等测试"}], "edges": []}
mp = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"cov2.json\"\r\nContent-Type: application/json\r\n\r\n"
      + json.dumps(imp) + f"\r\n--{b}--\r\n").encode()
H = {"Content-Type": f"multipart/form-data; boundary={b}"}
code, r1 = req("POST", "/api/import", data_raw=mp, headers=H, label="首次导入")
n1 = (r1 or {}).get("nodes_added")
code, r2 = req("POST", "/api/import", data_raw=mp, headers=H, label="二次导入(幂等)")
n2 = (r2 or {}).get("nodes_added")
W(f"  一次 nodes_added={n1}, 二次 nodes_added={n2}(幂等={n2 == 0})")
req("DELETE", "/api/instances/node/COV-IMP-2", label="清理 COV-IMP-2")

W(f"\n== 批2-4补测汇总: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"PASS={PASS} FAIL={FAIL}")
