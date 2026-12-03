# -*- coding: utf-8 -*-
"""K6-C1 回归:软删(闭窗)必须跨保存/重启存活;未来时间窗不得误杀。

复现历史缺陷:retract → save_to_file → 重新 from_file 后,
_retractions 内存记录丢失,已删数据在活跃视图复活。
根修:window_closed 统一谓词(context_graph.is_retracted 兜底读窗)。
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from semantica.explorer.session import GraphSession  # noqa: E402


def main() -> int:
    tmp = tempfile.mkdtemp()
    gf = os.path.join(tmp, "g.json")
    shutil.copyfile(
        os.path.join(os.path.dirname(__file__), "..", "explorer_e2e_test_graph.json"), gf
    )

    s1 = GraphSession.from_file(gf)
    s1.graph.retract_node("alice", reason="k6-restart-regression")
    # 未来时间窗:合法业务窗口,不是软删
    s1.graph.add_node("future-guy", "entity", content="x", valid_until="2099-01-01T00:00:00")
    s1.graph.save_to_file(gf)

    s2 = GraphSession.from_file(gf)
    checks = [
        ("重启后 is_retracted(alice)", s2.graph.is_retracted("alice") is True),
        (
            "重启后活跃视图不含 alice",
            all(n.get("id") != "alice" for n in s2.get_nodes(skip=0, limit=999)[0]),
        ),
        ("未来时间窗节点 is_retracted=False", s2.graph.is_retracted("future-guy") is False),
        (
            "重启后未来窗节点仍在活跃视图",
            any(n.get("id") == "future-guy" for n in s2.get_nodes(skip=0, limit=999)[0]),
        ),
    ]
    ok = True
    for name, passed in checks:
        print(("PASS" if passed else "FAIL") + " - " + name)
        ok = ok and passed
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
