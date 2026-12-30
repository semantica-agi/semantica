"""
SemanticaKGTool / SemanticaDecisionTool — AutoGen ``BaseTool`` adapters for
agents that look things up on demand.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from ._shared import AUTOGEN_AVAILABLE, run_in_thread, search_nodes


class QueryGraphInput(BaseModel):
    query: str = Field(..., description="Natural-language or keyword graph query")
    limit: int = Field(10, description="Maximum matching nodes to return")


class QueryDecisionsInput(BaseModel):
    query: str = Field(
        "",
        description="Keywords to search decision scenarios; empty returns insights",
    )
    limit: int = Field(10, description="Maximum results when searching by keyword")


# ---------------------------------------------------------------------------
# Optional: AutoGen core
# ---------------------------------------------------------------------------
_KGToolBase: Any = object
_DecisionToolBase: Any = object

if AUTOGEN_AVAILABLE:
    from autogen_core.tools import BaseTool

    _KGToolBase = BaseTool[QueryGraphInput, str]  # type: ignore[type-var]
    _DecisionToolBase = BaseTool[QueryDecisionsInput, str]  # type: ignore[type-var]


def _json(payload: Any) -> str:
    return json.dumps(payload, default=str, ensure_ascii=False)


class SemanticaKGTool(_KGToolBase):  # type: ignore[misc]
    """AutoGen tool for querying a Semantica ``ContextGraph``.

    Args:
        graph: A semantica.context.ContextGraph instance.

    Example:
        >>> agent = AssistantAgent("a", model_client, tools=[SemanticaKGTool(graph)])
    """

    def __init__(self, graph: Any) -> None:
        if AUTOGEN_AVAILABLE:
            super().__init__(
                QueryGraphInput,
                str,
                "semantica_query_graph",
                "Query Semantica's shared context graph with a natural-language "
                "keyword query. Returns matching nodes as JSON.",
            )
        self.graph = graph

    def build(self) -> Any:
        """Return this tool, or None if autogen-core is missing."""
        return self if AUTOGEN_AVAILABLE else None

    async def run(self, args: QueryGraphInput, cancellation_token: Any = None) -> str:
        """Return matching nodes as JSON, or ``{"error": ...}`` on failure."""
        try:
            return _json(
                await run_in_thread(
                    search_nodes,
                    cancellation_token,
                    self.graph,
                    args.query,
                    args.limit,
                )
            )
        except Exception as exc:
            return _json({"error": str(exc)})


class SemanticaDecisionTool(_DecisionToolBase):  # type: ignore[misc]
    """AutoGen tool for searching Semantica's recorded decision log.

    Args:
        graph: A semantica.context.ContextGraph instance.
    """

    def __init__(self, graph: Any) -> None:
        if AUTOGEN_AVAILABLE:
            super().__init__(
                QueryDecisionsInput,
                str,
                "semantica_query_decisions",
                "Search Semantica's recorded decision log by scenario keywords. "
                "Returns decisions with their reasoning and outcome as JSON.",
            )
        self.graph = graph

    def build(self) -> Any:
        """Return this tool, or None if autogen-core is missing."""
        return self if AUTOGEN_AVAILABLE else None

    async def run(
        self, args: QueryDecisionsInput, cancellation_token: Any = None
    ) -> str:
        """Return decisions as JSON, or ``{"error": ...}`` on failure."""
        try:
            if args.query:
                return _json(
                    await run_in_thread(
                        search_nodes,
                        cancellation_token,
                        self.graph,
                        args.query,
                        args.limit,
                        "decision",
                    )
                )
            return _json(
                await run_in_thread(
                    self.graph.get_decision_insights, cancellation_token
                )
            )
        except Exception as exc:
            return _json({"error": str(exc)})
