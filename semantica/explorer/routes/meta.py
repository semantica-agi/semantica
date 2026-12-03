"""P3: meta-layer routes.

- DomainOntologies REST: list / inspect / register domain templates and build
  an ontology from one ("按领域创建类型"的原生支点, 此前只有 Python 库 API).
- Term constraint keys: read/write the ontology-dict constraint fields
  (required / one_of / pattern / cardinality) on property nodes — the field
  templates of the admin plan. Keys match OntologyGenerator's optional keys so
  to_shacl / validate_graph consume them unchanged.
- SHACL preview: constraint keys -> engine.to_shacl -> turtle, the server side
  of the "模具 -> 表单 -> 数据" loop (frontend renders form fields from shapes).
"""

import asyncio
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..dependencies import get_session
from ...context.context_graph import window_closed
from ..session import GraphSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Meta"])

_CONSTRAINT_KEYS = ("required", "one_of", "pattern", "min_count", "max_count")


def _track(session: Optional[GraphSession], entity_id: str, revision_type: str) -> None:
    """R2: 元层写路径溯源补齐——「每次编辑落溯源」契约的 meta 半边
    (此前仅 instances 层落 provenance)。Best effort,不阻塞变更。"""
    if session is None:
        return
    try:
        session.provenance_manager.track_entity(
            entity_id,
            source="explorer-admin",
            entity_type="meta",
            agent_id="explorer-admin",
            revision_type=revision_type,
            raise_on_error=False,
        )
    except Exception:  # noqa: BLE001
        logger.debug("provenance tracking failed for %s", entity_id, exc_info=True)


class DomainTemplateRegistration(BaseModel):
    domain: str
    classes: List[Dict[str, Any]] = Field(default_factory=list)
    properties: List[Dict[str, Any]] = Field(default_factory=list)
    # 种类展示元数据(名称/说明/颜色),原样存入模板 dict 的 display 键;
    # create_domain_ontology 只读 classes/properties,扩展键无副作用
    display: Dict[str, Any] = Field(default_factory=dict)


class DomainOntologyRequest(BaseModel):
    domain: str
    name: Optional[str] = None
    uri: Optional[str] = None
    load_into_graph: bool = False


class TermConstraints(BaseModel):
    required: Optional[bool] = None
    one_of: Optional[List[str]] = None
    pattern: Optional[str] = None
    min_count: Optional[int] = None
    max_count: Optional[int] = None
    # 所属类名(属性节点 props.domain == 类名)— 实例表单按此归组字段模板
    domain: Optional[str] = None


_MANAGER: Any = None


_DOMAINS_SIDECAR_NAME = "semantica-meta-domains.json"


def _domains_sidecar_path(session: Optional[GraphSession]) -> Optional[str]:
    if session is None or not session.source_path:
        return None
    return os.path.join(os.path.dirname(session.source_path), _DOMAINS_SIDECAR_NAME)


def _save_domains_app(app) -> Optional[str]:
    """Persist registered custom domain templates (best effort); app 直取版。"""
    session = getattr(app.state, "session", None)
    path = _domains_sidecar_path(session)
    if not path:
        return None
    try:
        payload = {"version": 1,
                   "templates": {d: _domains().domain_templates.get(d, {}) for d in manager_list()},
                   "deleted": dict(_DELETED_TEMPLATES),}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return path
    except Exception:  # noqa: BLE001
        logger.warning("domain templates save failed", exc_info=True)
        return None


def save_domain_templates(request: Request) -> Optional[str]:
    return _save_domains_app(request.app)


def manager_list() -> List[str]:
    return sorted(_domains().domain_templates.keys())


# K8: 种类墓碑(删除的种类暂存于此并持久化到 sidecar "deleted" 段,可恢复)
_DELETED_TEMPLATES: Dict[str, Dict[str, Any]] = {}


