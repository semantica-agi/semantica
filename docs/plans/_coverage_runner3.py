# -*- coding: utf-8 -*-
"""第三轮:编码修正(#→%23)+ 模型字段修正 + multipart。"""
import json, urllib.request, urllib.error, io, uuid

BASE = "http://127.0.0.1:8000"
out = io.open("docs/_coverage_evidence3.txt", "w", encoding="utf-8")
PASS = FAIL = 0

def req(method, path, body=None, expect=200, label=None, headers=None, data_raw=None):
    global PASS, FAIL
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else data_raw
    h = {"Content-Type": "application/json"}
    if headers: h.update(headers)
    r = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            code = resp.status
            try: bj = json.load(resp)
            except Exception: bj = None
    except urllib.error.HTTPError as e:
        code = e.code
        try: bj = json.load(e)
        except Exception: bj = None
    ok = (code == expect)
    PASS += ok; FAIL += (not ok)
    out.write(f"[{'PASS' if ok else 'FAIL'}] {method} {path[:100]} -> {code} (期望 {expect}) {label or ''}\n")
    return code, bj

def W(t): out.write(t + "\n")

W("## 第三轮:编码与契约修正")
ONTO = "http%3A%2F%2Fcowintech.cn%2Fontologies%2Fmes-investigation%23ontology"  # 编码后的 registry uri
LOT = "http%3A%2F%2Fcowintech.cn%2Fontologies%2Fmes-investigation%23ontology%2FLot"

req("GET", f"/api/ontology/graph?uri={ONTO}", label="ontology graph(#编码)")
req("GET", f"/api/ontology/entity/{LOT}", label="entity Lot(#编码全 URI)")
req("GET", f"/api/ontology/health?uri={ONTO}", label="health(#编码)")
req("GET", f"/api/ontology/shacl/shapes?uri={ONTO}", label="SHACL shapes(#编码)")
req("GET", "/api/ontology/skos/concepts?scheme=x", expect=405, label="ontology/skos/concepts 路径不存在(405=相邻DELETE路由,正确路径 /api/vocabulary/concepts)")

# temporal diff 补 to_time
req("GET", "/api/temporal/diff?node_id=L001&from_time=2026-01-01T00:00:00&to_time=2026-12-31T00:00:00", label="diff from+to")
# annotations 字段 content
code, ann = req("POST", "/api/annotations", {"node_id": "L001", "content": "覆盖测试批注"}, expect=201, label="创建批注(content 字段)")
ann_id = (ann or {}).get("annotation_id")
if ann_id:
    req("DELETE", f"/api/annotations/{ann_id}", expect=204, label="清理批注")
# vocabulary import multipart
boundary = "----cov" + uuid.uuid4().hex[:8]
mp = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"text\"\r\n\r\n"
      "@prefix skos: <http://www.w3.org/2004/02/skos/core#> . <http://x/cov1> a skos:Concept ; skos:prefLabel '覆盖概念' .\r\n"
      f"--{boundary}\r\nContent-Disposition: form-data; name=\"format\"\r\n\r\nturtle\r\n"
      f"--{boundary}--\r\n").encode()
req("POST", "/api/vocabulary/import", data_raw=mp, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    expect=200, label="import multipart(导入后 schemes 应含)")
code, sch = req("GET", "/api/vocabulary/schemes", label="import 后 schemes 复查")
W(f"  schemes 现状: {json.dumps(sch, ensure_ascii=False)[:200]}")

W(f"\n== 三轮汇总: PASS={PASS} FAIL={FAIL} ==")
out.close()
print(f"R3 PASS={PASS} FAIL={FAIL}")
