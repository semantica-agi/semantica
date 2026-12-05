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


class _UpdateVectors:
    """Stand-in for qdrant_client UpdateVectors that keeps its fields."""

    def __init__(self, points):
        self.points = points


class _UpdateVectorsOperation:
    """Stand-in for qdrant_client UpdateVectorsOperation."""

    def __init__(self, update_vectors):
        self.update_vectors = update_vectors


class _SetPayload:
    """Stand-in for qdrant_client SetPayload that keeps its fields."""

    def __init__(self, payload, points):
        self.payload = payload
        self.points = points


class _OverwritePayloadOperation:
    """Stand-in for qdrant_client OverwritePayloadOperation."""

    def __init__(self, overwrite_payload):
        self.overwrite_payload = overwrite_payload


def _patch_update_models(fn):
    """Patch the module's update model classes with the stand-ins above."""
    for name, stand_in in (
        ("PointVectors", _PointVectors),
        ("UpdateVectors", _UpdateVectors),
        ("UpdateVectorsOperation", _UpdateVectorsOperation),
        ("SetPayload", _SetPayload),
        ("OverwritePayloadOperation", _OverwritePayloadOperation),
    ):
        fn = patch(f"semantica.vector_store.qdrant_store.{name}", stand_in)(fn)
    return fn


def _batch_operations(store):
    """The operations of the single batch_update_points() call."""
    store.client.batch_update_points.assert_called_once()
    kwargs = store.client.batch_update_points.call_args[1]
    assert kwargs["collection_name"] == "test_collection"
    return kwargs["update_operations"]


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


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_vectors_only_touches_existing_points():
    """Unlike upsert, an unknown ID must not create a point."""
    store = _attached_store(existing_ids=[ID_A, ID_B])

    confirmed = store.update(
        [ID_A, ID_MISSING, ID_B],
        vectors=[np.array([1.0, 0.0]), np.array([0.0, 1.0]), [0.5, 0.5]],
    )

    assert confirmed == [ID_A, ID_B]
    (op,) = _batch_operations(store)
    assert [(p.id, p.vector) for p in op.update_vectors.points] == [
        (ID_A, [1.0, 0.0]),
        (ID_B, [0.5, 0.5]),
    ]
    store.client.update_vectors.assert_not_called()
    store.client.overwrite_payload.assert_not_called()
    store.client.upsert.assert_not_called()


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_metadata_replaces_payload_per_point():
    store = _attached_store(existing_ids=[ID_A, ID_B])

    confirmed = store.update([ID_A, ID_B], metadata=[{"v": 1}, None])

    assert confirmed == [ID_A, ID_B]
    ops = _batch_operations(store)
    assert all(isinstance(op, _OverwritePayloadOperation) for op in ops)
    assert [
        (op.overwrite_payload.points, op.overwrite_payload.payload) for op in ops
    ] == [
        ([ID_A], {"v": 1}),
        ([ID_B], {}),
    ]
    store.client.update_vectors.assert_not_called()
    store.client.overwrite_payload.assert_not_called()


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_vectors_and_metadata_are_one_batch_request():
    """Vectors and payloads go out in a single batch_update_points() call:
    the vector operation first, then one payload operation per point."""
    store = _attached_store(existing_ids=[ID_A, ID_B])

    confirmed = store.update(
        [ID_A, ID_B],
        vectors=[[1.0, 0.0], [0.0, 1.0]],
        metadata=[{"v": 1}, {"v": 2}],
        wait=True,
    )

    assert confirmed == [ID_A, ID_B]
    ops = _batch_operations(store)
    assert store.client.batch_update_points.call_args[1]["wait"] is True
    assert len(ops) == 3
    assert isinstance(ops[0], _UpdateVectorsOperation)
    assert [(p.id, p.vector) for p in ops[0].update_vectors.points] == [
        (ID_A, [1.0, 0.0]),
        (ID_B, [0.0, 1.0]),
    ]
    assert all(isinstance(op, _OverwritePayloadOperation) for op in ops[1:])
    assert [
        (op.overwrite_payload.points, op.overwrite_payload.payload) for op in ops[1:]
    ] == [
        ([ID_A], {"v": 1}),
        ([ID_B], {"v": 2}),
    ]
    store.client.update_vectors.assert_not_called()
    store.client.overwrite_payload.assert_not_called()


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_repeated_id_applies_last_values_once():
    store = _attached_store(existing_ids=[ID_A])

    confirmed = store.update([ID_A, ID_A], vectors=[[1.0, 0.0], [0.0, 1.0]])

    assert confirmed == [ID_A]
    (op,) = _batch_operations(store)
    assert [(p.id, p.vector) for p in op.update_vectors.points] == [(ID_A, [0.0, 1.0])]


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_matches_uuid_in_any_spelling():
    """Qdrant echoes UUIDs in canonical lower case; the caller's spelling is
    still what the confirmed list returns."""
    store = _attached_store(existing_ids=[ID_A])

    confirmed = store.update([ID_A.upper()], vectors=[[1.0, 0.0]])

    assert confirmed == [ID_A.upper()]
    looked_up = store.client.retrieve.call_args[1]["ids"]
    assert looked_up == [str(uuid.UUID(ID_A))]


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_accepts_integer_ids_as_iteration_emits_them():
    """iter_all()/iter_vectors() return every ID as a string, so integer
    point 1 arrives as "1". update() used to skip it silently."""
    store = _attached_store()
    store.client.scroll.return_value = (
        [_record(1, {"a": 1}, [1.0, 0.0]), _record(2, {"a": 2}, [0.0, 1.0])],
        None,
    )
    emitted = [r["id"] for r in store.iter_all()]
    assert emitted == ["1", "2"]

    store.client.retrieve.return_value = [_record(1)]
    confirmed = store.update([emitted[0]], vectors=[[0.5, 0.5]], metadata=[{"a": 10}])

    assert confirmed == ["1"]
    assert store.client.retrieve.call_args[1]["ids"] == [1]
    vectors_op, payload_op = _batch_operations(store)
    assert [(p.id, p.vector) for p in vectors_op.update_vectors.points] == [
        (1, [0.5, 0.5])
    ]
    assert payload_op.overwrite_payload.points == [1]
    assert payload_op.overwrite_payload.payload == {"a": 10}


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_integer_and_string_spelling_of_one_id_apply_once():
    store = _attached_store()
    store.client.retrieve.return_value = [_record(1)]

    confirmed = store.update([1, "1"], metadata=[{"v": 1}, {"v": 2}])

    assert confirmed == [1]
    assert store.client.retrieve.call_args[1]["ids"] == [1]
    (op,) = _batch_operations(store)
    assert op.overwrite_payload.payload == {"v": 2}


