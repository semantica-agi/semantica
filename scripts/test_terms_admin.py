"""Type-layer term-node admin smoke test (demo-form 词条 CRUD).

Run: python scripts/test_terms_admin.py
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
    tmp = tempfile.mkdtemp(prefix="termsadm_")
    graph_file = os.path.join(tmp, "graph.json")
    shutil.copyfile(SRC, graph_file)
    session = GraphSession.from_file(graph_file)
    with TestClient(create_app(session=session)) as client:
        # 1) demo 种类种子已在启动时注册
        kinds = {k["key"]: k for k in client.get("/api/meta/kinds").json()}
        for key in ("class", "rel", "rule", "action", "playbook"):
            assert key in kinds, f"missing seed kind {key}"
        assert kinds["class"]["name"] == "业务对象(类)", kinds["class"]
        assert kinds["rule"]["color"] == "#f59e0b", kinds["rule"]
        assert kinds["rule"]["properties_count"] == 4, kinds["rule"]

        # 2) 新建词条(K11-D1 设计变更):camelCase 名按「关系词条」处理
        #    (建 owl:ObjectProperty),PascalCase 名仍为类词条
        r = client.post("/api/ontology/term-node",
                        json={"kind": "class", "name": "lot", "label": "批次"})
        assert r.status_code == 200 and r.json()["type"] == "owl:ObjectProperty", r.text
        r = client.post("/api/ontology/term-node",
                        json={"kind": "class", "name": "Lot", "label": "批次",
                              "comment": "Q-Time 调查的批次锚点"})
        assert r.status_code == 200, r.text
        node = client.get("/api/instances/node/Lot").json()
        assert node["type"] == "owl:Class" and node["content"] == "批次", node
        assert node["properties"]["meta_domain"] == "class", node
        assert node["properties"]["rdfs:comment"] == "Q-Time 调查的批次锚点", node

        # 3) 关系词条:camelCase 校验 + domain/range
        r = client.post("/api/ontology/term-node",
                        json={"kind": "rel", "name": "followFlow", "label": "遵循流程",
                              "domain": "Lot", "range": "Flow"})
        assert r.status_code == 200, r.text
        prop = client.get("/api/ontology/term/followFlow").json()
        assert prop["properties"]["domain"] == "Lot", prop
        assert prop["properties"]["range"] == "Flow", prop

        # 4) 重复名 409(词条/业务对象共用命名空间)
        r = client.post("/api/ontology/term-node", json={"kind": "class", "name": "Lot"})
        assert r.status_code == 409, r.text

        # 5) 编辑词条:中文名/定义/字段值增删
        r = client.patch("/api/ontology/term-node/Lot",
                         json={"label": "批次 Lot", "fields": {"使用域": "当前 Lot 的全部工序", "ghost": None}})
        assert r.status_code == 200, r.text
        node = client.get("/api/instances/node/Lot").json()
        assert node["content"] == "批次 Lot", node
        assert node["properties"]["使用域"] == "当前 Lot 的全部工序", node
        assert "ghost" not in node["properties"], node

        # 6) 删除词条 = retract 软删(回收站):节点仍在,活跃集排除。
        #    时间窗为闭区间 [from, until],Windows 时钟粒度 ~15ms,窗口刚闭时
        #    now<=end 仍判活跃——等待跨过粒度再断言(与引擎语义一致)
        import time as _time
        r = client.delete("/api/ontology/term-node/followFlow")
        assert r.status_code == 200 and r.json()["status"] == "retracted", r.text
        assert session.get_node("followFlow") is not None, "retract must not hard-delete"
        deadline = _time.time() + 1.0
        while _time.time() < deadline:
            active = [x["id"] for x in session.get_active_nodes(node_type="owl:ObjectProperty")]
            if "followFlow" not in active:
                break
            _time.sleep(0.02)
        assert "followFlow" not in active, "retracted term still active"

        # 7) 未知种类 404 / 未知词条 404
        assert client.post("/api/ontology/term-node",
                           json={"kind": "ghost", "name": "X"}).status_code == 404
        assert client.patch("/api/ontology/term-node/Nope",
                            json={"label": "x"}).status_code == 404
        assert client.delete("/api/ontology/term-node/Nope").status_code == 404

        # 9) 回收站恢复/彻底删除端点
        r = client.post("/api/ontology/term-node", json={"kind": "class", "name": "TmpR", "label": "回收测试"})
        assert r.status_code == 200, r.text
        assert client.delete("/api/ontology/term-node/TmpR").status_code == 200
        r = client.post("/api/ontology/term-node/TmpR/restore")
        assert r.status_code == 200 and r.json()["status"] == "restored", r.text
        got = client.get("/api/instances/node/TmpR").json()
        assert not got.get("valid_until"), got
        assert client.post("/api/ontology/term-node/TmpR/restore").json()["status"] == "active"
        assert client.delete("/api/ontology/term-node/TmpR/purge").status_code == 200
        assert client.get("/api/instances/node/TmpR").status_code == 404

        shutil.rmtree(tmp, ignore_errors=True)
        print("ALL TERMS-ADMIN CHECKS PASSED")
        return 0


if __name__ == "__main__":
    sys.exit(main())
