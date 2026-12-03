"""B5: 规则仓库 + 动作注册表(P4)——持久化 + 触发入口 + 动作接线。

设计基准: docs/rules-design.md v2/v2.1(2026-11-25 拍板版)。
铁律: 阈值进数据,判定归 reasoning 引擎。本模块不重写推理:
- 判定   = 原生 Reasoner(semantica.reasoning.reasoner)的 IF..THEN 前向链;
- 仓库   = IF..THEN 字符串的 sidecar 持久化(semantica-rules.json,与图文件同目录);
- 动作   = 三种动作规格经 CallAction 闭包接到 session 原语
           (assert → add_node/add_edge;retract → graph.retract_*;
            emit_event → outbox → WS "rule_event"),
           溯源与 graph_mutation 广播由既有 mutation 桥(runtime.install_mutation_bridge)
           自动生效 —— 因此不使用原生 Action.write_back(其直写图对象会绕过溯源桥)。

sidecar 每次读操作现读文件(几十条量级,免缓存失效;重启天然还原)。
规则 CRUD 落溯源沿用 instances.py 的 _track 模式(entity_type="rule",best effort)。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..dependencies import get_session
from ...context.context_graph import window_closed
from ..session import GraphSession
from .enrich import _parse_fact

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Rules"])

_RULES_SIDECAR_NAME = "semantica-rules.json"
_ACTION_TYPES = ("assert", "retract", "emit_event")
# K6-M7: sidecar 载入失败的路径集合——防「载入失败降级空仓库后,CRUD 把空
# 仓库写回磁盘,已有规则全灭」(与 ontology 的 _ontology_sidecar_unloaded 同款)
_RULES_SIDECAR_CORRUPT: set = set()


# ── 存储───────────────────────────────────────────────────────────────────

def _rules_path(session: Optional[GraphSession]) -> Optional[str]:
    if session is None or not session.source_path:
        return None
    return os.path.join(os.path.dirname(session.source_path), _RULES_SIDECAR_NAME)


def _load_rules(session: Optional[GraphSession]) -> List[Dict[str, Any]]:
    path = _rules_path(session)
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        rules = payload.get("rules")
        _RULES_SIDECAR_CORRUPT.discard(path)
        return rules if isinstance(rules, list) else []
    except Exception:  # noqa: BLE001 — sidecar 损坏不阻塞服务,降级空仓库
        logger.warning("rules sidecar unreadable: %s", path, exc_info=True)
        _RULES_SIDECAR_CORRUPT.add(path)
        return []


def _save_rules(session: Optional[GraphSession], rules: List[Dict[str, Any]]) -> None:
    path = _rules_path(session)
    if not path:
        raise HTTPException(status_code=500, detail="Rules sidecar path unavailable (no graph file).")
    if path in _RULES_SIDECAR_CORRUPT and os.path.isfile(path):
        # 载入失败的进程内存里只有降级数据,写回会清掉用户已有规则
        raise HTTPException(
            status_code=503,
            detail="规则 sidecar 文件损坏且尚未修复,已拒绝写入以防丢失已有规则;"
                   "请人工修复 semantica-rules.json 后重启服务。",
        )
    from .persistence import _atomic_write_json

    _atomic_write_json(path, {"version": 1, "rules": rules})


def _track(session: Optional[GraphSession], rule_id: str, revision_type: str) -> None:
    """规则 CRUD 溯源(best effort,不阻塞变更)。"""
    if session is None:
        return
    try:
        session.provenance_manager.track_entity(
            rule_id,
            source="explorer-admin",
            entity_type="rule",
            agent_id="explorer-admin",
            revision_type=revision_type,
            raise_on_error=False,
        )
    except Exception:  # noqa: BLE001
        logger.debug("provenance tracking failed for rule %s", rule_id, exc_info=True)


# ── 校验───────────────────────────────────────────────────────────────────

_PRED_TOKEN = re.compile(r"(?<![A-Za-z_])([A-Za-z_]\w*)(?=\s*\()")


def _normalize_definition_predicates(definition: str) -> str:
    """K11-D3: 仅规范 IF…THEN 之间条件谓词为小写(facts 约定=谓词小写)。
    THEN 结论谓词保留原 case(监察终审修正:blanket 小写会把 lifecycleDone
    结论降为 lifecycledone,与词条 camelCase/已产类型分裂);类型参数不在
    '(' 前不受影响。"""
    parts = re.split(r"(\bTHEN\b)", definition, flags=re.IGNORECASE)
    if len(parts) >= 3:
        parts[0] = _PRED_TOKEN.sub(lambda m: m.group(1).lower(), parts[0])
        return "".join(parts)
    return _PRED_TOKEN.sub(lambda m: m.group(1).lower(), definition)


def _validate_definition(definition: str) -> None:
    """入库前校验:原生解析必须得到非空条件部分(拒绝 fallback 无条件 Rule)。"""
    from ...reasoning.reasoner import Reasoner

    probe = Reasoner()
    try:
        rule = probe.add_rule(definition)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"IF..THEN 解析失败: {exc}")
    if not getattr(rule, "conditions", None):
        raise HTTPException(
            status_code=422,
            detail="IF..THEN 语法非法(未解析出条件)。格式: IF <cond> [AND <cond>] THEN <conclusion>",
        )


def _validate_actions(actions: Optional[List[Dict[str, Any]]]) -> None:
    if not actions:
        return
    for spec in actions:
        if not isinstance(spec, dict) or spec.get("type") not in _ACTION_TYPES:
            raise HTTPException(
                status_code=422,
                detail=f"action.type 必须是 {'/'.join(_ACTION_TYPES)} 之一",
            )
        key = "event" if spec.get("type") == "emit_event" else "fact"
        if not isinstance(spec.get(key), str) or not spec[key].strip():
            raise HTTPException(status_code=422, detail=f"action.{key} 必填({spec.get('type')})")


# ── facts 导出器(图 → 谓词事实,纯函数)────────────────────────────────────

def _safe_atom(value: Any) -> str:
    """谓词参数安全化:去括号/逗号,防破坏 Predicate(args) 解析。
    ponytail: 值级截断,解析失败的怪字符直接丢,升级点在 _parse_fact。"""
    return str(value).replace("(", " ").replace(")", " ").replace(",", " ").strip()


def _graph_to_facts(session: GraphSession) -> List[str]:
    facts: List[str] = []
    nodes, _ = session.get_nodes(skip=0, limit=1_000_000)
    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            continue
        facts.append(f"is_type({nid}, {_safe_atom(n.get('type') or 'entity')})")
        for k, v in (n.get("properties") or {}).items():
            if k in ("content", "properties"):
                continue
            atom = _safe_atom(v)
            if atom:
                facts.append(f"has_prop({nid}, {_safe_atom(k)}, {atom})")
    edges, _ = session.get_edges(skip=0, limit=1_000_000)
    for e in edges:
        # K5-断点4 + K6-M5: 已闭窗关系不进规则事实(统一谓词——未来时间窗
        # 是合法业务窗口,不该被当成已删;历史追溯走 SPARQL/时序视图)
        if window_closed(e.get("valid_until")):
            continue
        src, tgt = e.get("source"), e.get("target")
        if src is None or tgt is None:
            continue
        facts.append(f"{str(e.get('type') or 'related_to').lower()}({src}, {tgt})")
    return facts


# ── 动作注册表(dict 即注册表;handler 落 session 原语)─────────────────────

def _build_actions(row: Dict[str, Any], session: GraphSession, outbox: List[Dict[str, Any]]) -> List[Any]:
    """把 actions[] 规格编译为 CallAction 闭包(同步执行;WS 由路由层统一 flush)。"""
    from ...reasoning.reasoner import CallAction

    rule_id = row.get("id", "")
    rule_name = row.get("name", "")

    def _substitute(reasoner: Any, template: str, bindings: Dict[str, str]) -> str:
        return reasoner._substitute(template, bindings)

    def do_assert(bindings: Dict[str, str], reasoner: Any, spec: Dict[str, Any] = None) -> str:
        fact = _substitute(reasoner, (spec or {}).get("fact", ""), bindings)
        parsed = _parse_fact(fact)
        if parsed is None:
            return f"assert 跳过(无法解析): {fact}"
        predicate, args = parsed
        if len(args) == 1:
            if session.get_node(args[0]) is None:
                session.add_node(args[0], predicate, content=args[0],
                                 inferred=True, rule_id=rule_id, rule_name=rule_name)
                return f"assert 节点 {args[0]}({predicate})"
            return f"assert 跳过(节点已存在): {args[0]}"
        if len(args) == 2:
            source, target = args
            for nid in (source, target):
                if session.get_node(nid) is None:
                    session.add_node(nid, "entity", content=nid,
                                     inferred=True, rule_id=rule_id, rule_name=rule_name)
            session.add_edge(
                source, target, edge_type=predicate.upper(),
                inferred=True, inferred_from=fact,
                rule_id=rule_id, rule_name=rule_name,
            )
            return f"assert 边 {source} -{predicate.upper()}-> {target}"
        return f"assert 跳过(仅支持 1-2 元谓词): {fact}"

    def do_retract(bindings: Dict[str, str], reasoner: Any, spec: Dict[str, Any] = None) -> str:
        fact = _substitute(reasoner, (spec or {}).get("fact", ""), bindings)
        parsed = _parse_fact(fact)
        if parsed is None:
            return f"retract 跳过(无法解析): {fact}"
        predicate, args = parsed
        reason = f"规则: {rule_name}"
        if len(args) == 1:
            ok = session.graph.retract_node(args[0], reason=reason)
            return f"retract 节点 {args[0]}" if ok else f"retract 跳过(节点不存在): {args[0]}"
        if len(args) == 2:
            source, target = args
            edges, _ = session.get_edges(source=source, target=target, skip=0, limit=10_000)
            matches = [e for e in edges if str(e.get("type", "")).lower() == predicate.lower()]
            if not matches:
                return f"retract 跳过(无边匹配): {fact}"
            for e in matches:
                session.graph.retract_edge(e.get("id"), reason=reason)
            return f"retract {len(matches)} 条边: {fact}"
        return f"retract 跳过(仅支持 1-2 元谓词): {fact}"

    def do_emit_event(bindings: Dict[str, str], reasoner: Any, spec: Dict[str, Any] = None) -> str:
        event = _substitute(reasoner, (spec or {}).get("event", ""), bindings)
        outbox.append({
            "rule_id": rule_id,
            "rule_name": rule_name,
            "action": "emit_event",
            "event": event,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
        return f"emit {event}"

    handlers = {"assert": do_assert, "retract": do_retract, "emit_event": do_emit_event}
    built: List[Any] = []
    for spec in row.get("actions") or []:
        fn = handlers.get(spec.get("type"))
        if fn is not None:
            built.append(CallAction(func=lambda b, r, s=spec, f=fn: f(b, r, s), name=str(spec.get("type"))))
    return built


# ── 模型───────────────────────────────────────────────────────────────────

class RuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    definition: str = Field(min_length=1)
    actions: Optional[List[Dict[str, Any]]] = None
    enabled: bool = True


class RulePatch(BaseModel):
    name: Optional[str] = None
    definition: Optional[str] = None
    actions: Optional[List[Dict[str, Any]]] = None
    enabled: Optional[bool] = None


class EvaluateRequest(BaseModel):
    ids: Optional[List[str]] = None


# ── 路由───────────────────────────────────────────────────────────────────

@router.get("/api/rules")
async def list_rules(enabled: Optional[bool] = None, session: GraphSession = Depends(get_session)) -> Dict[str, Any]:
    rules = _load_rules(session)
    if enabled is not None:
        rules = [r for r in rules if bool(r.get("enabled", True)) == enabled]
    return {"rules": rules, "total": len(rules)}


@router.post("/api/rules")
async def create_rule(body: RuleCreate, session: GraphSession = Depends(get_session)) -> Dict[str, Any]:
    definition = _normalize_definition_predicates(body.definition.strip())
    _validate_definition(definition)
    _validate_actions(body.actions)
    rules = _load_rules(session)
    row = {
        "id": f"rule_{uuid.uuid4().hex[:8]}",
        "name": body.name.strip(),
        "definition": definition,
        "actions": body.actions or [],
        "enabled": body.enabled,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    rules.append(row)
    _save_rules(session, rules)
    _track(session, row["id"], "create")
    return {"status": "created", "rule": row}


@router.patch("/api/rules/{rule_id}")
async def patch_rule(rule_id: str, body: RulePatch, session: GraphSession = Depends(get_session)) -> Dict[str, Any]:
    rules = _load_rules(session)
    row = next((r for r in rules if r.get("id") == rule_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Rule not found: {rule_id}")
    patch = body.model_dump(exclude_none=True)
    if "definition" in patch:
        patch["definition"] = _normalize_definition_predicates(patch["definition"])
        _validate_definition(patch["definition"])
    if "actions" in patch:
        _validate_actions(patch["actions"])
    row.update(patch)
    row["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _save_rules(session, rules)
    _track(session, rule_id, "update")
    return {"status": "updated", "rule": row}


@router.delete("/api/rules/{rule_id}")
async def delete_rule(rule_id: str, session: GraphSession = Depends(get_session)) -> Dict[str, Any]:
    rules = _load_rules(session)
    remaining = [r for r in rules if r.get("id") != rule_id]
    if len(remaining) == len(rules):
        raise HTTPException(status_code=404, detail=f"Rule not found: {rule_id}")
    _save_rules(session, remaining)
    _track(session, rule_id, "delete")
    return {"status": "deleted", "id": rule_id}


@router.post("/api/rules/evaluate")
async def evaluate_rules(
    body: EvaluateRequest,
    request: Request,
    session: GraphSession = Depends(get_session),
) -> Dict[str, Any]:
    rules = _load_rules(session)
    if body.ids:
        missing = set(body.ids) - {r.get("id") for r in rules}
        if missing:
            raise HTTPException(status_code=404, detail=f"Rules not found: {sorted(missing)}")
    selected = [
        r for r in rules
        if r.get("enabled", True) and (not body.ids or r.get("id") in body.ids)
    ]
    facts = _graph_to_facts(session)
    outbox: List[Dict[str, Any]] = []

    def _run() -> List[Dict[str, Any]]:
        from ...reasoning.reasoner import Reasoner

        reasoner = Reasoner()
        id_map: Dict[str, str] = {}   # Reasoner 内部 rule_id(rule_N) → 仓库行 id
        errors: Dict[str, Dict[str, Any]] = {}
        for row in selected:
            rid = str(row.get("id") or "")
            try:
                rule = reasoner.add_rule(row.get("definition", ""))
            except Exception as exc:  # noqa: BLE001
                errors[rid] = {"rule_id": rid, "error": str(exc), "conclusions": [], "action_results": []}
                continue
            if not getattr(rule, "conditions", None):
                errors[rid] = {"rule_id": rid, "error": "IF..THEN 语法非法", "conclusions": [], "action_results": []}
                continue
            rule.actions = _build_actions(row, session, outbox)
            id_map[rule.rule_id] = rid

        per: Dict[str, Dict[str, Any]] = {}
        # K11-D3b: 条件谓词/类型大小写失配 → 显式 error(此前静默 0 命中)
        fact_predicates = {f.split("(", 1)[0].casefold() for f in facts}
        type_universe = {str(e.get("type") or "").casefold() for e in session.get_edges(skip=0, limit=1_000_000)[0]}
        type_universe.update({t.casefold() for t in session.graph.node_type_index.keys()})
        for row in selected:
            rid = str(row.get("id") or "")
            if rid in errors:
                continue
            definition = str(row.get("definition") or "")
            cond = re.split(r"\bTHEN\b", definition, flags=re.IGNORECASE)[0]
            missing = []
            for token in re.findall(r"([A-Za-z_]\w*)\s*\(", cond):
                if token.casefold() == "is_type":
                    continue
                # 仅拦截「大小写失配」:边类型宇宙中存在该谓词的 casefold 形态,
                # 但事实谓词集无精确匹配——这是 D3 静默失配的特征信号。
                # 宇宙中完全不存在的谓词 = 尚无数据的合法规则,不拦(仍正常运行 0 命中)。
                if token.casefold() in type_universe and token not in fact_predicates:
                    missing.append(token)
            if missing:
                errors[rid] = {
                    "rule_id": rid,
                    "error": "条件谓词大小写与事实集不一致(应为): "
                             + ", ".join(sorted(set(missing))),
                    "conclusions": [],
                    "action_results": [],
                }
        for row in selected:
            rid = str(row.get("id") or "")
            if rid in errors:
                continue
            per[rid] = {
                "rule_id": rid,
                "name": row.get("name"),
                "conclusions": [],
                "action_results": [],
                "action_types": [a.get("type") for a in (row.get("actions") or [])],
            }
        if id_map:
            inference = reasoner.infer_with_results(facts, None)
            for res in inference:
                rid = id_map.get(str(getattr(res.rule_used, "rule_id", "") or ""))
                if rid and rid in per:
                    per[rid]["conclusions"].append(res.conclusion)
        return list(errors.values()) + list(per.values())

    per_rule = await asyncio.to_thread(_run)

    # WS 收口:动作产生的 rule_event 统一广播(路由运行在事件循环内,直接 await)。
    manager = getattr(request.app.state, "ws_manager", None)
    if manager is not None and outbox:
        for ev in outbox:
            try:
                await manager.broadcast("rule_event", ev)
            except Exception:  # noqa: BLE001
                logger.warning("rule_event broadcast failed", exc_info=True)

    return {
        "matched": sum(len(r.get("conclusions") or []) for r in per_rule),
        "rules_evaluated": len(selected),
        "events_emitted": len(outbox),
        "results": per_rule,
        "events": outbox,
    }
