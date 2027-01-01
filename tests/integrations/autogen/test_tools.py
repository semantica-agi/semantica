"""
Tests for the AutoGen tools and graph search helper.

These run with or without autogen-core; only the ``BaseTool`` contract test
needs the real package.
"""

from __future__ import annotations

import asyncio
import json
import threading

import pytest

from integrations.autogen import SemanticaDecisionTool, SemanticaKGTool
from integrations.autogen._shared import search_nodes
from integrations.autogen.tools import QueryDecisionsInput, QueryGraphInput
from semantica.context import ContextGraph


@pytest.fixture
def graph():
    graph = ContextGraph(advanced_analytics=False)
    graph.add_node("alice", "person", content="Alice is a developer")
    graph.add_node("bob", "person", content="Bob is a designer")
    return graph


def _run(tool, args):
    return json.loads(asyncio.run(tool.run(args)))


def _record_decision(graph):
    return graph.record_decision(
        category="hiring",
        scenario="Promote Alice",
        reasoning="Strong delivery",
        outcome="approved",
        confidence=0.9,
    )


def test_search_ignores_query_punctuation(graph):
    assert [h["node"]["id"] for h in search_nodes(graph, "Alice?", 5)] == ["alice"]


def test_search_skips_retracted_nodes_before_applying_limit(graph):
    graph.retract_node("alice", at="2020-01-01T00:00:00+00:00")
    hits = search_nodes(graph, "is a", 1)
    assert [h["node"]["id"] for h in hits] == ["bob"]


def test_kg_tool_returns_json_and_honours_limit(graph):
    result = _run(SemanticaKGTool(graph), QueryGraphInput(query="is a", limit=1))
    assert len(result) == 1


def test_decision_tool_only_returns_decisions(graph):
    decision_id = _record_decision(graph)
    result = _run(SemanticaDecisionTool(graph), QueryDecisionsInput(query="Alice"))
    assert [hit["node"]["id"] for hit in result] == [decision_id]
    assert result[0]["node"]["properties"]["reasoning"] == "Strong delivery"


def test_decision_tool_empty_query_uses_insights(graph):
    _record_decision(graph)
    result = _run(SemanticaDecisionTool(graph), QueryDecisionsInput())
    assert result["total_decisions"] == 1


def test_tool_errors_are_json():
    error = _run(SemanticaKGTool(None), QueryGraphInput(query="q"))
    assert "error" in error
    error = _run(SemanticaDecisionTool(None), QueryDecisionsInput(query="q"))
    assert "error" in error


@pytest.mark.parametrize(
    "tool_class, args, method",
    [
        (SemanticaKGTool, QueryGraphInput(query="Alice"), "query"),
        (SemanticaDecisionTool, QueryDecisionsInput(query="Alice"), "query"),
        (SemanticaDecisionTool, QueryDecisionsInput(), "get_decision_insights"),
    ],
)
def test_cancelling_a_tool_call_stops_waiting(
    graph, monkeypatch, tool_class, args, method
):
    token = pytest.importorskip("autogen_core").CancellationToken()
    started, release = threading.Event(), threading.Event()

    def slow(*_):
        started.set()
        release.wait(5)
        return []

    monkeypatch.setattr(graph, method, slow)

    async def scenario():
        task = asyncio.create_task(tool_class(graph).run(args, token))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            token.cancel()
            done, _ = await asyncio.wait({task}, timeout=2)
            assert done and task.cancelled()
        finally:
            release.set()

    asyncio.run(scenario())


def test_tools_satisfy_autogen_contract(graph):
    autogen_core = pytest.importorskip("autogen_core")
    from autogen_core.tools import BaseTool

    tool = SemanticaKGTool(graph)
    assert isinstance(tool, BaseTool)
    assert tool.build() is tool
    assert tool.schema["name"] == "semantica_query_graph"
    assert tool.schema["parameters"]["required"] == ["query"]
    assert isinstance(SemanticaDecisionTool(graph), BaseTool)

    raw = asyncio.run(
        tool.run_json({"query": "Alice"}, autogen_core.CancellationToken())
    )
    assert json.loads(raw)[0]["node"]["id"] == "alice"
