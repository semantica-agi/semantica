"""
Centrality Calculator Module

This module provides comprehensive centrality measure calculations for knowledge
graphs, helping identify the most important or influential nodes in the graph.

Supported Algorithms:
    - Degree centrality: Measures node connectivity based on number of connections
    - Betweenness centrality: Measures node importance as a bridge between communities
    - Closeness centrality: Measures average distance to all other nodes
    - Eigenvector centrality: Measures influence based on connections to important nodes
    - PageRank: Importance based on link structure (Google's algorithm)

Key Features:
    - Multiple centrality algorithms with different theoretical foundations
    - Centrality ranking and statistical analysis
    - Configurable parameters for iterative algorithms
    - Batch calculation of degree, betweenness, closeness, and eigenvector centrality
    - Sparse matrix operations for large-scale graphs
    - Graph compatibility with NetworkX and custom formats

Main Classes:
    - CentralityCalculator: Comprehensive centrality calculation engine

Methods:
    - calculate_degree_centrality(): Calculate degree-based node importance
    - calculate_betweenness_centrality(): Calculate bridge-based node importance
    - calculate_closeness_centrality(): Calculate distance-based node importance
    - calculate_eigenvector_centrality(): Calculate influence-based node importance
    - calculate_pagerank(): Calculate PageRank scores for nodes
    - calculate_all_centrality(): Calculate degree, betweenness, closeness, and eigenvector centrality

Example Usage:
    >>> from semantica.kg import CentralityCalculator
    >>> graph = {"edges": [("A", "B"), ("A", "C"), ("A", "D"), ("D", "E")]}
    >>> calculator = CentralityCalculator()
    >>> centrality = calculator.calculate_degree_centrality(graph)
    >>> top_nodes = [entry["node"] for entry in centrality["rankings"][:2]]
    >>> all_centrality = calculator.calculate_all_centrality(graph)
    >>> pagerank_result = calculator.calculate_pagerank(graph, damping_factor=0.85)

Author: Semantica Contributors
License: MIT
"""

from collections import deque
from typing import Any, Dict, List, Optional

import numpy as np
from scipy import sparse

from ..utils.logging import get_logger
from ..utils.progress_tracker import get_progress_tracker
from ._graph_view import (
    EdgeTypeIndex,
    build_adjacency,
    build_edge_type_index,
    build_graph_view,
    edge_types_between,
    graph_node_ids,
    graph_node_label,
)


