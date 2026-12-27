"""Modularity is zero for one community and negative when an edge is split."""

from semantica.kg.community_detector import CommunityDetector


def test_triangle_in_one_community_has_zero_modularity():
    graph = {
        "entities": [{"id": "A"}, {"id": "B"}, {"id": "C"}],
        "relationships": [
            {"source": "A", "target": "B"},
            {"source": "B", "target": "C"},
            {"source": "A", "target": "C"},
        ],
    }

    metrics = CommunityDetector().calculate_community_metrics(
        graph, {"communities": [["A", "B", "C"]]}
    )

    assert metrics["modularity"] == 0.0


def test_splitting_one_edge_into_two_communities_is_negative():
    graph = {
        "entities": [{"id": "A"}, {"id": "B"}],
        "relationships": [{"source": "A", "target": "B"}],
    }

    metrics = CommunityDetector().calculate_community_metrics(
        graph, {"communities": [["A"], ["B"]]}
    )

    assert metrics["modularity"] == -0.5


def test_a_self_loop_scores_like_the_newman_formula():
    """A-A plus A-B split into single node communities scores -1/8.

    The self loop is one edge with two stubs on A. Two communities give
    l/m - (d/2m)^2 per community, that is (1/2 - 9/16) + (0 - 1/16) = -1/8.
    Counting the self loop once gives -2/9 instead.
    """
    graph = {
        "entities": [{"id": "A"}, {"id": "B"}],
        "relationships": [
            {"source": "A", "target": "A"},
            {"source": "A", "target": "B"},
        ],
    }

    metrics = CommunityDetector().calculate_community_metrics(
        graph, {"communities": [["A"], ["B"]]}
    )

    assert metrics["modularity"] == -0.125


def test_a_self_loop_graph_kept_in_one_community_scores_zero():
    graph = {
        "entities": [{"id": "A"}, {"id": "B"}],
        "relationships": [
            {"source": "A", "target": "A"},
            {"source": "A", "target": "B"},
        ],
    }

    metrics = CommunityDetector().calculate_community_metrics(
        graph, {"communities": [["A", "B"]]}
    )

    assert metrics["modularity"] == 0.0
