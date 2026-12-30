# Semantica × AutoGen

Give AutoGen agents a memory backed by a Semantica `ContextGraph`, plus tools
for querying the graph and the decision log.

## Install

```bash
pip install "semantica[autogen]"
# AssistantAgent and the OpenAI client used below:
pip install autogen-agentchat "autogen-ext[openai]"
```

`autogen-core` pins protobuf to 5.29.x, so this extra is not part of
`semantica[all]`.

## Memory

```python
import asyncio

from autogen_agentchat.agents import AssistantAgent
from autogen_core.memory import MemoryContent, MemoryMimeType
from autogen_ext.models.openai import OpenAIChatCompletionClient

from integrations.autogen import SemanticaMemory
from semantica.context import ContextGraph


async def main() -> None:
    graph = ContextGraph()
    graph.add_node("alice", "person", content="Alice leads the platform team")
    graph.add_node("apollo", "project", content="Apollo ships in May")
    graph.add_edge("alice", "apollo", "owns")

    memory = SemanticaMemory(graph, name="assistant", top_k=5, hops=1)
    await memory.add(
        MemoryContent(content="Alice prefers short updates", mime_type=MemoryMimeType.TEXT)
    )

    agent = AssistantAgent(
        "assistant",
        model_client=OpenAIChatCompletionClient(model="gpt-4o"),
        memory=[memory],
    )
    print(await agent.run(task="Draft a status update for Alice"))


asyncio.run(main())
```

- Memories are graph nodes. A query matches both stored memories and existing
  graph knowledge, then follows outgoing edges for `hops` steps.
- Matching is by keyword (`ContextGraph.query`), not by embedding. Raise
  `min_score` to drop nodes that match only a few words of the query.
- Retracted and expired nodes are never recalled, and retracted and expired edges
  are never followed.
- Agents can share a graph. `clear()` only purges memories written under the same
  `name`, so give each memory its own; one is generated if you omit it.
- Text, markdown and JSON content are supported. Images and bytes raise `TypeError`.
- The graph is yours to persist: use `graph.save_to_file(...)` and
  `load_from_file(...)`, and reuse the same `name` afterwards.

## Agent tools

```python
from integrations.autogen import SemanticaDecisionTool, SemanticaKGTool

agent = AssistantAgent(
    "analyst",
    model_client=model_client,
    tools=[SemanticaKGTool(graph), SemanticaDecisionTool(graph)],
)
```

- `semantica_query_graph` — keyword / natural-language query over the graph
- `semantica_query_decisions` — search recorded decisions by scenario; an empty
  query returns aggregate insights

## Example

[`examples/autogen_memory_example.py`](../../examples/autogen_memory_example.py)
runs offline, without an API key.

## Compatibility

- Requires `autogen-core >= 0.7.5`.
- Without `autogen-core` everything remains importable: `SemanticaMemory`
  operations raise `RuntimeError`, and the tools' `build()` returns `None`.
  Branch on `AUTOGEN_AVAILABLE`.
- The live graph cannot be written to an AutoGen component config, so
  `dump_component()` is not supported for these classes.
