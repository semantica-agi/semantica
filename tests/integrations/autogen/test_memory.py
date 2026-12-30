"""Tests for SemanticaMemory against the real autogen-core ``Memory`` protocol."""

from __future__ import annotations

import asyncio
import threading

import pytest

pytest.importorskip("autogen_core")

from autogen_core import CancellationToken  # noqa: E402
from autogen_core.memory import Memory, MemoryContent, MemoryMimeType  # noqa: E402
from autogen_core.model_context import BufferedChatCompletionContext  # noqa: E402
from autogen_core.models import SystemMessage, UserMessage  # noqa: E402

from integrations.autogen import SemanticaKGTool, SemanticaMemory  # noqa: E402
from semantica.context import ContextGraph  # noqa: E402


@pytest.fixture
def graph():
    return ContextGraph(advanced_analytics=False)


def _text(text, /, **metadata):
    return MemoryContent(
        content=text, mime_type=MemoryMimeType.TEXT, metadata=metadata or None
    )


def _query(memory, query):
    return asyncio.run(memory.query(query)).results


def test_add_and_query_round_trip(graph):
    memory = SemanticaMemory(graph)
    assert isinstance(memory, Memory)
    # Keys that match node fields must survive as user metadata.
    asyncio.run(
        memory.add(_text("Alice prefers tea", content="x", node_type="y", tag="z"))
    )

    (result,) = _query(memory, "What does Alice prefer?")
    assert result.content == "Alice prefers tea"
    assert result.mime_type == "text/plain"
    assert result.metadata["content"] == "x"
    assert result.metadata["tag"] == "z"
    assert result.metadata["node_type"] == "memory"
    assert result.metadata["score"] > 0
    assert _query(memory, _text("unrelated")) == []


def test_json_content_round_trips(graph):
    memory = SemanticaMemory(graph)
    payload = {"city": "Zürich", "units": "metric"}
    asyncio.run(
        memory.add(MemoryContent(content=payload, mime_type=MemoryMimeType.JSON))
    )
    (result,) = _query(memory, "Zürich")
    assert result.content == payload
    assert result.mime_type == "application/json"


def test_unsupported_and_blank_content_is_rejected(graph):
    memory = SemanticaMemory(graph)
    with pytest.raises(TypeError, match="bytes"):
        asyncio.run(
            memory.add(MemoryContent(content=b"x", mime_type=MemoryMimeType.BINARY))
        )
    with pytest.raises(ValueError, match="blank"):
        asyncio.run(memory.add(_text("  ")))
    assert not graph.nodes


def test_query_expands_matches_along_edges(graph):
    graph.add_node("alice", "person", content="Alice is a developer")
    graph.add_node("apollo", "project", content="Apollo launches in May")
    graph.add_edge("alice", "apollo", "works_on")

    results = _query(SemanticaMemory(graph), "Alice")
    assert [r.metadata["node_id"] for r in results] == ["alice", "apollo"]
    assert results[1].metadata["relationship"] == "works_on"
    assert results[1].metadata["hop"] == 1

    assert len(_query(SemanticaMemory(graph, hops=0), "Alice")) == 1


def test_query_limits_matches_and_neighbors(graph):
    graph.add_node("hub", "topic", content="hub")
    for i in range(5):
        graph.add_node(f"n{i}", "topic", content=f"leaf {i}")
        graph.add_edge("hub", f"n{i}", "links")
    assert len(_query(SemanticaMemory(graph, top_k=2), "hub")) == 3
    assert len(_query(SemanticaMemory(graph, top_k=2, hops=0), "leaf")) == 2


def test_min_score_filters_weak_matches(graph):
    graph.add_node("alice", "person", content="Alice")
    assert _query(SemanticaMemory(graph, min_score=0.5), "Alice of nowhere") == []
    assert len(_query(SemanticaMemory(graph, min_score=0.5), "Alice")) == 1


def test_retracted_nodes_are_not_recalled(graph):
    graph.add_node("alice", "person", content="Alice")
    graph.add_node("apollo", "project", content="Apollo")
    graph.add_edge("alice", "apollo", "works_on")
    graph.retract_node("apollo", at="2020-01-01T00:00:00+00:00")
    results = _query(SemanticaMemory(graph), "Alice")
    assert [r.metadata["node_id"] for r in results] == ["alice"]


@pytest.mark.parametrize("closed", ["retracted", "expired"])
def test_inactive_edges_are_not_followed(graph, closed):
    graph.add_node("alice", "person", content="Alice")
    graph.add_node("apollo", "project", content="Apollo")
    past = "2020-01-01T00:00:00+00:00"
    graph.add_edge(
        "alice", "apollo", "works_on", valid_until=past if closed == "expired" else None
    )
    if closed == "retracted":
        assert graph.retract_edge(graph.edges[0].edge_id, at=past)
    results = _query(SemanticaMemory(graph), "Alice")
    assert [r.metadata["node_id"] for r in results] == ["alice"]

    # A second, active edge to the same node is still followed.
    graph.add_edge("alice", "apollo", "advises")
    results = _query(SemanticaMemory(graph), "Alice")
    assert [r.metadata.get("relationship") for r in results] == [None, "advises"]


