"""
Tests for the Version Storage module.

This module tests the storage abstraction layer and concrete implementations
for persistent version management.
"""

import os
import tempfile
import pytest
from pathlib import Path

from semantica.change_management import (
    VersionStorage, InMemoryVersionStorage, SQLiteVersionStorage,
    compute_checksum, verify_checksum
)
from semantica.utils.exceptions import ValidationError, ProcessingError


class TestInMemoryVersionStorage:
    """Test cases for InMemoryVersionStorage."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.storage = InMemoryVersionStorage()
        self.sample_snapshot = {
            "label": "v1.0",
            "timestamp": "2024-01-15T10:30:00Z",
            "author": "alice@company.com",
            "description": "Initial version",
            "checksum": "abc123",
            "entities": [{"id": "1", "name": "Entity1"}],
            "relationships": [{"source": "1", "target": "2", "type": "relates"}],
            "metadata": {"version": "1.0"}
        }
    
    def test_save_and_get_snapshot(self):
        """Test saving and retrieving a snapshot."""
        self.storage.save(self.sample_snapshot)
        retrieved = self.storage.get("v1.0")
        
        assert retrieved is not None
        assert retrieved["label"] == "v1.0"
        assert retrieved["author"] == "alice@company.com"
        assert len(retrieved["entities"]) == 1
    
    def test_save_snapshot_without_label_raises_error(self):
        """Test that saving snapshot without label raises ValidationError."""
        invalid_snapshot = self.sample_snapshot.copy()
        del invalid_snapshot["label"]
        
        with pytest.raises(ValidationError, match="Snapshot must have a 'label' field"):
            self.storage.save(invalid_snapshot)
    
    def test_save_duplicate_label_raises_error(self):
        """Test that saving duplicate label raises ValidationError."""
        self.storage.save(self.sample_snapshot)
        
        with pytest.raises(ValidationError, match="Version 'v1.0' already exists"):
            self.storage.save(self.sample_snapshot)
    
    def test_get_nonexistent_snapshot_returns_none(self):
        """Test that getting nonexistent snapshot returns None."""
        result = self.storage.get("nonexistent")
        assert result is None
    
    def test_list_all_empty_storage(self):
        """Test listing all snapshots from empty storage."""
        result = self.storage.list_all()
        assert result == []
    
    def test_list_all_with_snapshots(self):
        """Test listing all snapshots with data."""
        self.storage.save(self.sample_snapshot)
        
        snapshot2 = self.sample_snapshot.copy()
        snapshot2["label"] = "v2.0"
        self.storage.save(snapshot2)
        
        result = self.storage.list_all()
        assert len(result) == 2
        
        labels = [item["label"] for item in result]
        assert "v1.0" in labels
        assert "v2.0" in labels
        
        # Check metadata structure
        for item in result:
            assert "entity_count" in item
            assert "relationship_count" in item
            assert item["entity_count"] == 1
            assert item["relationship_count"] == 1
    
    def test_exists_method(self):
        """Test the exists method."""
        assert not self.storage.exists("v1.0")
        
        self.storage.save(self.sample_snapshot)
        assert self.storage.exists("v1.0")
        assert not self.storage.exists("v2.0")
    
    def test_delete_method(self):
        """Test the delete method."""
        # Delete non-existent returns False
        assert not self.storage.delete("nonexistent")
        
        # Save and delete existing returns True
        self.storage.save(self.sample_snapshot)
        assert self.storage.delete("v1.0")
        assert not self.storage.exists("v1.0")
    
    def test_data_isolation(self):
        """Test that returned data is isolated from internal storage."""
        self.storage.save(self.sample_snapshot)
        retrieved = self.storage.get("v1.0")
        
        # Modify retrieved data
        retrieved["entities"].append({"id": "2", "name": "Entity2"})
        
        # Original should be unchanged
        retrieved_again = self.storage.get("v1.0")
        assert len(retrieved_again["entities"]) == 1


class TestSQLiteVersionStorage:
    """Test cases for SQLiteVersionStorage."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_versions.db")
        self.storage = SQLiteVersionStorage(self.db_path)
        
        self.sample_snapshot = {
            "label": "v1.0",
            "timestamp": "2024-01-15T10:30:00Z",
            "author": "alice@company.com",
            "description": "Initial version",
            "checksum": "abc123",
            "entities": [{"id": "1", "name": "Entity1"}],
            "relationships": [{"source": "1", "target": "2", "type": "relates"}],
            "metadata": {"version": "1.0"}
        }
    
    def teardown_method(self):
        """Clean up test fixtures."""
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        os.rmdir(self.temp_dir)
    
    def test_database_initialization(self):
        """Test that database is properly initialized."""
        assert os.path.exists(self.db_path)
        
        # Verify table exists
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='versions'")
        result = cursor.fetchone()
        conn.close()
        
        assert result is not None
    
    def test_save_and_get_snapshot(self):
        """Test saving and retrieving a snapshot from SQLite."""
        self.storage.save(self.sample_snapshot)
        retrieved = self.storage.get("v1.0")
        
        assert retrieved is not None
        assert retrieved["label"] == "v1.0"
        assert retrieved["author"] == "alice@company.com"
        assert len(retrieved["entities"]) == 1
        assert retrieved["entities"][0]["name"] == "Entity1"
    
    def test_save_duplicate_label_raises_error(self):
        """Test that saving duplicate label raises ValidationError."""
        self.storage.save(self.sample_snapshot)
        
        with pytest.raises(ValidationError, match="Version 'v1.0' already exists"):
            self.storage.save(self.sample_snapshot)
    
    def test_persistence_across_instances(self):
        """Test that data persists across storage instances."""
        # Save with first instance
        self.storage.save(self.sample_snapshot)
        
        # Create new instance and retrieve
        new_storage = SQLiteVersionStorage(self.db_path)
        retrieved = new_storage.get("v1.0")
        
        assert retrieved is not None
        assert retrieved["label"] == "v1.0"
    
    def test_list_all_with_ordering(self):
        """Test that list_all returns items ordered by timestamp."""
        # Save multiple snapshots
        snapshot1 = self.sample_snapshot.copy()
        snapshot1["timestamp"] = "2024-01-15T10:30:00Z"
        
        snapshot2 = self.sample_snapshot.copy()
        snapshot2["label"] = "v2.0"
        snapshot2["timestamp"] = "2024-01-15T11:30:00Z"
        
        self.storage.save(snapshot1)
        self.storage.save(snapshot2)
        
        result = self.storage.list_all()
        assert len(result) == 2
        
        # Should be ordered by timestamp DESC (newest first)
        assert result[0]["label"] == "v2.0"
        assert result[1]["label"] == "v1.0"
    
    def test_exists_method(self):
        """Test the exists method with SQLite."""
        assert not self.storage.exists("v1.0")
        
        self.storage.save(self.sample_snapshot)
        assert self.storage.exists("v1.0")
    
    def test_delete_method(self):
        """Test the delete method with SQLite."""
        # Delete non-existent returns False
        assert not self.storage.delete("nonexistent")
        
        # Save and delete existing returns True
        self.storage.save(self.sample_snapshot)
        assert self.storage.delete("v1.0")
        assert not self.storage.exists("v1.0")
    
    def test_directory_creation(self):
        """Test that storage creates directories if they don't exist."""
        nested_path = os.path.join(self.temp_dir, "nested", "path", "versions.db")
        storage = SQLiteVersionStorage(nested_path)
        
        assert os.path.exists(nested_path)
        
        # Clean up
        os.remove(nested_path)
        os.rmdir(os.path.dirname(nested_path))
        os.rmdir(os.path.dirname(os.path.dirname(nested_path)))


