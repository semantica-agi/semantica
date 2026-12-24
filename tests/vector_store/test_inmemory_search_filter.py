"""Regression tests for metadata pre-filtering in VectorStore.search_vectors (#2402)."""

import numpy as np
import pytest

from semantica.utils.exceptions import ValidationError
from semantica.vector_store import VectorStore


@pytest.fixture
def store():
    s = VectorStore(backend="inmemory", dimension=3)
    vectors = [np.array([1.0, 0.0, 0.0]) for _ in range(20)]
    metadata = [{"project": "alpha", "rank": i} for i in range(20)]
    vectors.append(np.array([0.8, 0.6, 0.0]))
    metadata.append({"project": "beta", "rank": 25})
    s.store_vectors(vectors, metadata)
    return s


def test_search_vectors_filters_before_top_k(store):
    results = store.search_vectors(
        np.array([1.0, 0.0, 0.0]),
        k=3,
        filter={"project": "beta"},
    )

    assert len(results) == 1
    assert results[0]["metadata"]["project"] == "beta"


def test_search_vectors_returns_empty_when_filter_matches_nothing(store):
    results = store.search_vectors(
        np.array([1.0, 0.0, 0.0]),
        k=3,
        filter={"project": "missing"},
    )

    assert results == []


@pytest.mark.parametrize("metadata_filter", [None, {}])
def test_search_vectors_empty_or_none_filter_returns_unfiltered(store, metadata_filter):
    results = store.search_vectors(
        np.array([1.0, 0.0, 0.0]),
        k=3,
        filter=metadata_filter,
    )

    assert len(results) == 3
    assert all(r["metadata"]["project"] == "alpha" for r in results)


def test_search_vectors_supports_range_and_list_filters(store):
    results = store.search_vectors(
        np.array([1.0, 0.0, 0.0]),
        k=5,
        filter={"rank": {"min": 18, "max": 25}, "project": ["alpha", "beta"]},
    )

    assert {r["metadata"]["rank"] for r in results} == {18, 19, 25}


@pytest.mark.parametrize("invalid_filter", ["bad", "", 0, False, []])
def test_search_vectors_rejects_invalid_filter_type(store, invalid_filter):
    with pytest.raises(ValidationError):
        store.search_vectors(np.array([1.0, 0.0, 0.0]), k=3, filter=invalid_filter)


@pytest.mark.parametrize("invalid_filter", ["bad", "", 0, False, []])
def test_search_vectors_rejects_invalid_filter_type_on_empty_store(invalid_filter):
    empty = VectorStore(backend="inmemory", dimension=3)
    with pytest.raises(ValidationError):
        empty.search_vectors(np.array([1.0, 0.0, 0.0]), k=3, filter=invalid_filter)


@pytest.mark.parametrize("metadata_filter", [None, {}, {"project": "beta"}])
def test_search_vectors_valid_filter_on_empty_store_returns_empty(metadata_filter):
    empty = VectorStore(backend="inmemory", dimension=3)
    results = empty.search_vectors(
        np.array([1.0, 0.0, 0.0]), k=3, filter=metadata_filter
    )
    assert results == []
