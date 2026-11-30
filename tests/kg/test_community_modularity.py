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
