"""PostgreSQL provenance storage tests.

Run with a disposable PostgreSQL schema exported as ``SEMANTICA_TEST_PG_DSN``,
e.g. ``postgresql://user:pw@host/db?options=-csearch_path%3Dsemantica_provenance_test``.
Skipped when the variable is unset so the default suite stays SQLite-only.
"""
from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from semantica.provenance import PostgresStorage, ProvenanceManager

PG_DSN = os.environ.get("SEMANTICA_TEST_PG_DSN", "").strip()

pytestmark = pytest.mark.skipif(not PG_DSN, reason="SEMANTICA_TEST_PG_DSN not set")


@pytest.fixture()
def manager():
    mgr = ProvenanceManager(storage_path=PG_DSN)
    assert isinstance(mgr.storage, PostgresStorage)
    mgr.storage.clear()
    yield mgr
    mgr.storage.clear()


def test_crud_and_chain(manager):
    manager.track_entity("e1", source="doc1", source_location="p1", metadata={"a": 1})
    manager.track_entity(
        "e2", source="doc2", source_location="p2", metadata={"b": 2},
        parent_entity_id="e1",
    )

    e1 = manager.storage.retrieve("e1")
    assert e1 is not None and e1.entity_id == "e1"
    assert e1.metadata == {"a": 1}
    assert len(manager.storage.retrieve_all()) == 2

    lineage = manager.storage.trace_lineage("e2")
    assert [entry.entity_id for entry in lineage] == ["e2", "e1"]
    descendants = manager.storage.trace_descendants("e1")
    assert [entry.entity_id for entry in descendants] == ["e2"]

    result = manager.verify_chain()
    assert result["valid"] and result["total_entries"] == 2
    head = manager.storage.get_chain_head()
    assert head is not None and head[0] == 2


def test_update_replaces_row_and_keeps_chain_valid(manager):
    manager.track_entity("e1", source="doc1", source_location="p1", metadata={"a": 1})
    head_before = manager.storage.get_chain_head()
    manager.track_entity("e1", source="doc1v2", source_location="p1", metadata={"a": 1})
    entry = manager.storage.retrieve("e1")
    assert entry is not None and entry.source_document == "doc1v2"
    head_after = manager.storage.get_chain_head()
    assert head_after is not None and head_before is not None
    assert head_after[0] > head_before[0]
    assert manager.verify_chain()["valid"]


def test_clear(manager):
    manager.track_entity("e1", source="doc1")
    assert manager.storage.clear() >= 1
    assert manager.storage.retrieve_all() == []


def test_clear_serializes_with_concurrent_writer(manager):
    """clear() takes the same advisory lock as writers.

    A writer holds a transaction with an uncommitted insert while clear()
    runs concurrently.  Without the lock, clear() counts only the committed
    row, deletes it and returns 1, then the writer's row commits: the
    returned count no longer matches the rows removed and the table is not
    empty.  With the lock, clear() waits for the writer and counts/deletes
    both rows.
    """
    import psycopg

    manager.track_entity("e1", source="doc1")

    writer_locked = threading.Event()
    release_writer = threading.Event()
    clear_result = {}
    errors = []

    def writer():
        try:
            with manager.storage.transaction() as conn:
                manager.track_entity("e2", source="doc2", _conn=conn)
                writer_locked.set()
                if not release_writer.wait(timeout=15):
                    raise TimeoutError("writer was not released")
        except Exception as exc:  # pragma: no cover - surfaced via errors
            errors.append(exc)

    def clearer():
        try:
            clear_result["count"] = manager.storage.clear()
        except Exception as exc:  # pragma: no cover - surfaced via errors
            errors.append(exc)

    writer_thread = threading.Thread(target=writer)
    writer_thread.start()
    assert writer_locked.wait(timeout=15)

    clear_thread = threading.Thread(target=clearer)
    clear_thread.start()
    try:
        blocked = False
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and clear_thread.is_alive():
            with psycopg.connect(PG_DSN, autocommit=True) as conn:
                waiting = conn.execute(
                    "SELECT COUNT(*) FROM pg_locks l "
                    "JOIN pg_database d ON d.oid = l.database "
                    "WHERE l.locktype = 'advisory' AND NOT l.granted "
                    "AND d.datname = current_database()"
                ).fetchone()[0]
            if waiting:
                blocked = True
                break
            time.sleep(0.05)
        assert blocked, "clear() did not wait for the writers' advisory lock"
    finally:
        release_writer.set()
        writer_thread.join(timeout=15)
        clear_thread.join(timeout=15)

    assert not errors, errors
    assert clear_result["count"] == 2
    assert manager.storage.retrieve_all() == []


def test_explicit_storage_instance_and_empty_fields(manager):
    mgr = ProvenanceManager(storage=PostgresStorage(PG_DSN))
    mgr.track_entity("solo", source="", metadata={})
    entry = mgr.storage.retrieve("solo")
    assert entry is not None
    assert entry.source_document == ""
    assert entry.metadata == {}
    assert entry.used_entities == []
    assert entry.informed_by_activities == []


def test_used_entities_and_max_depth(manager):
    manager.track_entity("e1", source="d1")
    manager.track_entity("e2", source="d2", used_entities=["e1"])
    manager.track_entity("e3", source="d3", used_entities=["e2"])

    full = [e.entity_id for e in manager.storage.trace_lineage("e3")]
    assert full == ["e3", "e2", "e1"]
    shallow = [e.entity_id for e in manager.storage.trace_lineage("e3", max_depth=1)]
    assert shallow == ["e3"]

    desc = [e.entity_id for e in manager.storage.trace_descendants("e1")]
    assert set(desc) == {"e2", "e3"}
    assert manager.verify_chain()["valid"]


def test_savepoint_rollback_keeps_transaction_usable(manager):
    with manager.storage.transaction() as conn:
        with pytest.raises(Exception):
            with manager.storage.savepoint(conn):
                conn.cursor().execute("SELECT 1/0")
        row = conn.cursor().execute("SELECT 1").fetchone()
        assert row is not None and row[0] == 1
    manager.track_entity("e1", source="doc1")
    assert manager.verify_chain()["valid"]


def test_concurrent_writers_are_serialized(manager):
    from concurrent.futures import ThreadPoolExecutor

    def worker(idx: int) -> None:
        mgr = ProvenanceManager(storage_path=PG_DSN)
        for j in range(5):
            mgr.track_entity(f"t{idx}_{j}", source="doc")

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, (1, 2)))

    entries = manager.storage.retrieve_all()
    assert len(entries) == 10
    seqs = [e.sequence_id for e in entries if e.sequence_id is not None]
    assert len(seqs) == 10 and len(set(seqs)) == 10
    assert manager.verify_chain()["valid"]


def test_concurrent_relationship_writers_are_serialized(manager):
    def worker(idx: int) -> None:
        mgr = ProvenanceManager(storage_path=PG_DSN)
        for j in range(5):
            mgr.track_relationship(f"r{idx}_{j}", "doc")

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, (1, 2)))

    entries = manager.storage.retrieve_all()
    assert len(entries) == 10
    seqs = [e.sequence_id for e in entries if e.sequence_id is not None]
    assert len(seqs) == 10 and len(set(seqs)) == 10
    assert manager.verify_chain()["valid"]
