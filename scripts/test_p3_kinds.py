"""P3 kinds smoke test: domain display metadata + PATCH/DELETE admin.

Run: python scripts/test_p3_kinds.py
"""
import os
import shutil
import sys
import tempfile

os.environ["SEMANTICA_ALLOW_ANONYMOUS"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402

SRC = os.path.join(os.path.dirname(__file__), "..", "explorer_e2e_test_graph.json")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="p3kinds_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # 1) index lists builtin domains with fallback display
        r = client.get("/api/meta/kinds")
        assert r.status_code == 200, r.text
        kinds = {k["key"]: k for k in r.json()}
        assert kinds["healthcare"]["builtin"] is True, kinds.get("healthcare")
        assert kinds["healthcare"]["name"] == "healthcare"  # 无 display 时回退 key
        assert isinstance(kinds["healthcare"]["property_names"], list)

        # 2) register custom kind with display meta
        r = client.post("/api/meta/domains", json={
            "domain": "p3rule", "classes": [{"name": "QTimeRule", "comment": "c"}],
            "properties": [{"name": "使用域"}, {"name": "阈值"}],
            "display": {"name": "调查规则 Rule", "description": "条件命中即触发", "color": "#f59e0b"},
        })
        assert r.status_code == 200 and r.json()["persisted"], r.text

        # 3) index reflects display + counts, builtin flag False
        kinds = {k["key"]: k for k in client.get("/api/meta/kinds").json()}
        rule = kinds["p3rule"]
        assert rule["name"] == "调查规则 Rule" and rule["color"] == "#f59e0b", rule
        assert rule["builtin"] is False and rule["properties_count"] == 2, rule
        assert rule["property_names"] == ["使用域", "阈值"], rule

        # 4) PATCH display + properties replace; classes untouched
        r = client.patch("/api/meta/domains/p3rule",
                         json={"description": "新说明", "properties": [{"name": "指标"}, {"name": "运算符"}, {"name": "阈值"}]})
        assert r.status_code == 200, r.text
        tpl = client.get("/api/meta/domains/p3rule").json()
        assert tpl["display"]["description"] == "新说明", tpl
        assert tpl["display"]["name"] == "调查规则 Rule", tpl  # 未传字段不动
        assert [p["name"] for p in tpl["properties"]] == ["指标", "运算符", "阈值"], tpl
        assert tpl["classes"][0]["name"] == "QTimeRule", tpl

        # 5) PATCH unknown domain -> 404; DELETE builtin -> 409
        assert client.patch("/api/meta/domains/ghost", json={"name": "x"}).status_code == 404
        r = client.delete("/api/meta/domains/healthcare")
        assert r.status_code == 409 and "内置" in r.json()["detail"], r.text

        # 6) DELETE custom ok, then gone from index
        assert client.delete("/api/meta/domains/p3rule").status_code == 200
        assert "p3rule" not in {k["key"] for k in client.get("/api/meta/kinds").json()}

        # 7) 全链路衔接:种类 → 发布 → 字段模板行 PATCH → 再发布 → 属性节点
        #    (domain=类名)→ 实例表单端点 → 实例落库。先发布空模板再补字段,
        #    同时验证「业务实例已占用的名字,发布让路」(防 add_node 覆盖踩踏)。
        r = client.post("/api/meta/domains", json={
            "domain": "incident", "classes": [{"name": "Incident", "comment": "安全事件"}],
            "properties": [],
            "display": {"name": "事件 Incident", "color": "#dc2626"},
        })
        assert r.status_code == 200, r.text
        r = client.post("/api/meta/ontology-from-domain",
                        json={"domain": "incident", "load_into_graph": True})
        data = r.json()
        assert data["nodes_added"] == 1 and data["properties_added"] == 0, data

        # 业务实例占用 "summary" 这个名字
        r = client.post("/api/instances/node",
                        json={"type": "Incident", "id": "summary", "content": "恰好同名的业务节点"})
        assert r.status_code == 200, r.text

        # 元层编辑:补字段模板行(2 行,其一与业务实例同名)
        r = client.patch("/api/meta/domains/incident",
                         json={"properties": [{"name": "severity", "domain": ["Incident"]}, {"name": "summary"}]})
        assert r.status_code == 200, r.text
        r = client.post("/api/meta/ontology-from-domain",
                        json={"domain": "incident", "load_into_graph": True})
        data = r.json()
        assert data["nodes_added"] == 1, data
        assert data["properties_added"] == 1, data
        assert data["properties_skipped"] == ["summary"], data
        # 业务节点未被覆盖成属性词条
        node = client.get("/api/instances/node/summary").json()
        assert node["type"] == "Incident", node
        # 属性节点带 domain + meta_domain 戳
        prop = client.get("/api/ontology/term/severity").json()
        assert prop["properties"]["domain"] == "Incident", prop
        assert prop["properties"]["meta_domain"] == "incident", prop
        # 实例表单端点按 domain 归组渲染(被跳过的 summary 不出现)
        form = client.get("/api/instances/form/Incident").json()
        assert {f["name"] for f in form["fields"]} == {"severity"}, form
        # 实例落库:模板字段值随实例存储
        r = client.post("/api/instances/node", json={
            "type": "Incident", "id": "INC-1", "content": "演示事件",
            "properties": {"severity": "high"}})
        assert r.status_code == 200, r.text
        node = client.get("/api/instances/node/INC-1").json()
        assert node["properties"]["severity"] == "high", node

        # 8) 重复发布幂等:severity 是属性词条可安全覆盖,summary 继续让路
        r = client.post("/api/meta/ontology-from-domain",
                        json={"domain": "incident", "load_into_graph": True})
        data = r.json()
        assert data["properties_skipped"] == ["summary"] and data["properties_added"] == 1, data
        node = client.get("/api/instances/node/summary").json()
        assert node["type"] == "Incident", node

        shutil.rmtree(tmp, ignore_errors=True)
        print("ALL P3-KINDS CHECKS PASSED")
        return 0


if __name__ == "__main__":
    sys.exit(main())