class CentralityCalculator:
    """
    Centrality measures calculation engine.

    This class calculates various centrality measures to identify important
    nodes in knowledge graphs. It supports multiple centrality types and
    can use NetworkX for optimized calculations when available.

    Supported Centrality Types:
        - degree: Number of connections (simplest, fastest)
        - betweenness: Importance as a bridge between nodes
        - closeness: Average distance to all other nodes
        - eigenvector: Influence based on connections to important nodes
        - pagerank: Importance based on link structure (Google's algorithm)

    Example Usage:
        >>> calculator = CentralityCalculator()
        >>> # Calculate single type
        >>> degree = calculator.calculate_degree_centrality(graph)
        >>> # Calculate all types
        >>> all_centrality = calculator.calculate_all_centrality(graph)
    """

    def __init__(self, **config):
        """
        Initialize centrality calculator.

        Sets up the calculator with configuration and attempts to use NetworkX
        for optimized calculations if available, otherwise falls back to
        basic implementations.

        Args:
            **config: Configuration options:
                - calculation_config: Additional calculation configuration
        """
        self.logger = get_logger("centrality_calculator")
        self.config = config

        # Supported centrality types
        self.supported_centrality_types = [
            "degree",
            "betweenness",
            "closeness",
            "eigenvector",
            "pagerank",
        ]

        self.calculation_config = config.get("calculation_config", {})

        # Try to use NetworkX for optimized calculations (optional dependency)
        try:
            import networkx as nx

            self.nx = nx
            self.use_networkx = True
            self.logger.debug("NetworkX available, using optimized implementations")
        except (ImportError, OSError):
            self.nx = None
            self.use_networkx = False
            self.logger.debug(
                "NetworkX not available, using basic implementations. "
                "Install with: pip install networkx"
            )

        # Initialize progress tracker
        self.progress_tracker = get_progress_tracker()
        # Ensure progress tracker is enabled
        if not self.progress_tracker.enabled:
            self.progress_tracker.enabled = True

        self.logger.info("Centrality calculator initialized")

    def calculate_degree_centrality(self, graph: Dict[str, Any]) -> Dict[str, Any]:
        """
        Calculate degree centrality for all nodes in the graph.

        Degree centrality measures the number of direct connections a node has.
        It's the simplest centrality measure and is normalized by the maximum
        possible degree (n-1 for n nodes).

        Args:
            graph: Input graph (dict with "entities" and "relationships" or NetworkX graph)

        Returns:
            Dictionary containing:
                - centrality: Dict mapping node IDs to centrality scores (0.0 to 1.0)
                - rankings: List of nodes ranked by centrality (highest first)
                - max_degree: Maximum degree in the graph
                - total_nodes: Total number of nodes

        Example:
            >>> result = calculator.calculate_degree_centrality(graph)
            >>> top_node = result["rankings"][0]["node"]
            >>> top_score = result["rankings"][0]["score"]
        """
        # Track centrality calculation (only if progress tracker is available)
        tracking_id = None
        if hasattr(self, 'progress_tracker') and self.progress_tracker:
            tracking_id = self.progress_tracker.start_tracking(
                file=None,
                module="kg",
                submodule="CentralityCalculator",
                message="Calculating degree centrality",
            )

        try:
            self.logger.info("Calculating degree centrality")

            if tracking_id:
                self.progress_tracker.update_tracking(
                    tracking_id, message="Processing graph structure..."
                )
            # Use NetworkX if available for faster calculation
            if self.use_networkx:
                try:
                    nx_graph = self._to_networkx(graph)
                    centrality_dict = self.nx.degree_centrality(nx_graph)

                    # Convert to rankings
                    ranked = sorted(
                        centrality_dict.items(), key=lambda x: x[1], reverse=True
                    )

                    max_degree = (
                        max(dict(nx_graph.degree()).values())
                        if nx_graph.number_of_nodes() > 0
                        else 0
                    )

                    result = {
                        "centrality": centrality_dict,
                        "rankings": [
                            {"node": node, "score": score} for node, score in ranked
                        ],
                        "max_degree": max_degree,
                        "total_nodes": nx_graph.number_of_nodes(),
                    }
                    if tracking_id:
                        self.progress_tracker.stop_tracking(
                            tracking_id,
                            status="completed",
                            message=f"Calculated degree centrality for {nx_graph.number_of_nodes()} nodes",
                        )
                    return result
                except Exception as e:
                    self.logger.warning(
                        f"NetworkX calculation failed: {e}, using basic implementation"
                    )

            if tracking_id:
                self.progress_tracker.update_tracking(
                    tracking_id, message="Building adjacency list..."
                )
            # Basic implementation using adjacency list
            adjacency = self._build_adjacency(graph)

            if tracking_id:
                self.progress_tracker.update_tracking(
                    tracking_id, message="Calculating degrees..."
                )
            # Calculate raw degrees (number of connections per node)
            degrees = {}
            max_degree = 0

            for node in adjacency:
                degree = len(adjacency[node])
                degrees[node] = degree
                max_degree = max(max_degree, degree)

            if tracking_id:
                self.progress_tracker.update_tracking(
                    tracking_id, message="Normalizing centrality scores..."
                )
            # Calculate normalized centrality scores
            # Normalization: degree / (n - 1) where n is number of nodes
            centrality = {}
            num_nodes = len(adjacency)
            normalization = num_nodes - 1 if num_nodes > 1 else 1

            for node, degree in degrees.items():
                centrality[node] = degree / normalization if normalization > 0 else 0.0

            # Rank nodes by centrality (highest first)
            ranked = sorted(centrality.items(), key=lambda x: x[1], reverse=True)

            self.logger.debug(
                f"Degree centrality calculated: {num_nodes} nodes, "
                f"max degree: {max_degree}"
            )

            result = {
                "centrality": centrality,
                "rankings": [{"node": node, "score": score} for node, score in ranked],
                "max_degree": max_degree,
                "total_nodes": num_nodes,
            }
            if tracking_id:
                self.progress_tracker.stop_tracking(
                    tracking_id,
                    status="completed",
                    message=f"Calculated degree centrality for {num_nodes} nodes",
                )
            return result

        except Exception as e:
            if tracking_id:
                self.progress_tracker.stop_tracking(
                    tracking_id, status="failed", message=str(e)
                )
            raise

    def calculate_betweenness_centrality(self, graph):
        """
        Calculate betweenness centrality for all nodes.

        • Find shortest paths between all pairs
        • Count paths passing through each node
        • Normalize by total possible paths
        • Return betweenness centrality scores

        Args:
            graph: Input graph for centrality calculation

        Returns:
            dict: Node centrality scores and rankings
        """
        self.logger.info("Calculating betweenness centrality")

        if self.use_networkx:
            try:
                nx_graph = self._to_networkx(graph)
                centrality = self.nx.betweenness_centrality(nx_graph)
                ranked = sorted(centrality.items(), key=lambda x: x[1], reverse=True)

                return {
                    "centrality": centrality,
                    "rankings": [
                        {"node": node, "score": score} for node, score in ranked
                    ],
                }
            except Exception as e:
                self.logger.warning(
                    f"NetworkX calculation failed: {e}, using basic implementation"
                )

        # Basic implementation using BFS
        adjacency = self._build_adjacency(graph)
        nodes = list(adjacency.keys())
        betweenness = {node: 0.0 for node in nodes}

        # For each pair of nodes, find shortest paths
        for source in nodes:
            # BFS to find shortest paths
            paths = self._bfs_shortest_paths(adjacency, source)

            for target in nodes:
                if source == target:
                    continue

                if target in paths:
                    # Count paths through each node
                    for path in paths[target]:
                        for node in path[1:-1]:  # Exclude source and target
                            if node in betweenness:
                                betweenness[node] += 1.0

        # Normalize
        n = len(nodes)
        if n > 2:
            normalization = (n - 1) * (n - 2) / 2
            for node in betweenness:
                betweenness[node] /= normalization if normalization > 0 else 1

        ranked = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)

        return {
            "centrality": betweenness,
            "rankings": [{"node": node, "score": score} for node, score in ranked],
        }

    def calculate_closeness_centrality(self, graph):
        """
        Calculate closeness centrality for all nodes.

        • Calculate shortest path distances
        • Compute average distance to all nodes
        • Normalize by graph size
        • Return closeness centrality scores

        Args:
            graph: Input graph for centrality calculation

        Returns:
            dict: Node centrality scores and rankings
        """
        self.logger.info("Calculating closeness centrality")

        if self.use_networkx:
            try:
                nx_graph = self._to_networkx(graph)
                centrality = self.nx.closeness_centrality(nx_graph)
                ranked = sorted(centrality.items(), key=lambda x: x[1], reverse=True)

                return {
                    "centrality": centrality,
                    "rankings": [
                        {"node": node, "score": score} for node, score in ranked
                    ],
                }
            except Exception as e:
                self.logger.warning(
                    f"NetworkX calculation failed: {e}, using basic implementation"
                )

        # Basic implementation
        adjacency = self._build_adjacency(graph)
        nodes = list(adjacency.keys())
        closeness = {}

        for node in nodes:
            # BFS to find distances
            distances = self._bfs_distances(adjacency, node)

            # Calculate sum of distances
            total_distance = sum(distances.values())
            reachable = len(distances) - 1  # Exclude self

            if reachable > 0 and total_distance > 0:
                # Closeness = (n-1) / sum of distances
                closeness[node] = reachable / total_distance
            else:
                closeness[node] = 0.0

        ranked = sorted(closeness.items(), key=lambda x: x[1], reverse=True)

        return {
            "centrality": closeness,
            "rankings": [{"node": node, "score": score} for node, score in ranked],
        }

    def calculate_eigenvector_centrality(self, graph, max_iter=100, tol=1e-6):
        """
        Calculate eigenvector centrality for all nodes.

        • Compute adjacency matrix eigenvalues
        • Calculate eigenvector centrality
        • Handle convergence and stability
        • Return eigenvector centrality scores

        Args:
            graph: Input graph for centrality calculation
            max_iter: Maximum iterations
            tol: Convergence tolerance

        Returns:
            dict: Node centrality scores and rankings
        """
        self.logger.info("Calculating eigenvector centrality")

        if self.use_networkx:
            try:
                nx_graph = self._to_networkx(graph)
                centrality = self.nx.eigenvector_centrality(
                    nx_graph, max_iter=max_iter, tol=tol
                )
                ranked = sorted(centrality.items(), key=lambda x: x[1], reverse=True)

                return {
                    "centrality": centrality,
                    "rankings": [
                        {"node": node, "score": score} for node, score in ranked
                    ],
                }
            except Exception as e:
                self.logger.warning(
                    f"NetworkX calculation failed: {e}, using basic implementation"
                )

        # Basic power iteration method
        import numpy as np

        adjacency = self._build_adjacency(graph)
        nodes = sorted(adjacency.keys())
        n = len(nodes)
        node_to_index = {node: i for i, node in enumerate(nodes)}

        # Build adjacency matrix
        A = np.zeros((n, n))
        for i, node in enumerate(nodes):
            for neighbor in adjacency[node]:
                if neighbor in node_to_index:
                    j = node_to_index[neighbor]
                    A[i, j] = 1.0
                    A[j, i] = 1.0

        # Power iteration
        x = np.ones(n) / np.sqrt(n)

        for _ in range(max_iter):
            x_new = A @ x
            norm = np.linalg.norm(x_new)
            if norm == 0:
                break
            x_new = x_new / norm

            if np.linalg.norm(x_new - x) < tol:
                break
            x = x_new

        # Normalize
        centrality = {nodes[i]: float(x[i]) for i in range(n)}

        # Normalize to [0, 1]
        max_val = max(centrality.values()) if centrality.values() else 1.0
        if max_val > 0:
            centrality = {node: score / max_val for node, score in centrality.items()}

        ranked = sorted(centrality.items(), key=lambda x: x[1], reverse=True)

        return {
            "centrality": centrality,
            "rankings": [{"node": node, "score": score} for node, score in ranked],
        }

    def calculate_all_centrality(self, graph, centrality_types=None):
        """
        Calculate all supported centrality measures.

        • Calculate multiple centrality types
        • Combine centrality results
        • Provide comprehensive centrality analysis
        • Return unified centrality results

        Args:
            graph: Input graph for centrality calculation
            centrality_types: List of centrality types to calculate

        Returns:
            dict: Comprehensive centrality analysis results
        """
        self.logger.info("Calculating all centrality measures")

        centrality_types = centrality_types or self.supported_centrality_types
        results = {}

        if "degree" in centrality_types:
            results["degree"] = self.calculate_degree_centrality(graph)

        if "betweenness" in centrality_types:
            results["betweenness"] = self.calculate_betweenness_centrality(graph)

        if "closeness" in centrality_types:
            results["closeness"] = self.calculate_closeness_centrality(graph)

        if "eigenvector" in centrality_types:
            results["eigenvector"] = self.calculate_eigenvector_centrality(graph)

        if "pagerank" in centrality_types:
            if self._build_adjacency(graph):
                pagerank = self.calculate_pagerank(graph)
                # The other measures rank with {"node", "score"} mappings, so
                # PageRank is normalised here rather than leaving one measure
                # with a shape every caller has to special case.
                pagerank["rankings"] = [
                    {"node": node, "score": score}
                    for node, score in pagerank.get("rankings", [])
                ]
                results["pagerank"] = pagerank
            else:
                # calculate_pagerank refuses an empty graph, and calculate_all
                # still has to return one entry per requested type.
                results["pagerank"] = {"centrality": {}, "rankings": []}

        return {
            "centrality_measures": results,
            "types_calculated": list(results.keys()),
            "total_nodes": len(self._build_adjacency(graph)),
        }

    def _build_adjacency(self, graph) -> Dict[str, List[str]]:
        """Build adjacency list from graph."""
        return build_adjacency(graph)

    def _to_networkx(self, graph):
        """Convert graph to NetworkX format."""
        view = build_graph_view(graph)
        nx_graph = self.nx.Graph()

        nx_graph.add_nodes_from(view.nodes)
        nx_graph.add_edges_from(view.edges)

        return nx_graph

    def _bfs_distances(
        self, adjacency: Dict[str, List[str]], start: str
    ) -> Dict[str, int]:
        """Calculate distances using BFS."""
        distances = {start: 0}
        queue = deque([start])

        while queue:
            node = queue.popleft()
            for neighbor in adjacency.get(node, []):
                if neighbor not in distances:
                    distances[neighbor] = distances[node] + 1
                    queue.append(neighbor)

        return distances

    def _bfs_shortest_paths(
        self, adjacency: Dict[str, List[str]], start: str
    ) -> Dict[str, List[List[str]]]:
        """Find all shortest paths using BFS."""
        paths = {start: [[start]]}
        queue = deque([start])
        visited = {start}

        while queue:
            node = queue.popleft()
            for neighbor in adjacency.get(node, []):
                if neighbor not in visited:
                    visited.add(neighbor)
                    # Find paths to neighbor
                    neighbor_paths = []
                    for path in paths[node]:
                        neighbor_paths.append(path + [neighbor])
                    paths[neighbor] = neighbor_paths
                    queue.append(neighbor)
                elif neighbor in paths:
                    # Check if this is a shortest path
                    current_length = len(paths[neighbor][0])
                    new_length = len(paths[node][0]) + 1
                    if new_length == current_length:
                        # Add alternative paths
                        for path in paths[node]:
                            new_path = path + [neighbor]
                            if new_path not in paths[neighbor]:
                                paths[neighbor].append(new_path)

        return paths

    def calculate_pagerank(
        self,
        graph: Any,
        node_labels: Optional[List[str]] = None,
        relationship_types: Optional[List[str]] = None,
        max_iterations: int = 100,
        damping_factor: float = 0.85,
        tolerance: float = 1e-6,
        # Aliases used by some callers
        alpha: Optional[float] = None,
        max_iter: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Calculate PageRank scores for nodes in the graph.
        
        PageRank is an algorithm used by Google to rank web pages in their search
        engine results. It works by counting the number and quality of links to
        a page to determine a rough estimate of how important the website is.
        
        Args:
            graph: Graph object (NetworkX, ContextGraph, or a plain
                ``{"entities": [...], "relationships": [...]}`` mapping)
            node_labels: List of node labels to include (None for all)
            relationship_types: List of relationship types to consider (None for all)
            max_iterations: Maximum power-iteration steps. 20 is enough for small
                undirected graphs, but a directed graph with sink nodes needs far
                more before the per-node values settle (at tolerance=1e-6 a
                10-node directed chain needs ~33 steps and a 10-leaf directed
                star ~85). The default of 100 lets those graphs converge without
                the caller raising the cap. The scores always sum to 1 whether or
                not convergence was reached.
            damping_factor: Probability of continuing random walk (0.85 is typical)
            tolerance: Convergence tolerance for PageRank values
            
        Returns:
            Dictionary containing:
                - centrality: Mapping of node IDs to PageRank scores
                - rankings: List of ``(node_id, score)`` tuples sorted highest first
            
        Raises:
            ValueError: If graph is empty or parameters are invalid
            RuntimeError: If PageRank calculation fails
        """
        # Apply parameter aliases
        if alpha is not None:
            damping_factor = alpha
        if max_iter is not None:
            max_iterations = max_iter

        try:
            self.logger.info("Calculating PageRank scores")

            # No conversion here. _to_networkx re-adds nodes by id alone, so
            # converting first would strip every label and every relationship
            # type the filters below need. The _graph_view helpers read a
            # ContextGraph and a plain graph dictionary directly instead.

            # Filter nodes by labels if specified
            nodes = self._filter_nodes_by_labels(graph, node_labels)
            if not nodes:
                raise ValueError("No nodes found matching the specified criteria")
            
            # Build adjacency matrix for filtered nodes
            node_index = {node: i for i, node in enumerate(nodes)}
            n = len(nodes)
            
            # Create sparse adjacency matrix
            row_indices = []
            col_indices = []
            data = []
            has_outgoing = np.zeros(n, dtype=bool)
            
            # A plain graph dictionary has its adjacency built once for the
            # whole loop rather than once per node.
            adjacency = (
                build_adjacency(graph, directed=True)
                if isinstance(graph, dict)
                else None
            )
            # The edge types of a graph dictionary or a ContextGraph are read
            # once too, so the relationship filter costs O(E) rather than one
            # edge-list scan per neighbour.
            edge_types = (
                build_edge_type_index(graph) if relationship_types is not None else None
            )

            for node in nodes:
                source_idx = node_index[node]
                neighbors = self._get_filtered_neighbors(
                    graph,
                    node,
                    relationship_types,
                    adjacency=adjacency,
                    edge_types=edge_types,
                )
                
                # Distribute PageRank equally among the neighbours that survive
                # the node filter. Counting the filtered-out ones too would send
                # part of the mass to nodes outside the matrix, where it vanishes
                # (issue #1759).
                retained = [n for n in neighbors if n in node_index]
                if retained:
                    weight = 1.0 / len(retained)
                    for neighbour in retained:
                        target_idx = node_index[neighbour]
                        row_indices.append(target_idx)
                        col_indices.append(source_idx)
                        data.append(weight)
                        has_outgoing[source_idx] = True
            
            # Create sparse matrix
            adjacency = sparse.csr_matrix((data, (row_indices, col_indices)), shape=(n, n))
            
            # Initialize PageRank values
            pagerank = np.ones(n) / n
            
            # Power iteration method
            for iteration in range(max_iterations):
                prev_pagerank = pagerank.copy()
                
                # A node with no outgoing edge inside the current node set (a
                # leaf, or a node whose neighbours were filtered out) has an
                # empty column in the transition matrix, so its mass cannot
                # flow on. Redistribute it uniformly, as standard PageRank does,
                # otherwise the scores drift below 1 on a directed graph.
                dangling_mass = prev_pagerank[~has_outgoing].sum()

                # PageRank formula: PR = (1 - d) / n + d * A * PR + d * dangling / n
                pagerank = (
                    (1 - damping_factor) / n
                    + damping_factor * adjacency.dot(prev_pagerank)
                    + damping_factor * dangling_mass / n
                )
                
                # Check convergence
                diff = np.linalg.norm(pagerank - prev_pagerank)
                if diff < tolerance:
                    self.logger.info(f"PageRank converged after {iteration + 1} iterations")
                    break
            else:
                self.logger.warning(f"PageRank did not converge after {max_iterations} iterations")
            
            # Convert to dictionary
            scores = {}
            for node, idx in node_index.items():
                scores[node] = float(pagerank[idx])

            rankings = sorted(scores.items(), key=lambda x: x[1], reverse=True)
            result = {"centrality": scores, "rankings": rankings}

            self.logger.info(f"Calculated PageRank for {len(scores)} nodes")
            return result
            
        except Exception as e:
            self.logger.error(f"PageRank calculation failed: {str(e)}")
            raise RuntimeError(f"PageRank calculation failed: {str(e)}")
    
    def _filter_nodes_by_labels(self, graph: Any, node_labels: Optional[List[str]]) -> List[str]:
        """Filter nodes by specified labels."""
        nodes = graph_node_ids(graph)

        if node_labels is None:
            return nodes

        filtered_nodes = []
        for node in nodes:
            if graph_node_label(graph, node) in node_labels:
                filtered_nodes.append(node)

        return filtered_nodes
    
    def _get_filtered_neighbors(
        self, 
        graph: Any, 
        node: str, 
        relationship_types: Optional[List[str]],
        adjacency: Optional[Dict[str, List[str]]] = None,
        edge_types: Optional[EdgeTypeIndex] = None,
    ) -> List[str]:
        """Get neighbors filtered by relationship types.

        ``adjacency`` is an optional prebuilt outgoing adjacency for a plain
        graph dictionary, so a caller looping over nodes builds it once.
        ``edge_types`` is the matching prebuilt edge-type index, for the same
        reason.
        """
        if isinstance(graph, dict):
            # A plain graph dictionary has no neighbour walk of its own, so the
            # outgoing adjacency comes from the same dict-aware builder the rest
            # of the analytics use.
            if adjacency is None:
                adjacency = build_adjacency(graph, directed=True)
            neighbors = adjacency.get(node, [])
        elif hasattr(graph, 'neighbors'):
            _raw = list(graph.neighbors(node))
            neighbors = [n.get("id") if isinstance(n, dict) else n for n in _raw]
        elif hasattr(graph, 'get_neighbors'):
            neighbors = graph.get_neighbors(node)
            if neighbors and isinstance(neighbors[0], dict):
                neighbors = [
                    n.get("id") for n in neighbors
                    if isinstance(n, dict) and n.get("id")
                ]
        else:
            neighbors = []
        
        if relationship_types is None:
            return neighbors

        # Filter by relationship types if specified. The edge list is the only
        # view that shows every parallel edge of a pair, and a graph whose edge
        # types cannot be read keeps its neighbours rather than dropping them.
        # The neighbours come from an outgoing walk, so the lookup has to read
        # the edges in that direction: a reverse edge of another type is not a
        # link this node follows, and counting it flattens the ranking.
        wanted = set(relationship_types)
        filtered_neighbors = []
        for neighbor in neighbors:
            types = edge_types_between(
                graph, node, neighbor, directed=True, edge_types=edge_types
            )
            if types is None or types & wanted:
                filtered_neighbors.append(neighbor)
        return filtered_neighbors
