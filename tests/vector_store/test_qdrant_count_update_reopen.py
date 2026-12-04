"""Tests for QdrantStore.count(), QdrantStore.update() and read paths that
reopen an existing collection.

Against a live Qdrant server, VectorStore(backend="qdrant") had three gaps:

- count() raised NotImplementedError, so VectorManager statistics and
  maintenance failed as well;
- update_vectors() raised NotImplementedError;
- a new process that opened an existing collection got None from
  get_vector() and an error from iter_vectors() until it had searched or
  written once, because only the write and search paths attached the
  collection.

qdrant-client may not be installed in this environment, so these drive the
real QdrantStore against a MagicMock client, following the pattern in
test_qdrant_store.py and test_qdrant_facade_writes.py.
"""

import uuid
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from semantica.utils.exceptions import ProcessingError, ValidationError
from semantica.vector_store import VectorStore
from semantica.vector_store.qdrant_store import QdrantStore

ID_A = "6f1c1c5e-0b4e-4f7e-9c51-0d7c3d1a2b01"
ID_B = "6f1c1c5e-0b4e-4f7e-9c51-0d7c3d1a2b02"
ID_MISSING = "6f1c1c5e-0b4e-4f7e-9c51-0d7c3d1a2b03"


class _PointVectors:
    """Stand-in for qdrant_client PointVectors that keeps its fields."""

    def __init__(self, id, vector):
        self.id = id
        self.vector = vector


def _record(point_id, payload=None, vector=None):
    rec = MagicMock()
    rec.id = point_id
    rec.payload = payload
    rec.vector = vector
    return rec


def _attached_store(existing_ids=()):
    """QdrantStore with a mocked client and an attached collection whose
    retrieve() reports ``existing_ids`` as present."""
    store = QdrantStore()
    store.client = MagicMock()
    store.client.retrieve.return_value = [_record(i) for i in existing_ids]
    store.collection = MagicMock()
    store.collection.collection_name = "test_collection"
    return store


def _reopened_store(**config):
    """QdrantStore as a new process sees it: configured, client available,
    no collection attached yet."""
    store = QdrantStore(**config)
    store.client = MagicMock()
    return store


# --- count() ----------------------------------------------------------------


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_count_returns_exact_point_count():
    store = _attached_store()
    store.client.count.return_value = MagicMock(count=49)

    assert store.count() == 49
    store.client.count.assert_called_once_with(
        collection_name="test_collection", exact=True
    )


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_count_raises_when_collection_does_not_exist():
    """A missing collection must not read as an empty one."""
    store = _reopened_store()
    store.client.get_collection.side_effect = Exception("Not found")

    with pytest.raises(ProcessingError, match="Collection not initialized"):
        store.count()
    store.client.count.assert_not_called()


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_count_wraps_client_errors():
    store = _attached_store()
    store.client.count.side_effect = RuntimeError("connection reset")

    with pytest.raises(ProcessingError, match="Failed to count points"):
        store.count()


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_facade_count_delegates_to_qdrant():
    """VectorStore.count() used to raise NotImplementedError for qdrant."""
    store = VectorStore(backend="qdrant", config={"dimension": 3})
    backend = store._backend_store
    backend.client = MagicMock()
    backend.client.count.return_value = MagicMock(count=7)
    backend.collection = MagicMock()

    assert store.count() == 7


# --- reopening an existing collection ---------------------------------------


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_get_vector_reopens_existing_collection():
    """get_vector() returned None for a stored point until the process had
    searched or written once."""
    store = _reopened_store(collection_name="docs")
    store.client.retrieve.return_value = [_record(ID_A, vector=[0.6, 0.8])]

    vector = store.get_vector(ID_A)

    assert vector is not None
    np.testing.assert_allclose(vector, [0.6, 0.8])
    store.client.get_collection.assert_called_once_with("docs")
    assert store.collection.collection_name == "docs"


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_get_metadata_reopens_existing_collection():
    store = _reopened_store(collection_name="docs")
    store.client.retrieve.return_value = [_record(ID_A, payload={"k": "v"})]

    assert store.get_metadata(ID_A) == {"k": "v"}


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_iter_all_reopens_existing_collection():
    store = _reopened_store(collection_name="docs")
    store.client.scroll.return_value = ([_record(ID_A, {"i": 1}, [1.0])], None)

    results = list(store.iter_all())

    assert [r["id"] for r in results] == [ID_A]
    assert store.client.scroll.call_args[1]["collection_name"] == "docs"


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_reads_never_create_a_collection():
    """Reads attach an existing collection only. Creating one on a read
    would leave an empty collection behind under a mistyped name."""
    store = _reopened_store(collection_name="typo")
    store.client.get_collection.side_effect = Exception("Not found")

    assert store.get_vector(ID_A) is None
    assert store.get_metadata(ID_A) is None
    assert store.filter_by_metadata({"k": "v"}) == []
    with pytest.raises(ProcessingError, match="Collection not initialized"):
        list(store.iter_all())
    store.client.create_collection.assert_not_called()


