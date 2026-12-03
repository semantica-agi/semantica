"""K8: 全局回收站聚合端点——词条/业务对象/关系/种类 四类已删数据一览。

数据源:
- 词条   = meta._recycled_term_nodes(闭窗 owl:* 节点,与类型层回收站同源)
- 业务对象 = get_nodes(include_inactive=True) 中非 owl 且已闭窗的节点
- 关系   = 全量边中 valid_until 已闭窗者(边对象 retract 后保留在图内)
- 种类   = meta 侧车 "deleted" 墓碑段(K8 种类软删)
恢复/彻底删除走各域既有端点(restore/purge),本模块只做只读聚合。
"""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends

from ..dependencies import get_session
from ..session import GraphSession
from .meta import _recycled_term_nodes
from ...context.context_graph import window_closed

logger = __import__("logging").getLogger(__name__)

router = APIRouter(tags=["Recycle"])


@router.get("/api/recycle")
async def recycle_bin(
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """聚合四类已删数据(恢复/彻底删除请调各域端点)。"""
    from .meta import _DELETED_TEMPLATES

    # 词条(含关系词条——owl:Class/ObjectProperty 等闭窗节点)
    terms = _recycled_term_nodes(session)

    # 业务对象(非 owl: 前缀、已闭窗的节点)
    instances: List[Dict[str, Any]] = []
    nodes, _ = session.get_nodes(skip=0, limit=1_000_000, include_inactive=True)
    for n in nodes:
        ntype = str(n.get("type") or "")
        if ntype.startswith("owl:"):
            continue
        if not window_closed(n.get("valid_until")):
            continue
        instances.append({
            "id": n.get("id"),
            "type": ntype,
            "content": n.get("content") or n.get("id"),
            "deleted_at": n.get("valid_until"),
        })

    # 关系(valid_until 已闭窗的边)
    edges: List[Dict[str, Any]] = []
    all_edges, _ = session.get_edges(skip=0, limit=1_000_000)
    for e in all_edges:
        if not window_closed(e.get("valid_until")):
            continue
        edges.append({
            "id": e.get("id"),
            "type": e.get("type"),
            "source": e.get("source"),
            "target": e.get("target"),
            "deleted_at": e.get("valid_until"),
        })

    # 种类(墓碑)
    from .meta import _domains
    kinds: List[Dict[str, Any]] = []
    for key, record in sorted(_DELETED_TEMPLATES.items()):
        kinds.append({
            "id": key,
            "name": record.get("name") or key,
            "deleted_at": record.get("deleted_at"),
            "cascaded_terms": record.get("cascaded_terms") or [],
        })

    return {
        "terms": terms,
        "instances": instances,
        "edges": edges,
        "kinds": kinds,
        "counts": {
            "terms": len(terms),
            "instances": len(instances),
            "edges": len(edges),
            "kinds": len(kinds),
            "total": len(terms) + len(instances) + len(edges) + len(kinds),
        },
    }


@router.get("/api/recycle/summary")
async def recycle_summary(
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """轻量计数(左栏徽标用)——只算数量,不搬明细。"""
    from .meta import _DELETED_TEMPLATES

    terms = _recycled_term_nodes(session)
    nodes, _ = session.get_nodes(skip=0, limit=1_000_000, include_inactive=True)
    instances = sum(
        1 for n in nodes
        if not str(n.get("type") or "").startswith("owl:")
        and window_closed(n.get("valid_until"))
    )
    all_edges, _ = session.get_edges(skip=0, limit=1_000_000)
    edges = sum(1 for e in all_edges if window_closed(e.get("valid_until")))

    return {
        "total": len(terms) + instances + edges + len(_DELETED_TEMPLATES),
        "terms": len(terms),
        "instances": instances,
        "edges": edges,
        "kinds": len(_DELETED_TEMPLATES),
    }