_DEMO_KIND_SEEDS = {
    "class": {"classes": [], "properties": [],
              "display": {"name": "业务对象(类)", "description": "实例层业务对象的种类(本体词条)", "color": "#8ec5ff"}},
    "rel": {"classes": [], "properties": [],
            "display": {"name": "业务关系", "description": "一句话:起点 —关系名→ 终点", "color": "#8ea7d9"}},
    "rule": {"classes": [], "properties": [
                {"name": "作用域", "type": "select", "opts": ["当前 Lot 的 QTime 区间", "当前 Lot 的全部工序", "当前设备近 7 天记录", "当前批次的物料链"]},
                {"name": "指标", "type": "text"},
                {"name": "运算符", "type": "select", "opts": [">", "<", "≥", "≤", "="]},
                {"name": "阈值", "type": "text"}],
             "display": {"name": "调查规则 Rule", "description": "条件命中则触发调查动作(行为边界:阈值进数据,判定归引擎)", "color": "#f59e0b"}},
    "action": {"classes": [], "properties": [
                {"name": "调查目的", "type": "area"},
                {"name": "调查步骤", "type": "area"}],
               "display": {"name": "调查动作 Action", "description": "规则触发后执行的调查", "color": "#a78bfa"}},
    "evidence": {"classes": [], "properties": [
                {"name": "事实", "type": "text"},
                {"name": "来源", "type": "select", "opts": ["MES_API", "SEMANTICA", "WEKNORA", "RULE"]},
                {"name": "来源单据", "type": "text"},
                {"name": "关联对象", "type": "text"},
                {"name": "时间", "type": "text"},
                {"name": "可信度", "type": "text"}],
                 "display": {"name": "证据 Evidence", "description": "调查报告证据卡的输出契约:这里配什么字段,报告就有什么,新增字段由调查模型交付时自动补齐", "color": "#4ade80"}},
    "playbook": {"classes": [], "properties": [
                {"name": "适用方向", "type": "select", "opts": ["Q-TIME", "QUALITY", "EQUIPMENT", "PROCESS", "MATERIAL", "MANUAL", "通用"]},
                {"name": "判断依据", "type": "text"},
                {"name": "取证步骤", "type": "area"},
                {"name": "引用工具", "type": "text"}],
                 "display": {"name": "调查策略 Playbook", "description": "排查方向的工艺声明:判断依据+取证步骤+引用工具,运行时注入提示词(改工艺不发版);引用工具不在当前数据源白名单的条目自动跳过", "color": "#38bdf8"}},
}


def seed_demo_kinds() -> None:
    """注册 demo 种类分类(六类内置,随版本升级强制刷新为最新定义;
    用户自建种类与领域模板由 sidecar 保留,不受影响)。"""
    manager = _domains()
    for key, template in _DEMO_KIND_SEEDS.items():
        manager.register_domain_template(key, json.loads(json.dumps(template, ensure_ascii=False)))


def load_domain_templates(app) -> Optional[str]:
    """Restore registered custom domain templates at startup (best effort)."""
    session = getattr(app.state, "session", None)
    path = _domains_sidecar_path(session)
    corrupt = False
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            for domain, template in (payload.get("templates") or {}).items():
                if template:
                    _domains().register_domain_template(domain, template)
            _DELETED_TEMPLATES.clear()
            _DELETED_TEMPLATES.update(payload.get("deleted") or {})
        except Exception:  # noqa: BLE001
            # K6-M7: 与 ontology/rules 同款护栏——文件损坏时内存种子只在内存
            # 生效,禁止覆盖写回,否则用户自建种类模板会被种子文件灭掉
            logger.warning("domain templates load failed; sidecar write disabled this run", exc_info=True)
            corrupt = True
    seed_demo_kinds()
    if corrupt:
        logger.error("domain templates sidecar corrupt: refusing to overwrite %s", path)
    else:
        # 种子写入 sidecar,重启即固化(幂等,不覆盖用户编辑)
        _save_domains_app(app)
    return path


def _domains():
    global _MANAGER
    if _MANAGER is None:
        from ...ontology.domain_ontologies import DomainOntologies

        _MANAGER = DomainOntologies()
    return _MANAGER


@router.get("/api/meta/domains")
async def list_domains() -> List[str]:
    return sorted(_domains().list_domains())


