"""
Version Storage Module

This module provides abstract storage interfaces and concrete implementations
for persistent version management in Semantica (in-memory, SQLite, and
optional PostgreSQL backends).

Key Features:
    - Abstract VersionStorage interface
    - In-memory storage implementation
    - SQLite-based persistent storage implementation
    - PostgreSQL-based persistent storage implementation (optional psycopg)
    - Checksum computation and validation
    - Thread-safe operations
    - Tagging and Granular Mutation Logging (Audit Trail)

Main Classes:
    - VersionStorage: Abstract base class for storage backends
    - InMemoryVersionStorage: Dictionary-based in-memory storage
    - SQLiteVersionStorage: SQLite-based persistent storage
    - PostgresVersionStorage: PostgreSQL-based persistent storage (DSN-selected)

Example Usage:
    >>> from semantica.change_management.version_storage import SQLiteVersionStorage
    >>> storage = SQLiteVersionStorage("versions.db")
    >>> storage.save(snapshot)
    >>> versions = storage.list_all()

Author: Semantica Contributors
License: MIT
"""

import hashlib
import json
import re
import sqlite3
import threading
import warnings
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..utils.exceptions import ProcessingError, ValidationError
from ..utils.logging import get_logger


def _snapshot_collections(snapshot: Dict[str, Any]) -> tuple[List[Any], List[Any]]:
    """Normalize snapshot collections for compatibility-aware reads."""
    entities = snapshot.get("entities")
    if entities is None:
        entities = snapshot.get("nodes", [])

    relationships = snapshot.get("relationships")
    if relationships is None:
        relationships = snapshot.get("edges", [])

    return list(entities or []), list(relationships or [])

