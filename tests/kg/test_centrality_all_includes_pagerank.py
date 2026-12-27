"""Regression tests for pagerank inside calculate_all_centrality.

The change in #2332 added pagerank to the default result set. Two things have to
hold: an empty graph still returns one entry per measure instead of raising, and
the pagerank rankings use the same {"node", "score"} shape as the other four.
"""

from semantica.kg.centrality_calculator import CentralityCalculator


def test_empty_graph_returns_every_measure_without_raising():
    result = CentralityCalculator().calculate_all_centrality(
        {"entities": [], "relationships": []}
    )

    assert result["total_nodes"] == 0
    assert set(result["types_calculated"]) == {
        "degree",
        "betweenness",
        "closeness",
        "eigenvector",
        "pagerank",
    }
    for name, measure in result["centrality_measures"].items():
        assert measure["centrality"] == {}, name
        assert measure["rankings"] == [], name


def test_pagerank_rankings_match_the_shape_of_the_other_measures():
    graph = {
        "entities": [{"id": "A"}, {"id": "B"}, {"id": "C"}],
        "relationships": [
            {"source": "A", "target": "B", "type": "REL"},
            {"source": "B", "target": "C", "type": "REL"},
        ],
    }

    measures = CentralityCalculator().calculate_all_centrality(graph)["centrality_measures"]

    for name, measure in measures.items():
        assert set(measure["rankings"][0]) == {"node", "score"}, name
    assert set(measures["pagerank"]["centrality"]) == {"A", "B", "C"}