def test_expansion_does_not_pass_through_inactive_nodes(graph):
    for node_id in ("alice", "apollo", "budget"):
        graph.add_node(node_id, "topic", content=node_id)
    graph.add_edge("alice", "apollo", "works_on")
    graph.add_edge("apollo", "budget", "has")
    memory = SemanticaMemory(graph, hops=2)
    results = _query(memory, "alice")
    assert [r.metadata.get("hop") for r in results] == [None, 1, 2]

    graph.retract_node("apollo", at="2020-01-01T00:00:00+00:00")
    # Reopen the edges, so that only the node itself is inactive.
    for edge in graph.edges:
        edge.valid_until = None
    results = _query(memory, "alice")
    assert [r.metadata["node_id"] for r in results] == ["alice"]


def test_clear_only_removes_own_memories(graph):
    graph.add_node("alice", "person", content="Alice fact")
    first, second = SemanticaMemory(graph), SemanticaMemory(graph)
    asyncio.run(first.add(_text("first fact")))
    asyncio.run(second.add(_text("second fact")))

    asyncio.run(first.clear())
    contents = {r.content for r in _query(second, "fact")}
    assert contents == {"Alice fact", "second fact"}


def test_named_memory_survives_save_and_load(graph, tmp_path):
    path = str(tmp_path / "graph.json")
    asyncio.run(SemanticaMemory(graph, name="m").add(_text("Alice fact", tag="z")))
    graph.save_to_file(path)

    loaded = ContextGraph(advanced_analytics=False)
    loaded.load_from_file(path)
    memory = SemanticaMemory(loaded, name="m")
    (result,) = _query(memory, "Alice")
    assert result.metadata["tag"] == "z"
    asyncio.run(memory.clear())
    assert _query(memory, "Alice") == []


def test_update_context_uses_latest_user_message(graph):
    async def scenario():
        memory = SemanticaMemory(graph)
        await memory.add(_text("Alice prefers tea"))
        await memory.add(_text("Bob prefers coffee"))
        context = BufferedChatCompletionContext(buffer_size=10)
        await context.add_message(UserMessage(content="Hi Bob", source="user"))
        await context.add_message(UserMessage(content=["Alice?"], source="user"))
        result = await memory.update_context(context)
        return result, await context.get_messages()

    result, messages = asyncio.run(scenario())
    assert [m.content for m in result.memories.results] == ["Alice prefers tea"]
    assert isinstance(messages[-1], SystemMessage)
    assert "1. Alice prefers tea" in messages[-1].content
    assert "Bob" not in messages[-1].content


def test_update_context_without_match_leaves_context_unchanged(graph):
    async def scenario():
        context = BufferedChatCompletionContext(buffer_size=10)
        memory = SemanticaMemory(graph)
        await memory.update_context(context)
        await context.add_message(UserMessage(content="Alice?", source="user"))
        result = await memory.update_context(context)
        return result, await context.get_messages()

    result, messages = asyncio.run(scenario())
    assert result.memories.results == []
    assert len(messages) == 1


def test_cancelled_token_stops_add(graph):
    async def scenario():
        token = CancellationToken()
        token.cancel()
        await SemanticaMemory(graph).add(_text("Alice"), token)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(scenario())
    assert not graph.nodes


def test_cancelling_a_started_add_reports_the_stored_memory(graph, monkeypatch):
    started, release = threading.Event(), threading.Event()
    add_node = graph.add_node

    def slow_add_node(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return add_node(*args, **kwargs)

    monkeypatch.setattr(graph, "add_node", slow_add_node)

    async def scenario():
        token = CancellationToken()
        task = asyncio.create_task(SemanticaMemory(graph).add(_text("Alice"), token))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            token.cancel()
            await asyncio.sleep(0.05)
            assert not task.done()
        finally:
            release.set()
        await task

    asyncio.run(scenario())
    assert len(graph.nodes) == 1


def test_assistant_agent_uses_memory_and_tool(graph):
    agents = pytest.importorskip("autogen_agentchat.agents")
    replay = pytest.importorskip("autogen_ext.models.replay")

    async def scenario():
        memory = SemanticaMemory(graph)
        await memory.add(_text("Alice prefers tea"))
        agent = agents.AssistantAgent(
            "assistant",
            model_client=replay.ReplayChatCompletionClient(
                ["Tea."],
                model_info={
                    "vision": False,
                    "function_calling": True,
                    "json_output": False,
                    "family": "unknown",
                    "structured_output": False,
                },
            ),
            memory=[memory],
            tools=[SemanticaKGTool(graph)],
        )
        return await agent.run(task="What does Alice drink?")

    result = asyncio.run(scenario())
    (event,) = [m for m in result.messages if m.type == "MemoryQueryEvent"]
    assert event.content[0].content == "Alice prefers tea"
    assert result.messages[-1].content == "Tea."