@router.get("/api/meta/domains/{domain}")
async def get_domain_template(domain: str) -> Dict[str, Any]:
    manager = _domains()
    try:
        template = manager.get_domain_template(domain.lower())
    except Exception as exc:  # noqa: BLE001 — library raises on unknown domain
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if template is None:
        raise HTTPException(status_code=404,
                            detail=f"Unknown domain '{domain}'. Known: {manager.list_domains()}")
    return template


@router.post("/api/meta/domains")
async def register_domain_template(body: DomainTemplateRegistration, request: Request) -> Dict[str, Any]:
    manager = _domains()
    template: Dict[str, Any] = {"classes": body.classes, "properties": body.properties}
    if body.display:
        template["display"] = body.display
    manager.register_domain_template(body.domain.lower(), template)
    _track(getattr(request.app.state, "session", None), f"meta:domain/{body.domain.lower()}", "create")
    # NOTE: 注册表为进程内单例,持久化到 sidecar(P2 挂账修复)
    saved = save_domain_templates(request)
    return {"status": "registered", "domain": body.domain.lower(), "persisted": bool(saved)}


_BUILTIN_DOMAINS = frozenset({"healthcare", "finance", "legal", "research", "cybersecurity",
                              "class", "rel", "rule", "action", "playbook", "evidence"})
# demo 种类分类学(元层/新建词条默认只显示这六类;领域模板走完整接口)
_TAXONOMY_KINDS = frozenset({"class", "rel", "rule", "action", "evidence", "playbook"})


@router.get("/api/meta/kinds")
async def domains_index(scope: str = "all") -> List[Dict[str, Any]]:
    """种类清单摘要(元层卡片墙一次拉全;命名避开 /domains/{domain} 的
    路径参数遮蔽)。scope=taxonomy 返回 demo 六类 + 自建动态种类
    (领域模板 builtin 仍排除);display 为空时回退 key。"""
    manager = _domains()
    items: List[Dict[str, Any]] = []
    for key in manager.list_domains():
        if scope == "taxonomy" and key not in _TAXONOMY_KINDS and key in _BUILTIN_DOMAINS:
            continue
        template = manager.get_domain_template(key) or {}
        display = template.get("display") or {}
        items.append({
            "key": key,
            "name": display.get("name") or key,
            "description": display.get("description", ""),
            "color": display.get("color") or "#5b8def",
            "classes_count": len(template.get("classes") or []),
            "properties_count": len(template.get("properties") or []),
            "class_names": [str(c.get("name", "")) for c in (template.get("classes") or [])],
            "property_names": [str(p.get("name", "")) for p in (template.get("properties") or [])],
            "fields": [{"k": str(p.get("name", "")), "t": str(p.get("type", "text")),
                        **({"opts": p.get("opts")} if p.get("opts") else {})}
                       for p in (template.get("properties") or [])],
            "builtin": key in _BUILTIN_DOMAINS,
        })
    return sorted(items, key=lambda i: (_KIND_ORDER.index(i["key"]) if i["key"] in _KIND_ORDER else len(_KIND_ORDER), not i["builtin"], i["key"]))


# demo 种类分类的规范顺序(清单/下拉同序)
_KIND_ORDER = ["class", "rel", "rule", "action", "evidence", "playbook"]


class DomainDisplayPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None
    # 字段模板行(整表替换;不传 = 不动)
    properties: Optional[List[Dict[str, Any]]] = None


@router.patch("/api/meta/domains/{domain}")
async def patch_domain_display(
    domain: str,
    body: DomainDisplayPatch,
    request: Request,
) -> Dict[str, Any]:
    """更新种类展示元数据与字段模板行;classes 不在此接口。"""
    manager = _domains()
    template = manager.get_domain_template(domain.lower())
    if template is None:
        raise HTTPException(status_code=404, detail=f"Unknown domain '{domain}'.")
    display = dict(template.get("display") or {})
    for key, value in body.model_dump(exclude_none=True, exclude={"properties"}).items():
        display[key] = value
    template["display"] = display
    if body.properties is not None:
        template["properties"] = body.properties
    manager.register_domain_template(domain.lower(), template)
    _track(getattr(request.app.state, "session", None), f"meta:domain/{domain.lower()}", "update")
    saved = save_domain_templates(request)
    return {"status": "updated", "domain": domain.lower(), "display": display,
            "properties": template.get("properties"), "persisted": bool(saved)}


