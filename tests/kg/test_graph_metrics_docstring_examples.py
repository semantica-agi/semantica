"""Run the centrality and connectivity module examples against their sample graphs."""

from doctest import script_from_examples

import pytest

from semantica.kg import centrality_calculator, connectivity_analyzer


def _run_example(module):
    block = module.__doc__.split("Example Usage:\n", 1)[1].split("\nAuthor:", 1)[0]
    namespace = {}
    exec(compile(script_from_examples(block), module.__file__, "exec"), namespace)
    return namespace


def test_centrality_example_ranks_nodes_by_degree():
    ns = _run_example(centrality_calculator)
    assert ns["top_nodes"] == ["A", "D"]
    assert ns["centrality"]["centrality"]["A"] == pytest.approx(3 / 4)
    assert ns["all_centrality"]["centrality_measures"]["degree"] == ns["centrality"]
    scores = ns["pagerank_result"]["centrality"]
    assert set(scores) == {"A", "B", "C", "D", "E"}
    assert sum(scores.values()) == pytest.approx(1.0)


def test_connectivity_example_measures_a_three_node_path():
    ns = _run_example(connectivity_analyzer)
    assert ns["density"] == pytest.approx(2 / 3)
    assert ns["connectivity"]["is_connected"] is True
    assert ns["components"]["component_sizes"] == [3]
    assert ns["paths"]["path"] == ["A", "B", "C"]
    assert set(ns["bridges"]["bridges"]) == {("A", "B"), ("B", "C")}
