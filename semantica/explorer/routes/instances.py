"""P1: instance-layer CRUD and neighborhood subgraph for the admin UI.

Thin routes delegating to ContextGraph mutation primitives (add_node /
add_edge / retract / purge) so the existing mutation bridge (search-index sync
+ WS broadcast) and the atomic save endpoint keep working unchanged.

Behaviour notes (all verified against source, see docs/migration-mapping-v3):
- add_node is an overwrite-style upsert without concurrency control; clients
  that need optimistic locking should use /api/markdown (sha256 revision).
- add_edge auto-creates missing endpoint nodes as type "entity" — these routes
  pre-check endpoints and reject unknown ids to avoid silent orphans.
- retract = soft delete (closes valid_until + tombstone, recoverable);
  purge = hard delete. Both fire _emit_mutation → WS broadcast.
- Every write records a ProvenanceEntry (best effort; never blocks the write).
"""

import hashlib
import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..dependencies import get_session
from ..session import GraphSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Instances"])


class InstanceCreate(BaseModel):
    type: str
    id: Optional[str] = None
    content: Optional[str] = None
    properties: Dict[str, Any] = Field(default_factory=dict)
    valid_from: Optional[str] = None
    valid_until: Optional[str] = None


class InstanceUpdate(BaseModel):
    content: Optional[str] = None
    properties: Dict[str, Any] = Field(default_factory=dict)
    # Optional optimistic-concurrency token (markdown pattern): sha256 over the
    # normalized node dict as returned by GET. Omit for last-write-wins.
    expected_revision: Optional[str] = None


class EdgeCreate(BaseModel):
    source_id: str
    target_id: str
    edge_type: str
    weight: float = 1.0
    properties: Dict[str, Any] = Field(default_factory=dict)


class ReasonRequest(BaseModel):
    reason: Optional[str] = None
    # 可选乐观并发令牌(同 PATCH):删除类操作默认 LWW,传令牌则严格校验
    expected_revision: Optional[str] = None


class MutationResponse(BaseModel):
    status: str
    id: str
    revision: Optional[str] = None


def _node_revision(node: Dict[str, Any]) -> str:
    payload = json.dumps(node, sort_keys=True, ensure_ascii=False, default=str)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _check_revision(node: Dict[str, Any], expected: Optional[str]) -> None:
    """409 when the client pins a stale revision (markdown expected_revision
    pattern applied to property updates). Omitting the token = LWW."""
    if expected and expected != _node_revision(node):
        raise HTTPException(
            status_code=409,
            detail=f"Revision conflict: expected {expected}, current {_node_revision(node)}",
        )


def _track(session: GraphSession, entity_id: str, revision_type: str) -> None:
    """Best-effort provenance for admin writes; never blocks the mutation."""
    try:
        session.provenance_manager.track_entity(
            entity_id,
            source="explorer-admin",
            entity_type="instance",
            agent_id="explorer-admin",
            revision_type=revision_type,
            raise_on_error=False,
        )
    except Exception:  # noqa: BLE001
        logger.debug("provenance tracking failed for %s", entity_id, exc_info=True)


def _require_node(session: GraphSession, node_id: str) -> Dict[str, Any]:
    node = session.get_node(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail=f"Node not found: {node_id}")
    return node


def _check_type_exists(session: GraphSession, node_type: str) -> None:
    """The type must exist as published ontology evidence in the graph:
    either already used as a node type, or published via the type layer
    (proposal publish writes owl:Class nodes whose local name is the type)."""
    stats = session.get_stats()
    if node_type in (stats.get("node_types") or {}):
        return
    for cls in session.iter_nodes(node_type="owl:Class"):
        local = str(cls.get("id", "")).rsplit("/", 1)[-1].rsplit("#", 1)[-1]
        props = cls.get("properties") or {}
        if node_type in (local, cls.get("id"), cls.get("content"), props.get("rdfs:label")):
            return
    raise HTTPException(
        status_code=422,
        detail=(
            f"Unknown node type '{node_type}'. Publish it in the type layer "
            f"(ontology) first, then create instances of it."
        ),
    )


def _local_name(ref: str) -> str:
    return str(ref).rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def _instance_form_fields(session: GraphSession, node_type: str) -> List[Dict[str, Any]]:
    """按 props.domain == node_type 归组的属性约束(元层约束模具 → 表单/校验同源)。"""
    from .meta import _CONSTRAINT_KEYS

    fields: List[Dict[str, Any]] = []
    for prop_type, kind in (("owl:ObjectProperty", "object"),
                            ("owl:DatatypeProperty", "data")):
        for node in session.iter_nodes(node_type=prop_type):
            props = node.get("properties") or {}
            domain = props.get("domain")
            if domain is None or _local_name(str(domain)) != _local_name(node_type):
                continue
            fields.append({
                "uri": node.get("id"),
                "name": node.get("content") or _local_name(str(node.get("id") or "")),
                "label": props.get("rdfs:label") or node.get("content")
                         or _local_name(str(node.get("id") or "")),
                "kind": kind,
                "range": props.get("range"),
                "constraints": {k: props[k] for k in _CONSTRAINT_KEYS if k in props},
            })
    return fields