class TestChecksumUtilities:
    """Test cases for checksum computation and verification."""
    
    def test_compute_checksum_deterministic(self):
        """Test that checksum computation is deterministic."""
        data = {
            "entities": [{"id": "1", "name": "Entity1"}],
            "relationships": [{"source": "1", "target": "2"}],
            "metadata": {"version": "1.0"}
        }
        
        checksum1 = compute_checksum(data)
        checksum2 = compute_checksum(data)
        
        assert checksum1 == checksum2
        assert len(checksum1) == 64  # SHA-256 hex length
    
    def test_compute_checksum_different_data(self):
        """Test that different data produces different checksums."""
        data1 = {"entities": [{"id": "1", "name": "Entity1"}]}
        data2 = {"entities": [{"id": "1", "name": "Entity2"}]}
        
        checksum1 = compute_checksum(data1)
        checksum2 = compute_checksum(data2)
        
        assert checksum1 != checksum2
    
    def test_compute_checksum_order_independence(self):
        """Test that key order doesn't affect checksum."""
        data1 = {"b": 2, "a": 1}
        data2 = {"a": 1, "b": 2}
        
        checksum1 = compute_checksum(data1)
        checksum2 = compute_checksum(data2)
        
        assert checksum1 == checksum2
    
    def test_verify_checksum_valid(self):
        """Test verifying a valid checksum."""
        data = {"entities": [{"id": "1"}], "metadata": {}}
        checksum = compute_checksum(data)
        
        snapshot = data.copy()
        snapshot["checksum"] = checksum
        
        assert verify_checksum(snapshot) is True
    
    def test_verify_checksum_invalid(self):
        """Test verifying an invalid checksum."""
        snapshot = {
            "entities": [{"id": "1"}],
            "metadata": {},
            "checksum": "invalid_checksum"
        }
        
        assert verify_checksum(snapshot) is False
    
    def test_verify_checksum_missing(self):
        """Test verifying snapshot without checksum."""
        snapshot = {
            "entities": [{"id": "1"}],
            "metadata": {}
        }
        
        assert verify_checksum(snapshot) is False
    
    def test_verify_checksum_with_modified_data(self):
        """Test that verification fails when data is modified."""
        data = {"entities": [{"id": "1"}], "metadata": {}}
        checksum = compute_checksum(data)
        
        # Modify data after computing checksum
        snapshot = data.copy()
        snapshot["entities"].append({"id": "2"})
        snapshot["checksum"] = checksum
        
        assert verify_checksum(snapshot) is False


