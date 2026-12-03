"""Shared runtime assembly for Explorer entry points."""

import asyncio
import logging
import os
from typing import Dict, Optional

from fastapi import FastAPI

from ..context.agent_memory import AgentMemory
from .session import GraphSession

_logger = logging.getLogger(__name__)

# 服务端自动落盘(断点 A 修复):mutation 后防抖落盘,不再依赖前端在线触发保存。
_AUTOSAVE_DELAY_SECONDS = float(os.environ.get("SEMANTICA_AUTOSAVE_SECONDS", "5"))


def explorer_capabilities(agent_memory: Optional[AgentMemory]) -> Dict[str, bool]:
    """Describe optional Explorer features exposed by the current host."""
    return {"agent_memory": agent_memory is not None}


def install_mutation_bridge(app: FastAPI, session: GraphSession) -> None:
    """Keep Explorer indexes and WebSocket clients in sync with graph writes."""
    if getattr(app.state, "_semantica_mutation_bridge_session", None) is session:
        return
    previous_callback = getattr(session.graph, "mutation_callback", None)

    # 服务端防抖落盘状态(闭包持有;每 bridge 一份)
    autosave_state = {"handle": None, "saving": False, "dirty": False}

    def _schedule_autosave() -> None:
        if _AUTOSAVE_DELAY_SECONDS <= 0:
            return
        if autosave_state["saving"]:
            autosave_state["dirty"] = True
            return
        loop = getattr(app.state, "event_loop", None)
        if loop is None or loop.is_closed():
            return
        if autosave_state["handle"] is not None:
            autosave_state["handle"].cancel()
        autosave_state["handle"] = loop.call_later(
            _AUTOSAVE_DELAY_SECONDS,
            lambda: asyncio.ensure_future(_run_autosave()),
        )

    async def _run_autosave() -> None:
        autosave_state["saving"] = True
        autosave_state["handle"] = None
        try:
            path = session.source_path
            if path:
                await asyncio.to_thread(session.graph.save_to_file, path)
                _logger.info("autosave: graph persisted to %s", path)
        except Exception:
            _logger.exception("autosave failed; in-memory graph intact, will retry on next mutation")
        finally:
            autosave_state["saving"] = False
            if autosave_state["dirty"]:
                autosave_state["dirty"] = False
                _schedule_autosave()

    def on_mutation(event_type: str, entity_id: str, payload: dict) -> None:
        session.handle_graph_mutation(event_type, entity_id, payload)
        if callable(previous_callback):
            previous_callback(event_type, entity_id, payload)
        try:
            _schedule_autosave()
        except Exception:
            _logger.exception("autosave scheduling failed")
        loop = getattr(app.state, "event_loop", None)
        manager = getattr(app.state, "ws_manager", None)
        if loop is None or manager is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(
            manager.broadcast(
                "graph_mutation",
                {
                    "event_type": event_type,
                    "entity_id": entity_id,
                    "payload": payload,
                },
            ),
            loop,
        )

    session.graph.mutation_callback = on_mutation
    app.state._semantica_mutation_bridge = on_mutation
    app.state._semantica_mutation_bridge_session = session
