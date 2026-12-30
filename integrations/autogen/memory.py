"""
SemanticaMemory — AutoGen ``Memory`` backed by a Semantica ``ContextGraph``.

Memories are stored as graph nodes, so one query recalls both what an agent
was told and what the knowledge graph already knows. Matching nodes are then
expanded along graph edges for ``hops`` steps.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ._shared import (
    AUTOGEN_AVAILABLE,
    AUTOGEN_IMPORT_ERROR,
    active_neighbors,
    run_in_thread,
    search_nodes,
)

# ---------------------------------------------------------------------------
# Optional: AutoGen core
# ---------------------------------------------------------------------------
_Memory: Any = object

if AUTOGEN_AVAILABLE:
    from autogen_core.memory import Memory as _Memory  # type: ignore
    from autogen_core.memory import (
        MemoryContent,
        MemoryQueryResult,
        UpdateContextResult,
    )
    from autogen_core.models import SystemMessage, UserMessage

MEMORY_NODE_TYPE = "memory"


def _require_autogen() -> None:
    if not AUTOGEN_AVAILABLE:
        raise RuntimeError(AUTOGEN_IMPORT_ERROR)


def _content_text(content: Any) -> str:
    """Text to store or search for; raises TypeError for binary content."""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        return json.dumps(content, ensure_ascii=False)
    raise TypeError(
        "SemanticaMemory supports text, markdown and JSON content, "
        f"got {type(content).__name__}"
    )


class SemanticaMemory(_Memory):  # type: ignore[misc]
    """AutoGen memory over a Semantica ``ContextGraph``.

    The graph is owned by the caller: it can be pre-populated, shared between
    agents, and persisted with ``ContextGraph.save_to_file``.

    Args:
        graph: A semantica.context.ContextGraph instance.
        name: Identifies the memories written by this instance; ``clear()``
            only removes those. Pass a stable name to keep managing the same
            memories after reloading a graph. Generated if omitted.
        top_k: Maximum number of nodes matched by a query (default 5).
        hops: Number of graph-edge expansion hops (default 1, 0 disables).
            Each match contributes at most ``top_k`` neighbors.
        min_score: Drop matches scoring below this fraction of matched query
            words (default 0.0).

    Example:
        >>> memory = SemanticaMemory(graph, name="assistant")
        >>> agent = AssistantAgent("assistant", model_client, memory=[memory])
    """

    def __init__(
        self,
        graph: Any,
        name: Optional[str] = None,
        top_k: int = 5,
        hops: int = 1,
        min_score: float = 0.0,
    ) -> None:
        self.graph = graph
        self.name = name or f"semantica_memory_{uuid.uuid4().hex[:8]}"
        self.top_k = top_k
        self.hops = hops
        self.min_score = min_score

    async def add(self, content: Any, cancellation_token: Any = None) -> None:
        """Store a ``MemoryContent`` as a graph node.

        Cancelling the token before the write starts stores nothing. A write
        that has already started completes and ``add`` returns normally, so
        a stored memory is never reported as cancelled. Cancelling the awaiting
        task directly, instead of the token, does not give that guarantee.

        Raises:
            asyncio.CancelledError: If the token was cancelled before the write.
            TypeError: If the content is an image or bytes.
            ValueError: If the content is blank.
        """
        _require_autogen()
        # Not linked to the token: cancelling the wait cannot stop the thread.
        if not await asyncio.to_thread(self._add, content, cancellation_token):
            raise asyncio.CancelledError()

    async def query(
        self, query: Any, cancellation_token: Any = None, **kwargs: Any
    ) -> Any:
        """Return matching nodes, best first, followed by their neighbors.

        Args:
            query: A string or ``MemoryContent``.
            cancellation_token: Optional token to cancel the operation.
            **kwargs: Accepted for protocol compatibility and ignored.

        Returns:
            A ``MemoryQueryResult``. Each entry's metadata carries ``node_id``,
            ``node_type`` and ``score``; neighbors carry ``relationship`` and
            ``hop`` in place of ``score``.
        """
        _require_autogen()
        text = _content_text(getattr(query, "content", query))
        results = await run_in_thread(self._query, cancellation_token, text)
        return MemoryQueryResult(results=results)

    async def update_context(self, model_context: Any) -> Any:
        """Add memories relevant to the latest user message to the context."""
        _require_autogen()
        messages = await model_context.get_messages()
        latest = next(
            (m for m in reversed(messages) if isinstance(m, UserMessage)), None
        )
        if latest is None:
            return UpdateContextResult(memories=MemoryQueryResult(results=[]))

        parts = [latest.content] if isinstance(latest.content, str) else latest.content
        memories = await self.query(" ".join(p for p in parts if isinstance(p, str)))
        if memories.results:
            lines = [
                f"{i}. {_content_text(memory.content)}"
                for i, memory in enumerate(memories.results, 1)
            ]
            await model_context.add_message(
                SystemMessage(content="\nRelevant memory content:\n" + "\n".join(lines))
            )
        return UpdateContextResult(memories=memories)

    async def clear(self) -> None:
        """Purge the memories stored under this instance's ``name``.

        Other graph content, including other instances' memories, is kept.
        """
        await asyncio.to_thread(self._clear)

    async def close(self) -> None:
        """No-op: the caller owns the graph."""

    # -- synchronous graph work, run in a worker thread ---------------------
    def _add(self, content: Any, cancellation_token: Any) -> bool:
        """Store the content; return False if cancelled before the write."""
        text = _content_text(content.content)
        if not text.strip():
            raise ValueError("SemanticaMemory cannot store blank content")
        mime_type = content.mime_type
        if cancellation_token is not None and cancellation_token.is_cancelled():
            return False
        self.graph.add_node(
            f"memory_{uuid.uuid4().hex}",
            MEMORY_NODE_TYPE,
            content=text,
            memory_name=self.name,
            mime_type=getattr(mime_type, "value", mime_type),
            is_json_object=isinstance(content.content, dict),
            created_at=datetime.now(timezone.utc).isoformat(),
            # Nested so that user keys cannot collide with node fields.
            user_metadata=dict(content.metadata or {}),
        )
        return True

    def _query(self, text: str) -> List[Any]:
        hits = [
            hit
            for hit in search_nodes(self.graph, text, self.top_k)
            if hit["score"] >= self.min_score
        ]
        # Matches first, so that a match which is also another match's
        # neighbor keeps its score.
        found: Dict[str, Dict[str, Any]] = {
            hit["node"]["id"]: {"score": hit["score"]} for hit in hits
        }
        if self.hops > 0:
            for node_id in list(found):
                neighbors = [
                    n
                    for n in active_neighbors(self.graph, node_id, self.hops)
                    if n["id"] not in found
                ]
                for neighbor in neighbors[: self.top_k]:
                    found[neighbor["id"]] = {
                        "relationship": neighbor["relationship"],
                        "hop": neighbor["hop"],
                    }

        results = []
        for node_id, extra in found.items():
            node = self.graph.find_node(node_id)
            if node is not None:
                results.append(self._to_memory_content(node, extra))
        return results

    @staticmethod
    def _to_memory_content(node: Dict[str, Any], extra: Dict[str, Any]) -> Any:
        stored = node["metadata"]
        content = node["content"]
        if node["type"] == MEMORY_NODE_TYPE and stored.get("is_json_object"):
            content = json.loads(content)
        return MemoryContent(
            content=content,
            mime_type=stored.get("mime_type") or "text/plain",
            metadata={
                **(stored.get("user_metadata") or {}),
                "node_id": node["id"],
                "node_type": node["type"],
                **extra,
            },
        )

    def _clear(self) -> None:
        for node in self.graph.find_nodes(node_type=MEMORY_NODE_TYPE):
            if node["metadata"].get("memory_name") == self.name:
                self.graph.purge_node(node["id"], reason="SemanticaMemory.clear")
