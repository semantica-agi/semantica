---
title: "AutoGen Integration"
description: "Give AutoGen agents a memory backed by a Semantica context graph, plus graph and decision-log tools."
icon: "robot"
---

> A `Memory` implementation and two tools that bring Semantica's context graph to AutoGen agents.

## Installation

```bash
pip install "semantica[autogen]"
```

Requires `autogen-core >= 0.7.5`, which pins protobuf to 5.29.x. For that reason the extra is not part of `semantica[all]`. To run an `AssistantAgent`, also install `autogen-agentchat` and a model client from `autogen-ext`.

## Components at a Glance

- **SemanticaMemory** (`Memory`): stores memories as graph nodes and recalls them together with related graph knowledge.
- **SemanticaKGTool** / **SemanticaDecisionTool** (`BaseTool`): `semantica_query_graph` and `semantica_query_decisions`.

## Component Details

<Tabs>
  <Tab title="SemanticaMemory">
    AutoGen calls the memory before each run and adds what it recalls to the model context.

    ```python
    from autogen_agentchat.agents import AssistantAgent
    from integrations.autogen import SemanticaMemory
    from semantica.context import ContextGraph

    graph = ContextGraph()
    graph.add_node("alice", "person", content="Alice leads the platform team")

    memory = SemanticaMemory(graph, name="assistant", top_k=5, hops=1)
    agent = AssistantAgent("assistant", model_client=model_client, memory=[memory])
    ```

    | Parameter | Default | Description |
    | :------ | :------ | :------------- |
    | `graph` | required | The `ContextGraph` to read and write. You own and persist it |
    | `name` | generated | `clear()` only purges memories written under this name |
    | `top_k` | `5` | Maximum matches, and maximum neighbors per match |
    | `hops` | `1` | Edge expansion depth; `0` disables it |
    | `min_score` | `0.0` | Minimum fraction of query words a match must contain |

    Matching is by keyword, not by embedding. Retracted and expired nodes are never recalled, and retracted and expired edges are never followed. Text, markdown and JSON content are supported.
  </Tab>
  <Tab title="Agent tools">
    ```python
    from integrations.autogen import SemanticaDecisionTool, SemanticaKGTool

    agent = AssistantAgent(
        "analyst",
        model_client=model_client,
        tools=[SemanticaKGTool(graph), SemanticaDecisionTool(graph)],
    )
    ```

    | Tool | Description |
    | :------ | :------------- |
    | `semantica_query_graph` | Keyword / NL query over the shared context graph |
    | `semantica_query_decisions` | Search recorded decisions; an empty query returns insights |
  </Tab>
</Tabs>

Without `autogen-core` the module still imports: memory operations raise `RuntimeError` and `.build()` returns `None`. Branch on `AUTOGEN_AVAILABLE`.