def _ensure_object_relation_edges(
    session: GraphSession, node_id: str, node_type: str, props: Dict[str, Any]
) -> None:
    """K11-D2: 模具 object 字段落**真实关系边**(修复悬空字符串静默满足约束)。
    edge_type 取属性词条 uri 的 local name(与存量边命名约定一致);幂等跳重复;
    失败不阻断主流程。收缩版语义(K11 终审修正):object 字段值不做存在性
    硬校验(mes 惯例允许字面量取值),悬空引用容忍为字面量属性——彻底治理
    (「引用 vs 字面量」可区分语义)登记后续增强。"""
    try:
        for f in _instance_form_fields(session, node_type):
            if f.get("kind") != "object":
                continue
            target = _local_name(str(props.get(f.get("name") or "") or "").strip())
            if not target or session.get_node(target) is None:
                continue
            edge_type = _local_name(str(f.get("uri") or "")) or (f.get("name") or "")
            existing, _ = session.get_edges(skip=0, limit=1_000_000)
            if any(
                e.get("source") == node_id and e.get("target") == target
                and str(e.get("type", "")).lower() == edge_type.lower()
                for e in existing
            ):
                continue
            session.graph.add_edge(node_id, target, edge_type, weight=1.0)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "object relation edge ensure failed for %s", node_id, exc_info=True
        )


def _validate_template_constraints(
    session: GraphSession, node_type: str, props: Dict[str, Any]
) -> None:
    """K5-断点3: 后端执行模具约束(创建/编辑对称;与前端表单同源数据)。
    v3 校验契约「创建与编辑对称校验」+ demo 反面「编辑零校验」的闭环。"""
    import re as _re

    errors: List[str] = []
    for f in _instance_form_fields(session, node_type):
        c = f.get("constraints") or {}
        fname = f.get("name") or ""
        label = f.get("label") or fname
        val = props.get(fname)
        required = c.get("required")
        one_of = c.get("one_of")
        pattern = c.get("pattern")
        empty = val is None or (isinstance(val, str) and not val.strip())
        # K11-D2(收缩版): object 字段不做存在性硬拦截——mes 惯例允许字面量取值
        # (如 severity=high),硬 422 误伤字面量用法(test_p3_kinds 实证);改为落库后
        # _ensure_object_relation_edges 尽力补真实边(引用存在时),悬空字符串场景的
        # 彻底治理登记为后续增强(需「引用 vs 字面量」可区分语义)
        # K10-M4b: 消费端护栏——非法 pattern 不再 500,而是作为校验错误可见
        if pattern is not None and (not isinstance(pattern, str) or len(pattern) > 200):
            errors.append(f"{label} 的 pattern 配置无效,请联系管理员修正模具")
            continue
        if required and empty:
            errors.append(f"{label} 必填")
            continue
        if empty:
            continue
        if one_of and str(val) not in [str(x) for x in one_of]:
            errors.append(f"{label} 值须为 {'/'.join(str(x) for x in one_of)} 之一")
        if pattern and val is not None and len(str(val)) <= 2000:
            try:
                if not _re.match(str(pattern), str(val)):
                    errors.append(f"{label} 不匹配格式 {pattern}")
            except _re.error:
                errors.append(f"{label} 的 pattern 配置无效,请联系管理员修正模具")
    if errors:
        raise HTTPException(status_code=422, detail="约束校验失败: " + "; ".join(errors))