@router.delete("/api/meta/domains/{domain}")
async def delete_domain_template(
    domain: str,
    request: Request,
) -> Dict[str, Any]:
    key = domain.lower()
    if key in _BUILTIN_DOMAINS:
        raise HTTPException(status_code=409,
                            detail=f"'{key}' 是内置种类,不可删除(可编辑展示信息)")
    manager = _domains()
    if manager.get_domain_template(key) is None:
        raise HTTPException(status_code=404, detail=f"Unknown domain '{domain}'.")
    # K8: 软删进墓碑(兑现 demo「种类可恢复」承诺),不再直接消失
    # K9-9.3c: 级联——该种类名下已发布词条随种类一起入站(retract_node 级联其边),
    # 墓碑记录 cascaded_terms 清单,恢复时可一并带回
    template = manager.get_domain_template(key)
    import time as _time
    cascaded_terms: List[str] = []
    session = getattr(request.app.state, "session", None)
    if session is not None:
        term_types = ("owl:Class", "owl:ObjectProperty", "owl:DatatypeProperty", "owl:AnnotationProperty")
        for node_id, node in session.graph.nodes.items():
            if node.node_type not in term_types:
                continue
            if (node.properties or {}).get("meta_domain") != key:
                continue
            if window_closed(getattr(node, "valid_until", None)):
                continue  # 已在回收站,不重复入站
            session.graph.retract_node(node_id, reason=f"种类删除级联:{key}")
            cascaded_terms.append(node_id)
    _DELETED_TEMPLATES[key] = {**(template if isinstance(template, dict) else dict(template or {})),
                               "deleted_at": _time.strftime("%Y-%m-%dT%H:%M:%S"),
                               "cascaded_terms": cascaded_terms}
    manager.domain_templates.pop(key, None)
    _track(getattr(request.app.state, "session", None), f"meta:domain/{key}", "delete")
    saved = save_domain_templates(request)
    return {"status": "deleted", "domain": key, "recycled": True, "persisted": bool(saved)}


@router.post("/api/meta/domains/{domain}/restore")
async def restore_domain_template(
    domain: str,
    request: Request,
) -> Dict[str, Any]:
    """K8: 从回收站恢复种类(墓碑 → 活动模板)。"""
    key = domain.lower()
    if key not in _DELETED_TEMPLATES:
        raise HTTPException(status_code=404, detail=f"回收站中不存在种类: {domain}")
    if _domains().get_domain_template(key) is not None:
        raise HTTPException(status_code=409, detail=f"同名活动种类已存在: {key}")
    record = _DELETED_TEMPLATES.pop(key)
    record.pop("deleted_at", None)
    _domains().domain_templates[key] = record
    saved = save_domain_templates(request)
    return {"status": "restored", "domain": key, "persisted": bool(saved)}


@router.post("/api/meta/domains/{domain}/purge")
async def purge_domain_template(
    domain: str,
    request: Request,
) -> Dict[str, Any]:
    """K8: 种类彻底删除(清墓碑,不可恢复)。"""
    key = domain.lower()
    if key not in _DELETED_TEMPLATES:
        raise HTTPException(status_code=404, detail=f"回收站中不存在种类: {domain}")
    _DELETED_TEMPLATES.pop(key)
    saved = save_domain_templates(request)
    return {"status": "purged", "domain": key, "persisted": bool(saved)}