def create_graph_snapshot_record(
    version_id: str,
    graph_uri: str,
    author: str = "system",
    description: str = "Graph snapshot",
    metadata: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Creates a standardized snapshot metadata record for a named graph.

    .. deprecated::
        ``create_graph_snapshot_record()`` is deprecated and will be removed in
        a future major version. It has no callers inside Semantica; build the
        record inline and checksum it with
        :func:`semantica.change_management.compute_checksum` instead.

    Args:
        version_id: Unique identifier for this snapshot
        graph_uri: The underlying named graph URI in the triplet store
        author: Creator of the snapshot
        description: Purpose or context of the snapshot
        metadata: Additional tags or pipeline context
    """
    warnings.warn(
        "create_graph_snapshot_record() is deprecated and will be removed in a "
        "future major version. Build the snapshot record inline and use "
        "semantica.change_management.compute_checksum() instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    
    record = {
        "label": version_id,
        "version_id": version_id,
        "graph_uri": graph_uri,
        "timestamp": datetime.now().isoformat(),
        "author": author,
        "description": description,
        "metadata": metadata or {},
    }
    
    record["checksum"] = compute_checksum(record)
    return record


class VersionStorage(ABC):
    """
    Abstract base class for version storage backends.

    This interface defines the contract that all storage implementations
    must follow for version management operations.
    """

    @abstractmethod
    def save(self, snapshot: Dict[str, Any]) -> None:
        """Save a version snapshot."""
        pass

    @abstractmethod
    def get(self, label: str) -> Optional[Dict[str, Any]]:
        """Retrieve a version snapshot by label."""
        pass

    @abstractmethod
    def list_all(self) -> List[Dict[str, Any]]:
        """List all version snapshots."""
        pass

    @abstractmethod
    def exists(self, label: str) -> bool:
        """Check if a version exists."""
        pass

    @abstractmethod
    def delete(self, label: str) -> bool:
        """Delete a version snapshot."""
        pass


    @abstractmethod
    def save_tag(self, tag_name: str, version_label: str) -> None:
        """Save a named tag pointing to a specific version."""
        pass

    @abstractmethod
    def get_tag(self, tag_name: str) -> Optional[str]:
        """Retrieve the version label associated with a tag."""
        pass

    @abstractmethod
    def list_tags(self) -> Dict[str, str]:
        """List all tags as a mapping of tag_name -> version_label."""
        pass

    @abstractmethod
    def save_mutation(self, mutation: Dict[str, Any]) -> None:
        """Save a granular mutation record for the audit trail.

        A mutation may include an ``owner_id`` key identifying the manager
        that recorded it. See :meth:`assign_version_to_unlabeled_mutations`
        for owner-scoped snapshot attribution.
        """
        pass

    @abstractmethod
    def get_entity_history(self, entity_id: str) -> List[Dict[str, Any]]:
        """Retrieve the chronological mutation history for a specific entity."""
        pass

    @abstractmethod
    def assign_version_to_unlabeled_mutations(
        self, version_label: str, owner_id: Optional[str] = None
    ) -> None:
        """Attach a version label to unlabeled mutations recorded since the last snapshot.

        When ``owner_id`` is provided, only unlabeled mutations recorded with
        that owner id are labelled; pending mutations from other managers
        sharing the same store are left untouched.
        """
        pass


class InMemoryVersionStorage(VersionStorage):
    """
    In-memory version storage implementation.

    This implementation stores all version data in memory using a dictionary.
    Data is lost when the process ends.
    """

    def __init__(self):
        """Initialize in-memory storage."""
        self._storage: Dict[str, Dict[str, Any]] = {}
        self._tags: Dict[str, str] = {}
        self._mutations: List[Dict[str, Any]] = []
        self._lock = threading.RLock()
        self.logger = get_logger("in_memory_storage")

    def save(self, snapshot: Dict[str, Any]) -> None:
        """Save snapshot to memory."""
        label = snapshot.get("label")
        if not label:
            raise ValidationError("Snapshot must have a 'label' field")

        with self._lock:
            if label in self._storage:
                raise ValidationError(f"Version '{label}' already exists")

            # Deep copy to prevent external modifications
            self._storage[label] = json.loads(json.dumps(snapshot))
            self.logger.debug(f"Saved version '{label}' to memory")

    def get(self, label: str) -> Optional[Dict[str, Any]]:
        """Retrieve snapshot from memory."""
        with self._lock:
            snapshot = self._storage.get(label)
            if snapshot:
                # Return deep copy to prevent external modifications
                return json.loads(json.dumps(snapshot))
            return None

    def list_all(self) -> List[Dict[str, Any]]:
        """List all snapshots in memory."""
        with self._lock:
            # Return metadata only (without full graph data)
            metadata_list = []
            for label, snapshot in self._storage.items():
                entities, relationships = _snapshot_collections(snapshot)
                metadata = {
                    "label": snapshot.get("label"),
                    "version_id": snapshot.get("version_id", snapshot.get("label")),
                    "graph_uri": snapshot.get("graph_uri"),
                    "timestamp": snapshot.get("timestamp"),
                    "author": snapshot.get("author"),
                    "description": snapshot.get("description"),
                    "checksum": snapshot.get("checksum"),
                    "entity_count": len(entities),
                    "relationship_count": len(relationships),
                    }
                metadata_list.append(metadata)
            return metadata_list

    def exists(self, label: str) -> bool:
        """Check if version exists in memory."""
        with self._lock:
            return label in self._storage

    def delete(self, label: str) -> bool:
        """Delete version from memory."""
        with self._lock:
            if label in self._storage:
                del self._storage[label]
                self.logger.debug(f"Deleted version '{label}' from memory")
                return True
            return False

    def save_tag(self, tag_name: str, version_label: str) -> None:
        with self._lock:
            self._tags[tag_name] = version_label

    def get_tag(self, tag_name: str) -> Optional[str]:
        with self._lock:
            return self._tags.get(tag_name)

    def list_tags(self) -> Dict[str, str]:
        with self._lock:
            return self._tags.copy()

    def save_mutation(self, mutation: Dict[str, Any]) -> None:
        with self._lock:
            self._mutations.append(json.loads(json.dumps(mutation)))

    def get_entity_history(self, entity_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {k: v for k, v in mutation.items() if k != "owner_id"}
                for mutation in self._mutations
                if mutation.get("entity_id") == entity_id
            ]

    def assign_version_to_unlabeled_mutations(
        self, version_label: str, owner_id: Optional[str] = None
    ) -> None:
        with self._lock:
            for mutation in self._mutations:
                if mutation.get("version_label") is not None:
                    continue
                if owner_id is not None and mutation.get("owner_id") != owner_id:
                    continue
                mutation["version_label"] = version_label


class SQLiteVersionStorage(VersionStorage):
    """
    SQLite-based persistent version storage implementation.

    This implementation stores version data in a SQLite database file,
    providing persistence across process restarts.
    """

    def __init__(self, storage_path: str):
        """
        Initialize SQLite storage.

        Args:
            storage_path: Path to SQLite database file
        """
        self.storage_path = Path(storage_path)
        self._lock = threading.RLock()
        self.logger = get_logger("sqlite_storage")

        # Create directory if it doesn't exist
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)

        # Initialize database
        self._init_database()

    def _init_database(self) -> None:
        """Initialize SQLite database schema."""
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS versions (
                        label TEXT PRIMARY KEY,
                        timestamp TEXT NOT NULL,
                        author TEXT NOT NULL,
                        description TEXT NOT NULL,
                        checksum TEXT NOT NULL,
                        snapshot_data TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                """)
                
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS version_tags (
                        tag_name TEXT PRIMARY KEY,
                        version_label TEXT NOT NULL
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS mutation_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT,
                        operation TEXT,
                        entity_id TEXT,
                        payload TEXT,
                        version_label TEXT,
                        owner_id TEXT
                    )
                """)
                cursor.execute("PRAGMA table_info(mutation_log)")
                if "owner_id" not in {row[1] for row in cursor.fetchall()}:
                    cursor.execute(
                        "ALTER TABLE mutation_log ADD COLUMN owner_id TEXT"
                    )
                conn.commit()
                self.logger.debug(f"Initialized SQLite database at {self.storage_path}")
            finally:
                conn.close()

    def save(self, snapshot: Dict[str, Any]) -> None:
        """Save snapshot to SQLite database."""
        label = snapshot.get("label")
        if not label:
            raise ValidationError("Snapshot must have a 'label' field")

        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()

                # Check if version already exists
                cursor.execute("SELECT label FROM versions WHERE label = ?", (label,))
                if cursor.fetchone():
                    raise ValidationError(f"Version '{label}' already exists")

                # Insert new version
                cursor.execute(
                    """
                    INSERT INTO versions 
                    (label, timestamp, author, description, checksum, snapshot_data, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                    (
                        label,
                        snapshot.get("timestamp", ""),
                        snapshot.get("author", ""),
                        snapshot.get("description", ""),
                        snapshot.get("checksum", ""),
                        json.dumps(snapshot),
                        datetime.now().isoformat(),
                    ),
                )

                conn.commit()
                self.logger.debug(f"Saved version '{label}' to SQLite database")

            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to save version to database: {e}")
            finally:
                conn.close()

    def get(self, label: str) -> Optional[Dict[str, Any]]:
        """Retrieve snapshot from SQLite database."""
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT snapshot_data FROM versions WHERE label = ?
                """,
                    (label,),
                )

                row = cursor.fetchone()
                if not row:
                    return None

                return json.loads(row[0])

            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to retrieve version from database: {e}")
            finally:
                conn.close()

    def list_all(self) -> List[Dict[str, Any]]:
        """List all snapshots in SQLite database."""
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT snapshot_data FROM versions ORDER BY timestamp DESC
                """)

                metadata_list = []
                for row in cursor.fetchall():
                    snapshot = json.loads(row[0])
                    entities, relationships = _snapshot_collections(snapshot)

                    metadata = {
                        "label": snapshot.get("label"),
                        "version_id": snapshot.get("version_id", snapshot.get("label")),
                        "graph_uri": snapshot.get("graph_uri"),
                        "timestamp": snapshot.get("timestamp"),
                        "author": snapshot.get("author"),
                        "description": snapshot.get("description"),
                        "checksum": snapshot.get("checksum"),
                        "entity_count": len(entities),
                        "relationship_count": len(relationships),
                    }
                    metadata_list.append(metadata)

                return metadata_list

            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to list versions from database: {e}")
            finally:
                conn.close()

    def exists(self, label: str) -> bool:
        """Check if version exists in SQLite database."""
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT 1 FROM versions WHERE label = ?", (label,))
                return cursor.fetchone() is not None
            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to check version existence: {e}")
            finally:
                conn.close()

    def delete(self, label: str) -> bool:
        """Delete version from SQLite database."""
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM versions WHERE label = ?", (label,))
                deleted = cursor.rowcount > 0
                conn.commit()

                if deleted:
                    self.logger.debug(f"Deleted version '{label}' from SQLite database")

                return deleted

            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to delete version from database: {e}")
            finally:
                conn.close()

    def save_tag(self, tag_name: str, version_label: str) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO version_tags (tag_name, version_label)
                    VALUES (?, ?)
                    """,
                    (tag_name, version_label)
                )
                conn.commit()
            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to save tag: {e}")
            finally:
                conn.close()

    def get_tag(self, tag_name: str) -> Optional[str]:
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT version_label FROM version_tags WHERE tag_name = ?", (tag_name,))
                row = cursor.fetchone()
                return row[0] if row else None
            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to get tag: {e}")
            finally:
                conn.close()

    def list_tags(self) -> Dict[str, str]:
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT tag_name, version_label FROM version_tags")
                return {row[0]: row[1] for row in cursor.fetchall()}
            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to list tags: {e}")
            finally:
                conn.close()

    def save_mutation(self, mutation: Dict[str, Any]) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO mutation_log 
                    (timestamp, operation, entity_id, payload, version_label, owner_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mutation.get("timestamp"),
                        mutation.get("operation"),
                        mutation.get("entity_id"),
                        json.dumps(mutation.get("payload", {})),
                        mutation.get("version_label"),
                        mutation.get("owner_id")
                    )
                )
                conn.commit()
            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to save mutation: {e}")
            finally:
                conn.close()

    def get_entity_history(self, entity_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT timestamp, operation, entity_id, payload, version_label
                    FROM mutation_log 
                    WHERE entity_id = ? 
                    ORDER BY id ASC
                    """,
                    (entity_id,)
                )
                history = []
                for row in cursor.fetchall():
                    history.append({
                        "timestamp": row[0],
                        "operation": row[1],
                        "entity_id": row[2],
                        "payload": json.loads(row[3]) if row[3] else {},
                        "version_label": row[4]
                    })
                return history
            except sqlite3.Error as e:
                raise ProcessingError(f"Failed to get entity history: {e}")
            finally:
                conn.close()

    def assign_version_to_unlabeled_mutations(
        self, version_label: str, owner_id: Optional[str] = None
    ) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.storage_path))
            try:
                cursor = conn.cursor()
                if owner_id is None:
                    cursor.execute(
                        """
                        UPDATE mutation_log
                        SET version_label = ?
                        WHERE version_label IS NULL
                        """,
                        (version_label,),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE mutation_log
                        SET version_label = ?
                        WHERE version_label IS NULL AND owner_id = ?
                        """,
                        (version_label, owner_id),
                    )
                conn.commit()
            except sqlite3.Error as e:
                raise ProcessingError(
                    f"Failed to assign version label to mutations: {e}"
                )
            finally:
                conn.close()


def is_postgres_dsn(value: Any) -> bool:
    """Return True when *value* is a PostgreSQL DSN (``postgresql://`` / ``postgres://``)."""
    return isinstance(value, str) and value.startswith(("postgresql://", "postgres://"))


def redact_dsn(value: Any) -> str:
    """Redact credentials from a DSN/path string for safe display."""
    text = str(value)

    def _mask_url(match: "re.Match[str]") -> str:
        scheme, sep, userinfo = match.group(1), match.group(2), match.group(3)
        if ":" in userinfo:
            user = userinfo.split(":", 1)[0]
            return f"{scheme}:{sep}{user}:***@"
        return f"{scheme}:{sep}***@"

    # Greedy up to the last '@' before the path/query, so an unencoded '@' in
    # the password is masked too; the username may be empty.
    text = re.sub(r"(?i)\b([a-z][a-z0-9+.-]*):(/{1,2})([^/\s]*)@", _mask_url, text)
    # libpq keyword/value DSNs and query parameters (password=...), including
    # single/double-quoted values with backslash escapes.
    text = re.sub(
        r"(?i)(password\s*=\s*)('(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.)*\"|\S+)",
        r"\1***",
        text,
    )
    # Credential fragments echoed by drivers (e.g. host '...@...').
    text = re.sub(r"'[^']*@[^']*'", "'***'", text)
    return text


def _psycopg():
    """Import psycopg lazily so SQLite/in-memory users don't need the driver."""
    try:
        import psycopg
    except ImportError:  # pragma: no cover - optional dependency
        raise ProcessingError(
            "PostgreSQL version storage requires psycopg; install it with "
            "`pip install 'psycopg[binary]'`"
        ) from None
    return psycopg


class PostgresVersionStorage(VersionStorage):
    """
    PostgreSQL-based persistent version storage implementation.

    Selected by passing a ``postgresql://`` / ``postgres://`` DSN as
    ``storage_path``. The target schema must already exist (scope the DSN with
    ``?options=-csearch_path%3D<schema>``); tables are created on first use.
    Requires the optional ``psycopg`` (v3) driver. The connection is opened
    lazily and reused across calls behind a per-instance lock; call ``close()``
    or use the instance as a context manager to release it.
    """

    def __init__(self, dsn: str):
        self.storage_path = str(dsn)
        self.dsn = str(dsn)
        self._lock = threading.RLock()
        self._conn = None
        self.logger = get_logger("postgres_storage")
        self._init_database()

    def _connect(self):
        """Return the shared connection, opening it lazily or after it was closed.

        The caller must hold ``self._lock``.
        """
        conn = self._conn
        if conn is None or getattr(conn, "closed", False):
            conn = _psycopg().connect(self.dsn, autocommit=True)
            self._conn = conn
        return conn

    def _discard_connection(self, conn) -> None:
        """Drop a failed connection so the next operation reconnects."""
        if self._conn is conn:
            self._conn = None
        try:
            if not getattr(conn, "closed", False):
                conn.close()
        except Exception:
            pass

    def close(self) -> None:
        """Close the shared connection; the next operation reconnects lazily."""
        with self._lock:
            conn, self._conn = self._conn, None
        if conn is not None and not getattr(conn, "closed", False):
            conn.close()

    def __enter__(self) -> "PostgresVersionStorage":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.close()
        return False

    def _execute(
        self,
        message: str,
        sql: str,
        params: Any = None,
        *,
        fetch: Optional[str] = None,
    ):
        """Run one statement on the shared connection and wrap errors safely.

        ``fetch`` selects the return value: ``None`` returns the affected row
        count, ``"one"`` the first row (or ``None``) and ``"all"`` all rows.
        Driver errors are re-raised as :class:`ProcessingError` with a redacted
        message and no chained cause, so credentials in a DSN cannot leak into
        formatted tracebacks.
        """
        psycopg = _psycopg()
        with self._lock:
            conn = None
            try:
                conn = self._connect()
                cursor = conn.execute(sql) if params is None else conn.execute(sql, params)
                if fetch == "one":
                    return cursor.fetchone()
                if fetch == "all":
                    return cursor.fetchall()
                return cursor.rowcount
            except psycopg.Error as e:
                if conn is not None:
                    self._discard_connection(conn)
                raise ProcessingError(f"{message}: {redact_dsn(e)}") from None

    def _init_database(self) -> None:
        message = "Failed to initialize PostgreSQL version database"
        self._execute(
            message,
            """
            CREATE TABLE IF NOT EXISTS versions (
                label TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                author TEXT NOT NULL,
                description TEXT NOT NULL,
                checksum TEXT NOT NULL,
                snapshot_data TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
        )
        self._execute(
            message,
            """
            CREATE TABLE IF NOT EXISTS version_tags (
                tag_name TEXT PRIMARY KEY,
                version_label TEXT NOT NULL
            )
            """,
        )
        self._execute(
            message,
            """
            CREATE TABLE IF NOT EXISTS mutation_log (
                id BIGSERIAL PRIMARY KEY,
                timestamp TEXT,
                operation TEXT,
                entity_id TEXT,
                payload TEXT,
                version_label TEXT,
                owner_id TEXT
            )
            """,
        )
        self._execute(
            message,
            "ALTER TABLE mutation_log ADD COLUMN IF NOT EXISTS owner_id TEXT",
        )
        self.logger.debug("Initialized PostgreSQL version database")

    def save(self, snapshot: Dict[str, Any]) -> None:
        """Save snapshot to PostgreSQL database."""
        label = snapshot.get("label")
        if not label:
            raise ValidationError("Snapshot must have a 'label' field")

        rowcount = self._execute(
            "Failed to save version to database",
            """
            INSERT INTO versions
            (label, timestamp, author, description, checksum, snapshot_data, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (label) DO NOTHING
            """,
            (
                label,
                snapshot.get("timestamp", ""),
                snapshot.get("author", ""),
                snapshot.get("description", ""),
                snapshot.get("checksum", ""),
                json.dumps(snapshot),
                datetime.now().isoformat(),
            ),
        )
        if rowcount == 0:
            raise ValidationError(f"Version '{label}' already exists")
        self.logger.debug(f"Saved version '{label}' to PostgreSQL database")

    def get(self, label: str) -> Optional[Dict[str, Any]]:
        """Retrieve snapshot from PostgreSQL database."""
        row = self._execute(
            "Failed to retrieve version from database",
            "SELECT snapshot_data FROM versions WHERE label = %s",
            (label,),
            fetch="one",
        )
        return json.loads(row[0]) if row else None

    def list_all(self) -> List[Dict[str, Any]]:
        """List all snapshots in PostgreSQL database."""
        rows = self._execute(
            "Failed to list versions from database",
            "SELECT snapshot_data FROM versions ORDER BY timestamp DESC",
            fetch="all",
        )

        metadata_list = []
        for row in rows:
            snapshot = json.loads(row[0])
            entities, relationships = _snapshot_collections(snapshot)
            metadata_list.append(
                {
                    "label": snapshot.get("label"),
                    "version_id": snapshot.get("version_id", snapshot.get("label")),
                    "graph_uri": snapshot.get("graph_uri"),
                    "timestamp": snapshot.get("timestamp"),
                    "author": snapshot.get("author"),
                    "description": snapshot.get("description"),
                    "checksum": snapshot.get("checksum"),
                    "entity_count": len(entities),
                    "relationship_count": len(relationships),
                }
            )
        return metadata_list

    def exists(self, label: str) -> bool:
        """Check if version exists in PostgreSQL database."""
        row = self._execute(
            "Failed to check version existence",
            "SELECT 1 FROM versions WHERE label = %s",
            (label,),
            fetch="one",
        )
        return row is not None

    def delete(self, label: str) -> bool:
        """Delete version from PostgreSQL database."""
        rowcount = self._execute(
            "Failed to delete version from database",
            "DELETE FROM versions WHERE label = %s",
            (label,),
        )
        deleted = rowcount > 0
        if deleted:
            self.logger.debug(f"Deleted version '{label}' from PostgreSQL database")
        return deleted

    def save_tag(self, tag_name: str, version_label: str) -> None:
        self._execute(
            "Failed to save tag",
            """
            INSERT INTO version_tags (tag_name, version_label)
            VALUES (%s, %s)
            ON CONFLICT (tag_name)
            DO UPDATE SET version_label = EXCLUDED.version_label
            """,
            (tag_name, version_label),
        )

    def get_tag(self, tag_name: str) -> Optional[str]:
        row = self._execute(
            "Failed to get tag",
            "SELECT version_label FROM version_tags WHERE tag_name = %s",
            (tag_name,),
            fetch="one",
        )
        return row[0] if row else None

    def list_tags(self) -> Dict[str, str]:
        rows = self._execute(
            "Failed to list tags",
            "SELECT tag_name, version_label FROM version_tags",
            fetch="all",
        )
        return {row[0]: row[1] for row in rows}

    def save_mutation(self, mutation: Dict[str, Any]) -> None:
        self._execute(
            "Failed to save mutation",
            """
            INSERT INTO mutation_log
            (timestamp, operation, entity_id, payload, version_label, owner_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                mutation.get("timestamp"),
                mutation.get("operation"),
                mutation.get("entity_id"),
                json.dumps(mutation.get("payload", {})),
                mutation.get("version_label"),
                mutation.get("owner_id"),
            ),
        )

    def get_entity_history(self, entity_id: str) -> List[Dict[str, Any]]:
        rows = self._execute(
            "Failed to get entity history",
            """
            SELECT timestamp, operation, entity_id, payload, version_label
            FROM mutation_log
            WHERE entity_id = %s
            ORDER BY id ASC
            """,
            (entity_id,),
            fetch="all",
        )
        return [
            {
                "timestamp": row[0],
                "operation": row[1],
                "entity_id": row[2],
                "payload": json.loads(row[3]) if row[3] else {},
                "version_label": row[4],
            }
            for row in rows
        ]

    def assign_version_to_unlabeled_mutations(
        self, version_label: str, owner_id: Optional[str] = None
    ) -> None:
        if owner_id is None:
            self._execute(
                "Failed to assign version label to mutations",
                """
                UPDATE mutation_log
                SET version_label = %s
                WHERE version_label IS NULL
                """,
                (version_label,),
            )
        else:
            self._execute(
                "Failed to assign version label to mutations",
                """
                UPDATE mutation_log
                SET version_label = %s
                WHERE version_label IS NULL AND owner_id = %s
                """,
                (version_label, owner_id),
            )


def compute_checksum(data: Dict[str, Any]) -> str:
    """
    Compute SHA-256 checksum for version data.

    Args:
        data: Dictionary containing version data

    Returns:
        SHA-256 checksum as hexadecimal string
    """
    # Create a deterministic JSON representation
    json_str = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(json_str.encode("utf-8")).hexdigest()


def verify_checksum(snapshot: Dict[str, Any]) -> bool:
    """
    Verify the integrity of a snapshot using its checksum.

    Args:
        snapshot: Snapshot dictionary with checksum field

    Returns:
        True if checksum is valid, False otherwise
    """
    stored_checksum = snapshot.get("checksum")
    if not stored_checksum:
        return False

    # Create copy without checksum for verification
    data_copy = snapshot.copy()
    data_copy.pop("checksum", None)

    computed_checksum = compute_checksum(data_copy)
    return stored_checksum == computed_checksum