@router.get("/api/instances/form/{node_type}")
async def get_instance_form(
    node_type: str,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """字段模板:按 props.domain == node_type 归组的属性约束(元层约束模具 →
    实例创建表单)。无模板属性时返回空列表,前端退回自由属性行。"""
    _check_type_exists(session, node_type)
    return {"type": node_type, "fields": _instance_form_fields(session, node_type)}


@router.post("/api/instances/node", response_model=MutationResponse)
async def create_instance(
    body: InstanceCreate,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    _check_type_exists(session, body.type)
    node_id = body.id or f"{body.type}-{uuid.uuid4().hex[:8]}"
    if session.get_node(node_id) is not None:
        raise HTTPException(status_code=409, detail=f"Node id already exists: {node_id}")
    props = dict(body.properties)
    # reserved keys collide with add_node kwargs / node fields (verified V2:
    # client-supplied "content" caused a 500 TypeError)
    for reserved in ("content", "id", "type", "valid_from", "valid_until", "inferred", "rule_id", "rule_name"):
        props.pop(reserved, None)
    if body.valid_from:
        props["valid_from"] = body.valid_from
    if body.valid_until:
        props["valid_until"] = body.valid_until
    _validate_template_constraints(session, body.type, props)
    ok = session.graph.add_node(node_id, body.type, content=body.content or node_id, **props)
    if not ok:
        raise HTTPException(status_code=500, detail="add_node returned False")
    # K11-D2: object 字段自动落真实关系边
    _ensure_object_relation_edges(session, node_id, body.type, props)
    _track(session, node_id, "create")
    return MutationResponse(status="created", id=node_id,
                            revision=_node_revision(session.get_node(node_id)))


@router.get("/api/instances/node/{node_id:path}")
async def get_instance(
    node_id: str,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    node = _require_node(session, node_id)
    return {**node, "revision": _node_revision(node)}


@router.patch("/api/instances/node/{node_id:path}", response_model=MutationResponse)
async def update_instance(
    node_id: str,
    body: InstanceUpdate,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    existing = _require_node(session, node_id)
    _check_revision(existing, body.expected_revision)
    merged = dict(existing.get("properties") or {})
    merged.update(body.properties)
    # strip reserved keys: temporal fields are first-class node fields and
    # content is passed explicitly (normalize_node keeps it inside properties)
    # K3 监察建议:PATCH 同步补推理保留字(防手填 inferred/rule_id 复现自隐藏)
    for reserved in ("content", "valid_from", "valid_until",
                     "inferred", "rule_id", "rule_name"):
        merged.pop(reserved, None)
    content = body.content if body.content is not None else existing.get("content")
    valid_from = existing.get("valid_from")
    valid_until = existing.get("valid_until")
    # overwrite-style upsert (no revision token on this path yet — the markdown
    # endpoint remains the optimistic-concurrency path for node bodies)
    _validate_template_constraints(session, existing["type"], merged)
    session.graph.add_node(node_id, existing["type"], content=content or node_id,
                           valid_from=valid_from, valid_until=valid_until, **merged)
    # K11-D2: object 字段自动落真实关系边(编辑对称)
    _ensure_object_relation_edges(session, node_id, existing["type"], merged)
    _track(session, node_id, "update")
    return MutationResponse(status="updated", id=node_id,
                            revision=_node_revision(session.get_node(node_id)))


@router.post("/api/instances/node/{node_id:path}/retract", response_model=MutationResponse)
async def retract_instance(
    node_id: str,
    body: Optional[ReasonRequest] = None,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    _require_node(session, node_id)
    if body and body.expected_revision:
        _check_revision(session.get_node(node_id), body.expected_revision)
    reason = body.reason if body and body.reason else "retracted via admin UI"
    if not session.graph.retract_node(node_id, reason=reason):
        raise HTTPException(status_code=409, detail=f"Retract failed for: {node_id}")
    _track(session, node_id, "retract")
    return MutationResponse(status="retracted", id=node_id)


@router.delete("/api/instances/node/{node_id:path}", response_model=MutationResponse)
async def purge_instance(
    node_id: str,
    expected_revision: Optional[str] = Query(None),
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    current = _require_node(session, node_id)
    _check_revision(current, expected_revision)
    # K11-D10: SKOS 节点(词汇数据)删除改软删——进回收站可恢复,杜绝误删不可恢复
    if str(current.get("type", "")).startswith("skos:"):
        if session.graph.is_retracted(node_id):
            return MutationResponse(status="retracted", id=node_id)  # 幂等:已软删
        if not session.graph.retract_node(node_id, reason="deleted via instances (skos soft-delete)"):
            raise HTTPException(status_code=409, detail=f"Retract failed for: {node_id}")
        _track(session, node_id, "retract")
        return MutationResponse(status="retracted", id=node_id)
    if not session.graph.purge_node(node_id, reason="purged via admin UI"):
        raise HTTPException(status_code=409, detail=f"Purge failed for: {node_id}")
    _track(session, node_id, "purge")
    return MutationResponse(status="purged", id=node_id)


@router.post("/api/instances/node/{node_id:path}/restore", response_model=MutationResponse)
async def restore_instance(
    node_id: str,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    """K5-断点1: 实例回收站恢复(词条侧已有同款;unretract + 清墓碑重写)。"""
    node = session.graph.nodes.get(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail=f"Node not found: {node_id}")
    if not session.graph.is_retracted(node_id):
        return MutationResponse(status="active", id=node_id)
    props = dict(node.properties or {})
    for reserved in ("content", "id", "type", "valid_from", "valid_until",
                     "inferred", "rule_id", "rule_name"):
        props.pop(reserved, None)
    session.graph.unretract_node(node_id)
    session.graph.add_node(node_id, node.node_type,
                           content=node.content or node_id,
                           valid_from=node.valid_from, valid_until=None, **props)
    _track(session, node_id, "restore")
    return MutationResponse(status="restored", id=node_id)


@router.post("/api/instances/edge", response_model=MutationResponse)
async def create_edge(
    body: EdgeCreate,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    if session.get_node(body.source_id) is None:
        # add_edge would silently auto-create an "entity" orphan here — reject
        raise HTTPException(status_code=422, detail=f"Source node not found: {body.source_id}")
    if session.get_node(body.target_id) is None:
        raise HTTPException(status_code=422, detail=f"Target node not found: {body.target_id}")
    if body.source_id == body.target_id:
        raise HTTPException(status_code=422, detail="Self-loops are not supported")
    props = dict(body.properties)
    # K10-M3: 结构保留字剥离——自由属性填 weight/edge_type 等会撞 add_edge
    # 签名 kwargs,直接 TypeError 500(与节点侧 reserved 元组同款防线)
    for edge_reserved in ("weight", "edge_type", "source_id", "target_id", "id",
                          "valid_from", "valid_until"):
        props.pop(edge_reserved, None)
    ok = session.graph.add_edge(body.source_id, body.target_id, body.edge_type,
                                weight=body.weight, **props)
    if not ok:
        raise HTTPException(status_code=409, detail="add_edge returned False (duplicate edge?)")
    # edge ids are content/uuid-derived — resolve the real id for later
    # retract/purge instead of returning a constructed string.
    real_id = ""
    for edge in session.iter_edges(edge_type=body.edge_type):
        src = edge.get("source_id") or edge.get("source")
        tgt = edge.get("target_id") or edge.get("target")
        if src == body.source_id and tgt == body.target_id:
            real_id = str(edge.get("id") or "")
            break
    _track(session, real_id or f"{body.source_id}->{body.edge_type}->{body.target_id}", "create")
    return MutationResponse(status="created", id=real_id)


@router.post("/api/instances/edge/{edge_id}/restore", response_model=MutationResponse)
async def restore_instance_edge(
    edge_id: str,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    """K8: 回收站关系恢复(unretract_edge + 清闭窗重写)。"""
    # graph.edges 是 list(ContextEdge),按 id 线性查找(回收站量级,可接受)
    edge = next((e for e in session.graph.edges if getattr(e, "edge_id", "") == edge_id), None)
    if edge is None:
        raise HTTPException(status_code=404, detail=f"Edge not found: {edge_id}")
    # retract 只闭窗不改结构(边对象保留在图内),恢复 = 弹墓碑记录 + 清窗,
    # 不需要 add_edge(其无 edge_id/valid_until 参数,id 内容派生)
    was_retracted = session.graph.unretract_edge(edge_id)
    edge.valid_until = None
    if was_retracted:
        _track(session, edge_id, "restore")
    return MutationResponse(status="restored", id=edge_id)


@router.post("/api/instances/edge/{edge_id}/purge", response_model=MutationResponse)
async def purge_instance_edge(
    edge_id: str,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    """K8: 关系彻底删除(引擎 purge_edge)。"""
    ok = session.graph.purge_edge(edge_id, reason="purged via recycle bin")
    if not ok:
        raise HTTPException(status_code=404, detail=f"Edge not found: {edge_id}")
    _track(session, edge_id, "purge")
    return MutationResponse(status="purged", id=edge_id)


@router.post("/api/instances/edge/{edge_id}/retract", response_model=MutationResponse)
async def retract_edge(
    edge_id: str,
    body: Optional[ReasonRequest] = None,
    session: GraphSession = Depends(get_session),
) -> MutationResponse:
    reason = body.reason if body and body.reason else "retracted via admin UI"
    # edge ids are content-derived and may match several physical edges (#922);
    # retract_edge intentionally retracts all matches. Optional optimistic
    # token is checked against the first matching edge.
    if body and body.expected_revision:
        for edge in session.iter_edges():
            eid = str(edge.get("id") or "")
            if eid == edge_id:
                _check_revision(edge, body.expected_revision)
                break
    if not session.graph.retract_edge(edge_id, reason=reason):
        raise HTTPException(status_code=404, detail=f"Edge not found: {edge_id}")
    _track(session, edge_id, "retract")
    return MutationResponse(status="retracted", id=edge_id)