@router.post("/api/meta/ontology-from-domain")
async def create_ontology_from_domain(
    body: DomainOntologyRequest,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    manager = _domains()
    ontology = manager.create_domain_ontology(
        body.domain.lower(), uri=body.uri, name=body.name
    )
    nodes_added = 0
    edges_added = 0
    properties_added = 0
    properties_skipped: List[str] = []
    # K6-C2: domain_key 在 if 外也要用(_track),缺省 load_into_graph 时此前 NameError→500
    domain_key = body.domain.lower()
    if body.load_into_graph:
        class_names = [str(c.get("name", "")) for c in ontology.get("classes", []) if c.get("name")]
        entities = [
            {"id": f"{body.uri or ''}{c.get('name', '')}", "type": "owl:Class",
             "content": c.get("name", ""),
             "properties": {"rdfs:comment": c.get("comment", ""), "meta_domain": domain_key}}
            for c in ontology.get("classes", [])
        ]
        # 字段模板行 → owl:ObjectProperty 节点(props.domain = 类名)。
        # 这是迁移融合的关键一环:实例表单端点(/api/instances/form/{type})
        # 读的就是图上属性节点的 domain + 约束键;字段只留在模板 dict 里的话,
        # 发布后即断链,实例层永远看不到。
        prop_entities: List[Dict[str, Any]] = []
        for p in ontology.get("properties", []):
            name = str(p.get("name", "")).strip()
            if not name:
                continue
            existing = session.get_node(name)
            if existing is not None and existing.get("type") not in (
                    "owl:ObjectProperty", "owl:DatatypeProperty", "owl:AnnotationProperty"):
                # 该 id 已被业务实例占用 —— add_node 是覆盖式 upsert,不能踩
                properties_skipped.append(name)
                continue
            domains = p.get("domain") or []
            dom = str(domains[0]) if domains else (class_names[0] if class_names else "")
            prop_entities.append({
                "id": name, "type": "owl:ObjectProperty", "content": name,
                "properties": {"rdfs:label": p.get("label") or name,
                               "domain": dom, "meta_domain": domain_key},
            })
        nodes_added = await asyncio.to_thread(session.add_nodes, entities)
        properties_added = await asyncio.to_thread(session.add_nodes, prop_entities)
    _track(session, f"meta:domain-ontology/{domain_key}", "create")
    return {"status": "created", "ontology": ontology,
            "nodes_added": nodes_added, "edges_added": edges_added,
            "properties_added": properties_added, "properties_skipped": properties_skipped}


def _require_term(session: GraphSession, uri: str) -> Dict[str, Any]:
    node = session.get_node(uri)
    if node is None:
        raise HTTPException(status_code=404, detail=f"Term node not found: {uri}")
    if node.get("type") not in ("owl:Class", "owl:ObjectProperty", "owl:DatatypeProperty"):
        raise HTTPException(status_code=422,
                            detail=f"Node '{uri}' is not an ontology term (type={node.get('type')})")
    return node


@router.get("/api/ontology/term/{uri:path}/shacl-preview")
async def shacl_preview(
    uri: str,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """Constraint keys -> ontology dict fragment -> to_shacl -> turtle."""
    node = _require_term(session, uri)
    props = node.get("properties") or {}
    is_object = node.get("type") == "owl:ObjectProperty"
    prop_entry: Dict[str, Any] = {
        "name": str(props.get("rdfs:label") or node.get("content") or uri),
        "type": "object" if is_object else "data",
        "domain": [props.get("domain")] if props.get("domain") else [],
        "range": [props.get("range")] if is_object and props.get("range")
                 else props.get("range", "xsd:string"),
    }
    for key in _CONSTRAINT_KEYS:
        if key in props:
            prop_entry[key] = props[key]
    # a property shape must attach to some node shape — synthesize a host
    # class when the property declares no domain
    domain_class = (prop_entry.get("domain") or ["AdminConstraintHost"])[0]
    ontology_fragment = {
        "name": "AdminConstraintPreview",
        "classes": [{"name": domain_class}],
        "properties": [prop_entry],
    }
    prop_entry["domain"] = [domain_class]
    try:
        from ...ontology import OntologyEngine
        turtle = OntologyEngine().to_shacl(ontology_fragment, format="turtle", attach_domainless_properties=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"to_shacl failed: {exc}") from exc
    return {"uri": uri, "turtle": turtle}




@router.patch("/api/ontology/term/{uri:path}")
async def set_term_constraints(
    uri: str,
    body: TermConstraints,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """Write constraint keys into the term node (overwrite upsert fires the
    mutation callback → WS broadcast + search-index sync, same as P1)."""
    node = _require_term(session, uri)
    props = dict(node.get("properties") or {})
    # 只处理客户端显式传入的字段:未传 = 保持不变,显式 null = 清除。
    # (此前实现把省略当清除,一次空 PATCH 会抹掉全部约束——已实证 V1)
    provided = body.model_fields_set
    # K10-M4: pattern 入库前 compile 预校验——坏正则拒绝入库,防实例校验时
    # re.error 500 / 灾难回溯(消费端另有 try + 长度护栏)
    if "pattern" in provided and getattr(body, "pattern") is not None:
        import re as _re
        _pat = getattr(body, "pattern")
        if len(_pat) > 200:
            raise HTTPException(status_code=422, detail="pattern 过长(>200 字符),拒绝入库")
        try:
            _re.compile(_pat)
        except _re.error as exc:
            raise HTTPException(status_code=422, detail=f"pattern 非法正则: {exc}")
    for key in _CONSTRAINT_KEYS + ("domain",):
        if key not in provided:
            continue
        value = getattr(body, key)
        if value is None:
            props.pop(key, None)
        else:
            props[key] = value
    for reserved in ("content", "valid_from", "valid_until"):
        props.pop(reserved, None)  # normalize_node keeps these inside properties
    session.graph.add_node(uri, node["type"], content=node.get("content") or uri, **props)
    _track(session, uri, "update")
    return {"status": "updated", "uri": uri,
            "constraints": {k: props[k] for k in _CONSTRAINT_KEYS if k in props},
            "domain": props.get("domain")}


@router.get("/api/ontology/term/{uri:path}")
async def get_term_constraints(
    uri: str,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """Read a term's constraint keys (defined AFTER the /shacl-preview route
    so the greedy {uri:path} matcher does not swallow the preview suffix)."""
    node = _require_term(session, uri)
    props = node.get("properties") or {}
    constraints = {k: props[k] for k in _CONSTRAINT_KEYS if k in props}
    return {"uri": uri, "type": node.get("type"), "label": node.get("content"),
            "constraints": constraints, "properties": props}


# ── 类型层词条节点直管 CRUD(demo 形态:新建/编辑/删除进回收站)──────────
# 词条 = 图上 owl:Class / owl:ObjectProperty 节点(meta_domain 戳挂种类),
# 删除走 retract 软删(回收站语义原生);命名硬校验沿用类型层规则。

_PASCAL = re.compile(r"^[A-Z][A-Za-z0-9]*$")
_CAMEL = re.compile(r"^[a-z][A-Za-z0-9]*$")
_TERM_RESERVED = ("content", "valid_from", "valid_until", "id", "type")


class TermNodeCreate(BaseModel):
    kind: str                 # 种类代号(元层 kinds 的 key);"rel" → owl:ObjectProperty
    name: str                 # 词条名(PascalCase;关系 camelCase)
    label: Optional[str] = None   # 中文名
    comment: Optional[str] = None  # 定义/说明
    domain: Optional[str] = None   # 关系:起点类
    range: Optional[str] = None    # 关系:终点类
    fields: Dict[str, str] = Field(default_factory=dict)  # 字段值(种类字段模板)


class TermNodePatch(BaseModel):
    label: Optional[str] = None
    comment: Optional[str] = None
    fields: Optional[Dict[str, Optional[str]]] = None  # 值为 null → 删字段


def _sync_template_term(
    request: Request, kind_key: str, name: str, *, present: bool,
    is_rel: bool, label: Any = None, comment: Any = None,
) -> None:
    """K11-D4: 词条增删与种类模板段双向同步(防 kinds 聚合幽灵条目)。"""
    template = _domains().get_domain_template(kind_key)
    if not isinstance(template, dict):
        return
    bucket = "properties" if is_rel else "classes"
    names_list = template.setdefault(bucket, [])
    if not isinstance(names_list, list):
        return
    names = [str(x.get("name", "")) for x in names_list if isinstance(x, dict)]
    if present and name not in names:
        entry: Dict[str, Any] = {"name": name}
        if label:
            entry["label"] = label
        if comment:
            entry["comment"] = comment
        names_list.append(entry)
    elif not present and name in names:
        template[bucket] = [
            x for x in names_list
            if not (isinstance(x, dict) and str(x.get("name", "")) == name)
        ]
    try:
        save_domain_templates(request)
    except Exception:  # noqa: BLE001 — 模板同步失败不阻断词条主流程
        pass


@router.post("/api/ontology/term-node", status_code=200)
async def create_term_node(
    body: TermNodeCreate,
    request: Request,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    kind = _domains().get_domain_template(body.kind.lower())
    if kind is None:
        raise HTTPException(status_code=404, detail=f"Unknown kind '{body.kind}'.")
    name = body.name.strip()
    is_rel = body.kind.lower() == "rel"
    # K11-D1: 自定义种类放行 camelCase 关系词条——此前非 rel 一律 PascalCase 强制,
    # 自定义种类无法建关系词条;借 kind=rel 绕行又导致 meta_domain 归属断裂
    looks_rel = is_rel or (_CAMEL.match(name) is not None and _PASCAL.match(name) is None)
    if looks_rel and not _CAMEL.match(name):
        raise HTTPException(status_code=422, detail="关系词条名需 camelCase(如 hasEvent)")
    if not looks_rel and not _PASCAL.match(name):
        raise HTTPException(status_code=422, detail="词条名需 PascalCase(如 Lot)")
    existing = session.get_node(name)
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"词条或对象已占用该名称: {name}")
    props: Dict[str, Any] = {"meta_domain": body.kind.lower()}
    if body.label:
        props["rdfs:label"] = body.label
    if body.comment:
        props["rdfs:comment"] = body.comment
    if looks_rel:
        if body.domain:
            props["domain"] = body.domain
        if body.range:
            props["range"] = body.range
    for k, v in body.fields.items():
        if k and k not in _TERM_RESERVED:
            props[k] = v
    node_type = "owl:ObjectProperty" if looks_rel else "owl:Class"
    session.graph.add_node(name, node_type, content=body.label or name, **props)
    # K11-D1b: 同步写回种类模板段(kinds 聚合可见性)
    _sync_template_term(request, body.kind.lower(), name, present=True,
                        is_rel=looks_rel, label=body.label, comment=body.comment)
    _track(session, name, "create")
    return {"status": "created", "name": name, "type": node_type,
            "kind": body.kind.lower()}


@router.patch("/api/ontology/term-node/{name}")
async def patch_term_node(
    name: str,
    body: TermNodePatch,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    node = session.get_node(name)
    if node is None or node.get("type") not in ("owl:Class", "owl:ObjectProperty",
                                                "owl:DatatypeProperty", "owl:AnnotationProperty"):
        raise HTTPException(status_code=404, detail=f"词条不存在: {name}")
    props = dict(node.get("properties") or {})
    if body.label is not None:
        props["rdfs:label"] = body.label
    if body.comment is not None:
        props["rdfs:comment"] = body.comment
    if body.fields:
        for k, v in body.fields.items():
            if not k or k in _TERM_RESERVED:
                continue
            if v is None:
                props.pop(k, None)
            else:
                props[k] = v
    for reserved in _TERM_RESERVED:
        props.pop(reserved, None)
    content = (props.get("rdfs:label") or node.get("content") or name)
    session.graph.add_node(name, node["type"], content=content,
                           valid_from=node.get("valid_from"),
                           valid_until=node.get("valid_until"), **props)
    _track(session, name, "update")
    return {"status": "updated", "name": name}


@router.delete("/api/ontology/term-node/{name}")
async def delete_term_node(
    name: str,
    request: Request,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """删除词条 = retract 软删(回收站:闭 valid_until + 墓碑,可审计)。"""
    node = session.get_node(name)
    if node is None or node.get("type") not in ("owl:Class", "owl:ObjectProperty",
                                                "owl:DatatypeProperty", "owl:AnnotationProperty"):
        raise HTTPException(status_code=404, detail=f"词条不存在: {name}")
    if not session.graph.retract_node(name, reason="deleted via type-layer admin"):
        raise HTTPException(status_code=409, detail=f"删除失败: {name}")
    # K11-D4: 软删同步移出种类模板段(防 kinds 幽灵条目)
    kind_key = str((node.get("properties") or {}).get("meta_domain") or "")
    _sync_template_term(request, kind_key, name, present=False,
                        is_rel=node.get("type") == "owl:ObjectProperty")
    _track(session, name, "retract")
    return {"status": "retracted", "name": name}


def _recycled_term_nodes(session: GraphSession) -> List[Dict[str, Any]]:
    """K8: 词条回收站数据源(端点与聚合回收端点共用)。"""
    term_types = ("owl:Class", "owl:ObjectProperty", "owl:DatatypeProperty", "owl:AnnotationProperty")
    out: List[Dict[str, Any]] = []
    for node_id, node in session.graph.nodes.items():
        if node.node_type not in term_types:
            continue
        # K6-M5: 统一闭窗谓词——未来时间窗(合法)不进回收站,已闭窗才算
        if not window_closed(getattr(node, "valid_until", None)):
            continue
        props = dict(node.properties or {})
        out.append({
            "id": node_id,
            "type": node.node_type,
            "label": node.content or node_id,
            "meta_domain": props.get("meta_domain"),
            "retracted_at": getattr(node, "valid_until", None),
        })
    return out


@router.post("/api/ontology/term-node/{name}/restore")
async def restore_term_node(
    name: str,
    request: Request,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """回收站恢复:覆盖式写回(不带 valid_until → 清除墓碑,词条重新活跃)。"""
    node = session.graph.nodes.get(name)
    if node is None or node.node_type not in ("owl:Class", "owl:ObjectProperty",
                                              "owl:DatatypeProperty", "owl:AnnotationProperty"):
        raise HTTPException(status_code=404, detail=f"词条不存在: {name}")
    # 活跃判断读 ContextNode 直属属性(session.get_node 的 normalize 视图
    # 不含 retract 后闭窗的 valid_until)
    if not getattr(node, "valid_until", None):
        return {"status": "active", "name": name}
    props = dict(node.properties or {})
    # 保留字必须剥掉:props 里带 "content" 时与 add_node 的显式 kwarg 撞名
    # (此前直接 **props 展开 → TypeError 500,回收站恢复必炸)
    for key in _TERM_RESERVED:
        props.pop(key, None)
    # 清墓碑记录:is_retracted/活跃列表过滤读的是 _retractions,只重写节点
    # 不清记录的话,恢复后的词条仍被列表过滤藏住
    session.graph.unretract_node(name)
    session.graph.add_node(name, node.node_type, content=node.content or name, **props)
    # K11-D4: 恢复同步回补种类模板段
    _sync_template_term(request, str((node.properties or {}).get("meta_domain") or ""),
                        name, present=True,
                        is_rel=node.node_type == "owl:ObjectProperty",
                        label=node.content or name)
    _track(session, name, "restore")
    return {"status": "restored", "name": name}


@router.delete("/api/ontology/term-node/{name}/purge")
async def purge_term_node(
    name: str,
    request: Request,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    """彻底删除(硬删,回收站不可恢复)。"""
    node = session.get_node(name)
    if node is None or node.get("type") not in ("owl:Class", "owl:ObjectProperty",
                                                "owl:DatatypeProperty", "owl:AnnotationProperty"):
        raise HTTPException(status_code=404, detail=f"词条不存在: {name}")
    if not session.graph.purge_node(name, reason="purged via type-layer admin"):
        raise HTTPException(status_code=409, detail=f"彻底删除失败: {name}")
    # K11-D4: 彻底删除同步清模板段
    kind_key = str((node.get("properties") or {}).get("meta_domain") or "")
    _sync_template_term(request, kind_key, name, present=False,
                        is_rel=node.get("type") == "owl:ObjectProperty")
    _track(session, name, "purge")
    return {"status": "purged", "name": name}
