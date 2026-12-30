"""
Shared AutoGen availability probe and graph search helpers.

``autogen-core`` is probed once here, instead of once per module, so the
exported ``AUTOGEN_AVAILABLE`` flag always describes the whole integration.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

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


def is_active(graph: Any, node_id: str) -> bool:
    """Whether a node exists and is inside its validity window.

    ``ContextGraph.query`` and ``get_neighbors`` also return retracted and
    expired nodes, which must not be presented to an agent as current.
    """
    node = graph.nodes.get(node_id)
    return node is not None and node.is_active()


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