# --- update() ---------------------------------------------------------------


@patch("semantica.vector_store.qdrant_store.PointVectors", _PointVectors)
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_vectors_only_touches_existing_points():
    """Unlike upsert, an unknown ID must not create a point."""
    store = _attached_store(existing_ids=[ID_A, ID_B])

    confirmed = store.update(
        [ID_A, ID_MISSING, ID_B],
        vectors=[np.array([1.0, 0.0]), np.array([0.0, 1.0]), [0.5, 0.5]],
    )

    assert confirmed == [ID_A, ID_B]
    points = store.client.update_vectors.call_args[1]["points"]
    assert [(p.id, p.vector) for p in points] == [
        (ID_A, [1.0, 0.0]),
        (ID_B, [0.5, 0.5]),
    ]
    store.client.overwrite_payload.assert_not_called()
    store.client.upsert.assert_not_called()


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_metadata_replaces_payload_per_point():
    store = _attached_store(existing_ids=[ID_A, ID_B])

    confirmed = store.update([ID_A, ID_B], metadata=[{"v": 1}, {"v": 2}])

    assert confirmed == [ID_A, ID_B]
    calls = store.client.overwrite_payload.call_args_list
    assert [(c[1]["points"], c[1]["payload"]) for c in calls] == [
        ([ID_A], {"v": 1}),
        ([ID_B], {"v": 2}),
    ]
    store.client.update_vectors.assert_not_called()


@patch("semantica.vector_store.qdrant_store.PointVectors", _PointVectors)
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_repeated_id_applies_last_values_once():
    store = _attached_store(existing_ids=[ID_A])

    confirmed = store.update([ID_A, ID_A], vectors=[[1.0, 0.0], [0.0, 1.0]])

    assert confirmed == [ID_A]
    points = store.client.update_vectors.call_args[1]["points"]
    assert [(p.id, p.vector) for p in points] == [(ID_A, [0.0, 1.0])]


@patch("semantica.vector_store.qdrant_store.PointVectors", _PointVectors)
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_matches_uuid_in_any_spelling():
    """Qdrant echoes UUIDs in canonical lower case; the caller's spelling is
    still what the confirmed list returns."""
    store = _attached_store(existing_ids=[ID_A])

    confirmed = store.update([ID_A.upper()], vectors=[[1.0, 0.0]])

    assert confirmed == [ID_A.upper()]
    looked_up = store.client.retrieve.call_args[1]["ids"]
    assert looked_up == [str(uuid.UUID(ID_A))]


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_skips_values_that_cannot_be_point_ids():
    """Qdrant rejects a whole retrieve() batch if one ID is malformed, so
    such values are skipped as unknown instead of failing the request."""
    store = _attached_store(existing_ids=[ID_A])

    confirmed = store.update(["doc-a", -1, ID_A], metadata=[{}, {}, {"v": 1}])

    assert confirmed == [ID_A]
    assert store.client.retrieve.call_args[1]["ids"] == [ID_A]


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_with_no_matching_points_writes_nothing():
    store = _attached_store(existing_ids=[])

    assert store.update([ID_MISSING], metadata=[{"v": 1}]) == []
    store.client.update_vectors.assert_not_called()
    store.client.overwrite_payload.assert_not_called()


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_empty_request_makes_no_calls():
    store = _attached_store()

    assert store.update([], vectors=[]) == []
    store.client.retrieve.assert_not_called()


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({}, "Either vectors or metadata"),
        ({"vectors": [[1.0, 0.0]]}, "Vectors length"),
        ({"metadata": [{}]}, "Metadata length"),
    ],
)
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_validates_arguments(kwargs, message):
    store = _attached_store(existing_ids=[ID_A, ID_B])

    with pytest.raises(ValidationError, match=message):
        store.update([ID_A, ID_B], **kwargs)
    store.client.retrieve.assert_not_called()


@patch("semantica.vector_store.qdrant_store.PointVectors", _PointVectors)
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_wraps_client_errors():
    store = _attached_store(existing_ids=[ID_A])
    store.client.update_vectors.side_effect = RuntimeError("timeout")

    with pytest.raises(ProcessingError, match="Failed to update points"):
        store.update([ID_A], vectors=[[1.0, 0.0]])


@patch("semantica.vector_store.qdrant_store.PointVectors", _PointVectors)
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_facade_update_vectors_delegates_to_qdrant():
    """VectorStore.update_vectors() used to raise NotImplementedError for
    qdrant."""
    store = VectorStore(backend="qdrant", config={"dimension": 2})
    backend = store._backend_store
    backend.client = MagicMock()
    backend.client.retrieve.return_value = [_record(ID_A)]
    backend.collection = MagicMock()
    backend.collection.collection_name = "test_collection"

    assert store.update_vectors([ID_A], [np.array([1.0, 0.0])]) is True
    backend.client.update_vectors.assert_called_once()
