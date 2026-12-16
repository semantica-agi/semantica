"""Bridge detection must not report cycle edges or already-disconnected graphs.

``identify_bridges`` removed every edge into ``target`` from every adjacency
list and compared the remaining component count to ``1``. Removing a triangle
edge therefore also removed a sibling edge, and any edge of an already split
graph looked like a bridge. Only the tested edge may be removed, and the count
must be compared against the original graph.
"""

from semantica.kg import ConnectivityAnalyzer


def _graph(edges):
    nodes = sorted({node for edge in edges for node in edge})
    return {
        "entities": [{"id": node} for node in nodes],
        "relationships": [
            {"source": source, "target": target, "type": "LINKS"}
            for source, target in edges
        ],
    }


def _normalized(edges):
    return sorted(
        tuple(sorted((edge["source"], edge["target"])))
        if isinstance(edge, dict) else tuple(sorted(edge))
        for edge in edges
    )


def test_triangle_has_no_bridges():
    graph = _graph([("A", "B"), ("B", "C"), ("C", "A")])
    assert ConnectivityAnalyzer().identify_bridges(graph)["bridges"] == []


def test_two_triangles_joined_by_one_edge():
    graph = _graph([
        ("A", "B"), ("B", "C"), ("C", "A"),
        ("C", "D"),
        ("D", "E"), ("E", "F"), ("F", "D"),
    ])
    result = ConnectivityAnalyzer().identify_bridges(graph)
    assert _normalized(result["bridges"]) == [("C", "D")]
    assert result["num_bridges"] == 1


def test_two_disjoint_triangles_have_no_bridges():
    graph = _graph([
        ("A", "B"), ("B", "C"), ("C", "A"),
        ("D", "E"), ("E", "F"), ("F", "D"),
    ])
    assert ConnectivityAnalyzer().identify_bridges(graph)["bridges"] == []


def test_path_edges_are_all_bridges():
    graph = _graph([("A", "B"), ("B", "C")])
    assert _normalized(ConnectivityAnalyzer().identify_bridges(graph)["bridges"]) == [
        ("A", "B"), ("B", "C")
    ]


def test_analyze_graph_structure_reports_no_bridges_on_a_cycle():
    graph = _graph([("A", "B"), ("B", "C"), ("C", "A")])
    structure = ConnectivityAnalyzer().analyze_graph_structure(graph)
    bridges = structure.get("bridges", structure.get("bridge_edges", []))
    assert _normalized(bridges) == []