class TestOwnerScopedMutations:
    """Pending mutations are attributed to the manager that recorded them."""

    def test_in_memory_mutations_scoped_by_owner(self):
        storage = InMemoryVersionStorage()
        storage.save_mutation(
            {"timestamp": "t1", "operation": "add", "entity_id": "e1",
             "payload": {}, "version_label": None, "owner_id": "owner-a"}
        )
        storage.save_mutation(
            {"timestamp": "t2", "operation": "add", "entity_id": "e2",
             "payload": {}, "version_label": None, "owner_id": "owner-b"}
        )

        storage.assign_version_to_unlabeled_mutations("v1", owner_id="owner-a")

        history_a = storage.get_entity_history("e1")[0]
        history_b = storage.get_entity_history("e2")[0]
        assert history_a["version_label"] == "v1"
        assert history_b["version_label"] is None
        assert "owner_id" not in history_a
        assert "owner_id" not in history_b

    def test_sqlite_mutations_scoped_by_owner(self, tmp_path):
        storage = SQLiteVersionStorage(str(tmp_path / "versions.db"))
        storage.save_mutation(
            {"timestamp": "t1", "operation": "add", "entity_id": "e1",
             "payload": {}, "owner_id": "owner-a"}
        )
        storage.save_mutation(
            {"timestamp": "t2", "operation": "add", "entity_id": "e2",
             "payload": {}, "owner_id": "owner-b"}
        )

        storage.assign_version_to_unlabeled_mutations("v1", owner_id="owner-a")

        assert storage.get_entity_history("e1")[0]["version_label"] == "v1"
        assert storage.get_entity_history("e2")[0]["version_label"] is None

        storage.assign_version_to_unlabeled_mutations("v2", owner_id="owner-b")
        assert storage.get_entity_history("e2")[0]["version_label"] == "v2"

    def test_sqlite_two_managers_do_not_claim_each_others_mutations(self, tmp_path):
        from semantica.change_management import TemporalVersionManager

        db_path = str(tmp_path / "shared.db")
        manager_a = TemporalVersionManager(storage_path=db_path)
        manager_b = TemporalVersionManager(storage_path=db_path)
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

    def test_manager_owner_id_is_stable_across_instances(self, tmp_path):
        from semantica.change_management import TemporalVersionManager

        db_path = str(tmp_path / "stable.db")
        first = TemporalVersionManager(storage_path=db_path, owner_id="graph-a")
        first.record_mutation("ADD_NODE", "n1", {"id": "n1"})

        second = TemporalVersionManager(storage_path=db_path, owner_id="graph-a")
        second.create_snapshot(
            {"nodes": [{"id": "n1"}], "edges": []},
            "v1", "a@example.com", "snap",
        )
        assert first.storage.get_entity_history("n1")[0]["version_label"] == "v1"

    def test_sqlite_migrates_legacy_mutation_log_without_owner_column(self, tmp_path):
        import sqlite3

        db_path = tmp_path / "legacy.db"
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE mutation_log ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, operation TEXT, "
            "entity_id TEXT, payload TEXT, version_label TEXT)"
        )
        conn.commit()
        conn.close()

        storage = SQLiteVersionStorage(str(db_path))
        storage.save_mutation(
            {"timestamp": "t1", "operation": "add", "entity_id": "e1",
             "payload": {}, "owner_id": "owner-a"}
        )
        storage.assign_version_to_unlabeled_mutations("v1", owner_id="owner-a")
        assert storage.get_entity_history("e1")[0]["version_label"] == "v1"


