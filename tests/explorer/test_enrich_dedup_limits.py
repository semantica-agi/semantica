"""Resource limits on ``POST /api/enrich/dedup``.

Duplicate detection compares every pair of nodes, so an unbounded scan is
O(n^2) in both time and memory. The route loaded the whole graph with
``limit=999_999``, accepted ``threshold=0`` (which flags every pair) and
returned every flagged pair. These tests pin the guards that mirror
``/api/enrich/links``: a node cap checked from the raw counts before any nodes
are loaded (413), a capped load, a result cap, a threshold floor and a
semaphore held for the whole scan.
"""

import asyncio

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import semantica.explorer.routes.enrich as enrich_module  # noqa: E402
from semantica.context.context_graph import ContextGraph  # noqa: E402
from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402


def _session(node_count: int = 3) -> GraphSession:
    graph = ContextGraph(advanced_analytics=False)
    labels = ["Acme Corporation", "Acme Corp", "Globex Industries"]
    for i in range(node_count):
        label = labels[i] if i < len(labels) else f"Entity {i}"
        graph.add_node(f"n{i}", "Organization", content=label)
    return GraphSession(graph)


def _pair(i: int) -> dict:
    return {
        "entity1": {"id": f"a{i}"},
        "entity2": {"id": f"b{i}"},
        "similarity_score": 0.9,
        "confidence": 0.9,
    }


class _RecordingDetector:
    """Stands in for DuplicateDetector and records how it was built and used."""

    instances: list = []

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.entity_count = None
        self.semaphore_held = None
        _RecordingDetector.instances.append(self)

    def detect_duplicates(self, entities, **kwargs):
        self.entity_count = len(entities)
        self.semaphore_held = enrich_module._dedup_semaphore.locked()
        # Ignore max_results on purpose so the route's own cap is exercised.
        return [_pair(i) for i in range(10)]


@pytest.fixture
def recording_detector(monkeypatch):
    _RecordingDetector.instances = []
    monkeypatch.setattr("semantica.deduplication.DuplicateDetector", _RecordingDetector)
    return _RecordingDetector


def test_dedup_limits_are_defined():
    assert isinstance(enrich_module._DEDUP_MAX_NODES, int)
    # Pairwise cost is n^2, so the cap must sit below the link prediction cap.
    assert 0 < enrich_module._DEDUP_MAX_NODES < enrich_module._LINK_PREDICTION_MAX_NODES
    assert isinstance(enrich_module._DEDUP_MAX_RESULTS, int)
    assert enrich_module._DEDUP_MAX_RESULTS > 0
    assert isinstance(enrich_module._dedup_semaphore, asyncio.Semaphore)


def test_oversized_graph_is_rejected_before_loading_nodes(monkeypatch, recording_detector):
    session = _session(5)
    monkeypatch.setattr(enrich_module, "_DEDUP_MAX_NODES", 2)

    get_nodes_calls = []
    original_get_nodes = session.get_nodes

    def _spy_get_nodes(*args, **kwargs):
        get_nodes_calls.append(kwargs)
        return original_get_nodes(*args, **kwargs)

    monkeypatch.setattr(session, "get_nodes", _spy_get_nodes)

    with TestClient(create_app(session=session)) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.8})

    assert response.status_code == 413, response.text
    detail = response.json()["detail"]
    assert "5 nodes" in detail
    assert "capped at 2 nodes" in detail
    assert get_nodes_calls == [], "get_nodes() ran before the size check"
    assert recording_detector.instances == [], "detector was built for an oversized graph"


def test_graph_at_cap_is_scanned_with_a_bounded_load(monkeypatch, recording_detector):
    session = _session(3)
    monkeypatch.setattr(enrich_module, "_DEDUP_MAX_NODES", 3)

    get_nodes_calls = []
    original_get_nodes = session.get_nodes

    def _spy_get_nodes(*args, **kwargs):
        get_nodes_calls.append(kwargs)
        return original_get_nodes(*args, **kwargs)

    monkeypatch.setattr(session, "get_nodes", _spy_get_nodes)

    with TestClient(create_app(session=session)) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.8})

    assert response.status_code == 200, response.text
    assert [call.get("limit") for call in get_nodes_calls] == [3]
    assert recording_detector.instances[0].entity_count == 3


def test_under_cap_graph_finds_duplicates_with_the_real_detector():
    with TestClient(create_app(session=_session(3))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.5})

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total_flagged"] == len(payload["duplicates"])
    assert payload["total_flagged"] >= 1


@pytest.mark.parametrize("threshold", [0, 0.0, 0.1, 0.49, -0.1, 1.01])
def test_out_of_range_threshold_is_rejected(threshold, recording_detector):
    with TestClient(create_app(session=_session(3))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": threshold})

    assert response.status_code == 422, response.text
    assert recording_detector.instances == []


@pytest.mark.parametrize("threshold", [0.5, 0.82, 0.99, 1.0])
def test_thresholds_the_ui_sends_are_accepted(threshold, recording_detector):
    # EntityResolutionTab's slider spans 0.50-0.99 and defaults to 0.82.
    with TestClient(create_app(session=_session(3))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": threshold})

    assert response.status_code == 200, response.text


def test_detector_is_built_with_max_results(recording_detector):
    with TestClient(create_app(session=_session(3))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.8})

    assert response.status_code == 200, response.text
    assert recording_detector.instances[0].kwargs.get("max_results") == enrich_module._DEDUP_MAX_RESULTS


def test_response_is_capped_at_max_results(monkeypatch, recording_detector):
    monkeypatch.setattr(enrich_module, "_DEDUP_MAX_RESULTS", 4)

    with TestClient(create_app(session=_session(3))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.8})

    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["duplicates"]) == 4
    assert payload["total_flagged"] == 4


def test_real_detector_honors_max_results(monkeypatch):
    graph = ContextGraph(advanced_analytics=False)
    for i in range(8):
        graph.add_node(f"acme_{i}", "Organization", content=f"Acme Corporation {i}")
    monkeypatch.setattr(enrich_module, "_DEDUP_MAX_RESULTS", 2)

    with TestClient(create_app(session=GraphSession(graph))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.5})

    assert response.status_code == 200, response.text
    assert len(response.json()["duplicates"]) <= 2


def test_semaphore_is_held_during_detection(monkeypatch, recording_detector):
    # With one slot, locked() is True only while this request holds it.
    monkeypatch.setattr(enrich_module, "_dedup_semaphore", asyncio.Semaphore(1))

    with TestClient(create_app(session=_session(3))) as client:
        response = client.post("/api/enrich/dedup", json={"threshold": 0.8})

    assert response.status_code == 200, response.text
    assert recording_detector.instances[0].semaphore_held is True
    assert not enrich_module._dedup_semaphore.locked(), "semaphore was not released"


def test_semaphore_is_released_after_413(monkeypatch):
    monkeypatch.setattr(enrich_module, "_dedup_semaphore", asyncio.Semaphore(1))
    monkeypatch.setattr(enrich_module, "_DEDUP_MAX_NODES", 1)

    with TestClient(create_app(session=_session(3))) as client:
        first = client.post("/api/enrich/dedup", json={"threshold": 0.8})
        second = client.post("/api/enrich/dedup", json={"threshold": 0.8})

    assert first.status_code == 413
    assert second.status_code == 413
    assert not enrich_module._dedup_semaphore.locked()
