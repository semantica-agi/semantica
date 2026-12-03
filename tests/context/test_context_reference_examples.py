"""The ``docs/reference/context.md`` GraphRAG example runs.

The page told readers to call ``context.load_graph("company_kg.json")``.
``AgentContext`` has no ``load_graph``, so the example raised
``AttributeError`` on the line that was supposed to supply the graph every
later line depends on.

The method it meant is real and one hop away: persistence lives on the
``ContextGraph``, as ``load_from_file`` / ``save_to_file``. Documenting it on
``AgentContext`` was a wrong receiver, not a missing feature -- so this test
executes the page's own block rather than a copy, to keep the page and the
API from drifting apart again.
"""

import re
import textwrap
from pathlib import Path

import pytest

from semantica.context import AgentContext, ContextGraph
from semantica.vector_store import VectorStore

PAGE = Path(__file__).parents[2] / "docs" / "reference" / "context.md"


def _tab_block(tab_title):
    """The first ```python block after the ``<Tab title=...>`` marker.

    Raises rather than returning None: a renamed tab should fail loudly
    instead of silently skipping the example it was meant to check.
    """
    text = PAGE.read_text(encoding="utf-8")
    start = text.index(f'<Tab title="{tab_title}">')
    match = re.search(r"```python\n(.*?)```", text[start:], re.DOTALL)
    assert match, f"no python block under tab {tab_title!r}"
    return textwrap.dedent(match.group(1))


def _runnable(source, kg_path):
    """Two substitutions, so the block can execute in the test environment.

    Only the backend and the graph's path change. Every attribute and method
    name the page documents is executed exactly as written, which is the part
    that drifts.
    """
    source = source.replace(
        'VectorStore(backend="faiss", dimension=768)',
        'VectorStore(backend="inmemory", dimension=64)',
    )
    source = source.replace('"company_kg.json"', repr(str(kg_path)))
    return source


@pytest.fixture
def prebuilt_graph(tmp_path):
    """A saved ContextGraph, standing in for the page's ``company_kg.json``."""
    source = ContextGraph()
    source.add_node("apple", {"label": "Company", "content": "Apple Inc."})
    source.add_node("jobs", {"label": "Person", "content": "Steve Jobs"})
    source.add_edge("jobs", "apple", "founded")
    path = tmp_path / "company_kg.json"
    source.save_to_file(path, format="json")
    assert path.exists()
    return path


def test_graphrag_query_block_runs(prebuilt_graph):
    """The page's GraphRAG tab executes and loads the graph it claims to."""
    source = _runnable(_tab_block("GraphRAG Query"), prebuilt_graph)
    namespace = {}
    exec(compile(source, "<context.md: GraphRAG Query>", "exec"), namespace)

    graph = namespace["context"].knowledge_graph
    assert graph.has_node("apple")
    assert graph.stats()["edge_count"] == 1
    # The block's own retrieval call bound this.
    assert isinstance(namespace["results"], list)


def test_agent_context_has_no_load_graph():
    """Pins the receiver the page now uses.

    ``load_graph`` is the name the page used to document. If it ever becomes
    real, the page should say so deliberately rather than by coincidence.
    """
    assert not hasattr(AgentContext, "load_graph")
    assert hasattr(ContextGraph, "load_from_file")
    assert hasattr(ContextGraph, "save_to_file")


def test_agent_context_load_is_not_the_same_thing():
    """Why this was not fixed by renaming ``load_graph`` to ``load``.

    ``AgentContext.load`` exists, so a rename would have been the obvious
    patch, and it would have been wrong: it restores whole-context state
    from a directory written by ``save``, not a knowledge graph from a JSON
    file. Its docstring and signature both say directory.
    """
    import inspect

    assert hasattr(AgentContext, "load")
    doc = inspect.getdoc(AgentContext.load) or ""
    assert "Directory path" in doc

    # ContextGraph.load_from_file is the one that takes a JSON file.
    graph_doc = inspect.getdoc(ContextGraph.load_from_file) or ""
    assert "JSON" in graph_doc


def test_graph_persistence_round_trips(tmp_path):
    """The documented call actually restores nodes and edges.

    Without this, the example could name a real method that quietly loaded
    nothing, and the test above would still pass on an empty graph.
    """
    source = ContextGraph()
    source.add_node("a", {"label": "Thing"})
    source.add_node("b", {"label": "Thing"})
    source.add_edge("a", "b", "relates_to")
    path = tmp_path / "kg.json"
    source.save_to_file(path, format="json")

    restored = ContextGraph()
    assert restored.stats()["node_count"] == 0
    restored.load_from_file(path)

    assert restored.stats()["node_count"] == 2
    assert restored.stats()["edge_count"] == 1
    assert restored.has_node("a") and restored.has_node("b")


def test_retrieve_accepts_use_graph_as_documented():
    """The keyword the block passes on the line after the load."""
    import inspect

    signature = inspect.signature(AgentContext.retrieve)
    assert "use_graph" in signature.parameters

    context = AgentContext(
        vector_store=VectorStore(backend="inmemory", dimension=64),
        knowledge_graph=ContextGraph(),
    )
    assert isinstance(
        context.retrieve("anything", use_graph=True, max_results=10), list
    )