def test_postgres_errors_do_not_leak_credentials_in_traceback(monkeypatch):
    import threading
    import traceback

    from semantica.change_management import version_storage as vs
    from semantica.change_management.version_storage import PostgresVersionStorage

    class FakePsycopgError(Exception):
        pass

    class FakePsycopg:
        Error = FakePsycopgError

        @staticmethod
        def connect(*args, **kwargs):
            raise FakePsycopgError(
                "connection failed: postgresql://alice:SECRET@db.internal:5432/app "
                "password=realpw"
            )

    monkeypatch.setattr(vs, "_psycopg", lambda: FakePsycopg)

    storage = object.__new__(PostgresVersionStorage)
    storage.dsn = "postgresql://alice:SECRET@db.internal:5432/app"
    storage.storage_path = storage.dsn
    storage._lock = threading.RLock()
    storage._conn = None
    storage.logger = vs.get_logger("postgres_storage")

    calls = [
        storage._init_database,
        lambda: storage.save({"label": "v1", "timestamp": "", "author": "", "description": "", "checksum": ""}),
        lambda: storage.get("v1"),
        storage.list_all,
        lambda: storage.exists("v1"),
        lambda: storage.delete("v1"),
        lambda: storage.save_tag("latest", "v1"),
        lambda: storage.get_tag("latest"),
        storage.list_tags,
        lambda: storage.save_mutation({"timestamp": "t", "operation": "add", "entity_id": "e", "payload": {}}),
        lambda: storage.get_entity_history("e"),
        lambda: storage.assign_version_to_unlabeled_mutations("v1"),
    ]

    for call in calls:
        with pytest.raises(ProcessingError) as excinfo:
            call()
        err = excinfo.value
        formatted = "".join(traceback.format_exception(type(err), err, err.__traceback__))
        assert "SECRET" not in str(err)
        assert "realpw" not in str(err)
        assert "SECRET" not in formatted
        assert "realpw" not in formatted


def test_redact_dsn_masks_credentials():
    from semantica.change_management.version_storage import redact_dsn

    cases = [
        "postgresql://user:realpw@host:5432/db",
        "postgresql:/user:p@ssSECRET@host/db",
        "postgresql:/:@SECRET@host/db",
        "host=db password='a\\'bSECRET'",
        "host=db password='SECRET'",
        "postgresql://host/db?password=SECRET",
        "failed to resolve host 'ssSECRET@127.0.0.1'",
    ]
    for raw in cases:
        out = redact_dsn(raw)
        assert "SECRET" not in out, (raw, out)
        assert "realpw" not in out, (raw, out)
    assert ":5432/db" in redact_dsn(cases[0])
