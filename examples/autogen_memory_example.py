"""
AutoGen Memory with Semantica

Shows how SemanticaMemory recalls stored memories together with related facts
from a ContextGraph, and how AutoGen agents query the same graph through tools.
It calls the memory and tool interfaces directly, so no API key is needed.

    pip install "semantica[autogen]"
    python examples/autogen_memory_example.py

Run it from the repository root. To use the memory with a real agent, pass it to
``AssistantAgent(..., memory=[memory], tools=[SemanticaKGTool(graph)])``.
"""

from __future__ import annotations

import asyncio

from autogen_core import CancellationToken
from autogen_core.memory import MemoryContent, MemoryMimeType
from autogen_core.model_context import BufferedChatCompletionContext
from autogen_core.models import UserMessage

from integrations.autogen import SemanticaDecisionTool, SemanticaMemory
from semantica.context import ContextGraph


async def main() -> None:
    graph = ContextGraph()
    graph.add_node("alice", "person", content="Alice leads the platform team")
    graph.add_node("apollo", "project", content="Apollo ships in May")
    graph.add_edge("alice", "apollo", "owns")
    graph.record_decision(
        category="planning",
        scenario="Move the Apollo launch",
        reasoning="Security review is still open",
        outcome="postponed to May",
        confidence=0.9,
    )

    memory = SemanticaMemory(graph, name="assistant")
    await memory.add(
        MemoryContent(
            content="Alice prefers short status updates",
            mime_type=MemoryMimeType.TEXT,
        )
    )

    # AssistantAgent calls update_context() at the start of every run.
    context = BufferedChatCompletionContext(buffer_size=10)
    await context.add_message(UserMessage(content="Write to Alice", source="user"))
    await memory.update_context(context)
    for message in await context.get_messages():
        print(f"[{message.type}] {message.content}")

    # Agents call tools with JSON arguments, like this.
    decisions = await SemanticaDecisionTool(graph).run_json(
        {"query": "Apollo"}, CancellationToken()
    )
    print(f"\nDecisions: {decisions}")


if __name__ == "__main__":
    asyncio.run(main())