@pytest.mark.parametrize(
    "point_id, expected",
    [
        (1, 1),
        ("1", 1),
        ("0", 0),
        ("0007", 7),
        (str(2**64 - 1), 2**64 - 1),  # 20 digits, largest unsigned 64-bit ID
        (str(2**64), None),  # 20 digits, one past the largest ID
        ("99999999999999999999", None),  # 20 digits, above 2**64
        ("123456789012345678901", None),  # 21 digits: neither integer nor UUID
        ("1" * 33, None),  # 33 digits: not UUID hex either
        ("\u0661\u0662", None),  # non-ASCII digits are not decimal IDs
        ("\u00b2", None),
        ("-1", None),
        ("1.5", None),
        ("", None),
        (True, None),
        (-1, None),
    ],
)
def test_point_key_decimal_strings(point_id, expected):
    assert QdrantStore._point_key(point_id) == expected


def test_point_key_32_digit_decimal_string_is_a_uuid():
    """32 digits are valid UUID hex, so they must stay a UUID rather than
    become an integer ID (which would be above 2**64 anyway)."""
    digits = "12345678901234567890123456789012"

    assert QdrantStore._point_key(digits) == "12345678-9012-3456-7890-123456789012"


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_treats_32_digit_decimal_string_as_uuid():
    digits = "12345678901234567890123456789012"
    canonical = "12345678-9012-3456-7890-123456789012"
    store = _attached_store(existing_ids=[canonical])

    confirmed = store.update([digits], metadata=[{"v": 1}])

    assert confirmed == [digits]
    assert store.client.retrieve.call_args[1]["ids"] == [canonical]
    (op,) = _batch_operations(store)
    assert op.overwrite_payload.points == [canonical]


@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_skips_digit_strings_that_are_not_valid_point_ids():
    """A digit string at or above 2**64, or longer than 20 digits and not a
    UUID, is skipped like any other malformed ID."""
    store = _attached_store()

    assert store.update([str(2**64), "1" * 21], metadata=[{}, {}]) == []
    store.client.retrieve.assert_not_called()
    store.client.batch_update_points.assert_not_called()


@_patch_update_models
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
    store.client.batch_update_points.assert_not_called()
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


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_batch_failure_warns_of_partial_application():
    """Qdrant applies a batch operation by operation without a transaction,
    so the error must not read as "nothing was changed"."""
    store = _attached_store(existing_ids=[ID_A, ID_B])
    store.client.batch_update_points.side_effect = RuntimeError("timeout")

    with pytest.raises(ProcessingError) as excinfo:
        store.update(
            [ID_A, ID_B],
            vectors=[[1.0, 0.0], [0.0, 1.0]],
            metadata=[{"v": 1}, {"v": 2}],
        )

    message = str(excinfo.value)
    assert "Failed to update points" in message
    assert "without a transaction" in message
    assert "part of the update may already be applied" in message
    assert "timeout" in message
    assert isinstance(excinfo.value.__cause__, RuntimeError)
    store.client.batch_update_points.assert_called_once()


@_patch_update_models
@patch("semantica.vector_store.qdrant_store.QDRANT_AVAILABLE", True)
def test_update_wraps_client_errors():
    store = _attached_store(existing_ids=[ID_A])
    store.client.batch_update_points.side_effect = RuntimeError("timeout")

    with pytest.raises(ProcessingError, match="Failed to update points"):
        store.update([ID_A], vectors=[[1.0, 0.0]])


@_patch_update_models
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
    backend.client.batch_update_points.assert_called_once()
