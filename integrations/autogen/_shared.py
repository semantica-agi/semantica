"""
Shared AutoGen availability probe and graph helpers.

``autogen-core`` is probed once here, instead of once per module, so the
exported ``AUTOGEN_AVAILABLE`` flag always describes the whole integration.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from typing import Any, Callable, Dict, List, Optional

from semantica.utils.logging import get_logger

logger = get_logger(__name__)

AUTOGEN_AVAILABLE = False
AUTOGEN_IMPORT_ERROR: Optional[str] = None

try:
    from autogen_core.memory import Memory  # noqa: F401
    from autogen_core.tools import BaseTool  # noqa: F401

    AUTOGEN_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only without autogen
    AUTOGEN_IMPORT_ERROR = (
        "autogen-core is not installed. Install with: pip install autogen-core"
    )
    logger.debug(AUTOGEN_IMPORT_ERROR)


async def run_in_thread(
    func: Callable[..., Any], cancellation_token: Any, *args: Any
) -> Any:
    """Run a graph read off the event loop, honouring cancellation.

    Cancelling stops the wait and drops work still queued. A read that has
    already started runs to completion and its result is discarded.
    """
    future = asyncio.ensure_future(asyncio.to_thread(func, *args))
    if cancellation_token is not None:
        cancellation_token.link_future(future)
    return await future


def is_active(graph: Any, node_id: str) -> bool:
    """Whether a node exists and is inside its validity window.

    ``ContextGraph.query`` also returns retracted and expired nodes, which must
    not be presented to an agent as current.
    """
    node = graph.nodes.get(node_id)
    return node is not None and node.is_active()


def active_neighbors(graph: Any, node_id: str, hops: int) -> List[Dict[str, Any]]:
    """Nodes reachable from ``node_id`` using only active edges and nodes.

    ``ContextGraph.get_neighbors`` ignores validity windows, so it follows
    retracted edges and walks through retracted nodes.

    Args:
        graph: A semantica.context.ContextGraph instance.
        node_id: Node to start from.
        hops: Maximum number of outgoing edges to follow.

    Returns:
        Dicts with ``id``, ``relationship`` and ``hop``, nearest first.
    """
    neighbors: List[Dict[str, Any]] = []
    visited = {node_id}
    queue = deque([(node_id, 0)])
    with graph._lock:
        while queue:
            current_id, hop = queue.popleft()
            if hop >= hops:
                continue
            for edge in graph._adjacency.get(current_id, []):
                target_id = edge.target_id
                if (
                    target_id in visited
                    or not edge.is_active()
                    or not is_active(graph, target_id)
                ):
                    continue
                visited.add(target_id)
                queue.append((target_id, hop + 1))
                neighbors.append(
                    {"id": target_id, "relationship": edge.edge_type, "hop": hop + 1}
                )
    return neighbors


def search_nodes(
    graph: Any, query: str, limit: int, node_type: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Keyword-search the active nodes of a ``ContextGraph``.

    Punctuation is dropped from the query first, because ``ContextGraph.query``
    splits on whitespace only and "Alice?" would not match "Alice".

    Args:
        graph: A semantica.context.ContextGraph instance.
        query: Natural-language or keyword query.
        limit: Maximum number of hits to return.
        node_type: Only return nodes of this type (case-insensitive).

    Returns:
        ``ContextGraph.query`` hits (``node``, ``score``, ``content``), best first.
    """
    hits = [
        hit
        for hit in graph.query(" ".join(re.findall(r"\w+", query)))
        if is_active(graph, hit["node"]["id"])
        and (node_type is None or str(hit["node"]["type"]).lower() == node_type.lower())
    ]
    return hits[: max(limit, 0)]
