"""PostgreSQL version storage tests.

Run with a disposable PostgreSQL schema exported as ``SEMANTICA_TEST_PG_DSN``,
e.g. ``postgresql://user:pw@host/db?options=-csearch_path%3Dsemantica_versions_test``.
Skipped when the variable is unset so the default suite stays SQLite-only.
"""
from __future__ import annotations

import os

import pytest

from semantica.change_management import (
    OntologyVersionManager,
    PostgresVersionStorage,
)
from semantica.utils.exceptions import ValidationError

PG_DSN = os.environ.get("SEMANTICA_TEST_PG_DSN", "").strip()

pytestmark = pytest.mark.skipif(not PG_DSN, reason="SEMANTICA_TEST_PG_DSN not set")


def _clean() -> None:
    import psycopg

    with psycopg.connect(PG_DSN) as conn:
        conn.execute("DELETE FROM versions")
        conn.execute("DELETE FROM version_tags")
        conn.execute("DELETE FROM mutation_log")


@pytest.fixture()
def storage():
    st = PostgresVersionStorage(PG_DSN)
    _clean()
    yield st
    _clean()


def _snapshot(label: str = "v1.0") -> dict:
    return {
        "label": label,
        "timestamp": "2024-01-15T10:30:00Z",
        "author": "alice@company.com",
        "description": "Initial version",
        "checksum": "abc123",
        "entities": [{"id": "1", "name": "Entity1"}],
        "relationships": [{"source": "1", "target": "2", "type": "relates"}],
        "metadata": {"version": "1.0"},
    }


def test_save_get_list_exists_delete(storage):
    storage.save(_snapshot("v1.0"))
    s2 = _snapshot("v2.0")
    s2["timestamp"] = "2024-02-15T10:30:00Z"
    storage.save(s2)

    got = storage.get("v1.0")
    assert got is not None and got["author"] == "alice@company.com"
    assert storage.exists("v1.0") and not storage.exists("missing")
    assert storage.get("missing") is None

    listing = storage.list_all()
    assert [item["label"] for item in listing] == ["v2.0", "v1.0"]
    assert listing[0]["entity_count"] == 1
    assert listing[0]["relationship_count"] == 1

    assert storage.delete("v1.0") is True
    assert storage.delete("v1.0") is False
    assert not storage.exists("v1.0")


def test_validation_errors(storage):
    with pytest.raises(ValidationError):
        storage.save({"timestamp": "2024-01-01"})
    storage.save(_snapshot("v1.0"))
    with pytest.raises(ValidationError, match="already exists"):
        storage.save(_snapshot("v1.0"))


def test_tags_upsert_and_list(storage):
    storage.save_tag("latest", "v1.0")
    assert storage.get_tag("latest") == "v1.0"
    storage.save_tag("latest", "v2.0")
    assert storage.get_tag("latest") == "v2.0"
    storage.save_tag("stable", "v1.0")
    assert storage.list_tags() == {"latest": "v2.0", "stable": "v1.0"}
    assert storage.get_tag("missing") is None


def test_mutations_history_and_assign(storage):
    storage.save_mutation(
        {"timestamp": "2024-01-01T00:00:00Z", "operation": "add", "entity_id": "e1",
         "payload": {"k": 1}, "version_label": None}
    )
    storage.save_mutation(
        {"timestamp": "2024-01-02T00:00:00Z", "operation": "update", "entity_id": "e1",
         "payload": {"k": 2}, "version_label": "v1.0"}
    )
    history = storage.get_entity_history("e1")
    assert [h["operation"] for h in history] == ["add", "update"]
    assert history[0]["payload"] == {"k": 1}
    assert history[0]["version_label"] is None

    storage.assign_version_to_unlabeled_mutations("v0.9")
    history = storage.get_entity_history("e1")
    assert history[0]["version_label"] == "v0.9"
    assert history[1]["version_label"] == "v1.0"


def test_manager_selects_postgres_storage(storage):
    manager = OntologyVersionManager(storage_path=PG_DSN)
    assert isinstance(manager.storage, PostgresVersionStorage)
    storage.save(_snapshot("v1.0"))
    assert manager.get_version("v1.0")["label"] == "v1.0"
    assert [v["label"] for v in manager.list_versions()] == ["v1.0"]


def test_empty_storage_and_null_payload(storage):
    assert storage.list_all() == []
    assert storage.list_tags() == {}
    assert storage.get_entity_history("nobody") == []

    import psycopg

    with psycopg.connect(PG_DSN) as conn:
        conn.execute(
            "INSERT INTO mutation_log (timestamp, operation, entity_id, payload) "
            "VALUES ('t0', 'add', 'e1', NULL)"
        )
    history = storage.get_entity_history("e1")
    assert history == [
        {
            "timestamp": "t0",
            "operation": "add",
            "entity_id": "e1",
            "payload": {},
            "version_label": None,
        }
    ]
