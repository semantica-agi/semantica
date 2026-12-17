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
    TemporalVersionManager,
)
from semantica.utils.exceptions import ProcessingError, ValidationError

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
    st.close()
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


def test_mutations_assign_scoped_by_owner(storage):
    storage.save_mutation(
        {"timestamp": "t1", "operation": "add", "entity_id": "e-a",
         "payload": {}, "version_label": None, "owner_id": "owner-a"}
    )
    storage.save_mutation(
        {"timestamp": "t2", "operation": "add", "entity_id": "e-b",
         "payload": {}, "version_label": None, "owner_id": "owner-b"}
    )

    storage.assign_version_to_unlabeled_mutations("v1", owner_id="owner-a")
    assert storage.get_entity_history("e-a")[0]["version_label"] == "v1"
    assert storage.get_entity_history("e-b")[0]["version_label"] is None

    storage.assign_version_to_unlabeled_mutations("v2", owner_id="owner-b")
    assert storage.get_entity_history("e-b")[0]["version_label"] == "v2"


def test_two_managers_do_not_claim_each_others_mutations(storage):
    manager_a = TemporalVersionManager(storage_path=PG_DSN)
    manager_b = TemporalVersionManager(storage_path=PG_DSN)
    try:
        assert manager_a.owner_id != manager_b.owner_id

        manager_a.record_mutation("ADD_NODE", "a1", {"id": "a1"})
        manager_b.record_mutation("ADD_NODE", "b1", {"id": "b1"})

        manager_a.create_snapshot(
            {"nodes": [{"id": "a1"}], "edges": []},
            "v1", "a@example.com", "first",
        )
        assert manager_a.storage.get_entity_history("a1")[0]["version_label"] == "v1"
        assert manager_b.storage.get_entity_history("b1")[0]["version_label"] is None

        manager_b.create_snapshot(
            {"nodes": [{"id": "b1"}], "edges": []},
            "v2", "b@example.com", "second",
        )
        assert manager_b.storage.get_entity_history("b1")[0]["version_label"] == "v2"
        assert manager_a.storage.get_entity_history("a1")[0]["version_label"] == "v1"
    finally:
        manager_a.storage.close()
        manager_b.storage.close()


def test_connection_reused_across_graph_mutations(storage, monkeypatch):
    import psycopg

    manager = TemporalVersionManager(storage_path=PG_DSN)
    try:
        shared = manager.storage._conn
        assert shared is not None and not shared.closed

        opens = []
        original_connect = psycopg.connect

        def counting_connect(*args, **kwargs):
            opens.append(1)
            return original_connect(*args, **kwargs)

        monkeypatch.setattr(psycopg, "connect", counting_connect)
        for i in range(5):
            manager.record_mutation("ADD_NODE", f"n{i}", {"i": i})

        assert opens == []
        assert manager.storage._conn is shared
        assert len(manager.storage.get_entity_history("n4")) == 1
    finally:
        manager.storage.close()


def test_connection_reconnects_after_loss(storage):
    first = storage._conn
    assert first is not None and not first.closed
    first.close()

    storage.save_mutation(
        {"timestamp": "t1", "operation": "add", "entity_id": "e1",
         "payload": {}, "version_label": None, "owner_id": "o"}
    )
    assert storage._conn is not None
    assert storage._conn is not first
    assert len(storage.get_entity_history("e1")) == 1


def test_connection_reset_after_statement_failure(storage):
    import psycopg

    class DeadConnection:
        closed = False

        def execute(self, *args, **kwargs):
            raise psycopg.OperationalError("server closed the connection unexpectedly")

        def close(self):
            self.closed = True

    dead = DeadConnection()
    storage._conn = dead
    with pytest.raises(ProcessingError, match="Failed to save mutation"):
        storage.save_mutation(
            {"timestamp": "t1", "operation": "add", "entity_id": "e1",
             "payload": {}, "version_label": None, "owner_id": "o"}
        )
    assert storage._conn is None

    storage.save_mutation(
        {"timestamp": "t1", "operation": "add", "entity_id": "e1",
         "payload": {}, "version_label": None, "owner_id": "o"}
    )
    assert storage._conn is not None and storage._conn is not dead
    assert len(storage.get_entity_history("e1")) == 1


def test_kg_temporal_version_manager_selects_postgres_storage(storage):
    from semantica.kg import TemporalVersionManager as KgTemporalVersionManager

    manager = KgTemporalVersionManager(storage_path=PG_DSN)
    assert isinstance(manager.storage, PostgresVersionStorage)
    try:
        snapshot = manager.create_snapshot(
            {"entities": [], "relationships": []},
            "kg-v1", "alice@example.com", "kg snapshot",
        )
        assert snapshot["label"] == "kg-v1"
        assert manager.storage.get("kg-v1")["label"] == "kg-v1"
    finally:
        manager.storage.close()
