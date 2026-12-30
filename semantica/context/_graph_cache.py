"""Session-local caching of a persisted ContextGraph's file revision."""

from __future__ import annotations

import hashlib
import os
import stat
import time
from typing import Any, NamedTuple, Optional

# Coarser than filesystem timestamp ticks, so a newer write must change mtime.
_RACY_WINDOW_NS = 2_000_000_000


class _FileRevision(NamedTuple):
    device: int
    inode: int
    size: int
    modified_ns: int
    changed_ns: int
    directory_modified_ns: int
    directory_changed_ns: int


class _PersistedGraphCache:
    """Publish a replacement graph only after a complete, stable native load.

    File metadata detects native atomic replacements without reading or
    hashing the whole graph on every query. The containing directory's
    timestamps are part of the revision too, because deleting and recreating a
    file with the same size within one timestamp tick can reuse the inode and
    leave every field of the file's own stat unchanged (#2341). A revision
    recorded within one tick of its mtime is also confirmed by content, since
    the directory's timestamps can repeat in that tick as well. It is not a
    multi-writer lock or an admission policy for externally restored
    historical files.
    """

    def __init__(self) -> None:
        self.graph: Optional[Any] = None
        self.path: Optional[str] = None
        self.revision: Optional[_FileRevision] = None
        self._recorded_ns = 0
        self._digest: Optional[bytes] = None
        self._reload_required = False

    @staticmethod
    def _revision(path: str) -> Optional[_FileRevision]:
        try:
            source = os.stat(path)
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(source.st_mode):
            raise OSError("The configured graph source is not a regular file.")
        directory = os.stat(os.path.dirname(os.path.abspath(path)) or os.curdir)
        return _FileRevision(
            source.st_dev,
            source.st_ino,
            source.st_size,
            source.st_mtime_ns,
            source.st_ctime_ns,
            directory.st_mtime_ns,
            directory.st_ctime_ns,
        )

    @staticmethod
    def _content_digest(path: str) -> Optional[bytes]:
        try:
            with open(path, "rb") as source:
                return hashlib.file_digest(source, "sha256").digest()
        except FileNotFoundError:
            return None

    def _is_racy(self, now: int) -> bool:
        revision = self.revision
        return (
            revision is not None
            and now - max(revision.modified_ns, revision.changed_ns) < _RACY_WINDOW_NS
        )

    def _is_current(self, path: str, revision: Optional[_FileRevision]) -> bool:
        """Compare metadata, confirming a racily recorded revision by content."""
        if revision != self.revision:
            return False
        if not self._is_racy(self._recorded_ns):
            return True
        now = time.time_ns()
        digest = self._content_digest(path)
        if self._digest is None:
            # A revision written by save_graph is trusted until first checked.
            self._digest = digest
        elif digest != self._digest:
            return False
        if not self._is_racy(now):
            self._recorded_ns = now
        return True

    def get_graph(self, graph: Optional[Any], path: str) -> Any:
        """Return the cached graph or load its changed configured source."""
        if graph is not self.graph:
            # Preserve the entry points' explicit reset/injected-graph behavior.
            self.graph = graph
            self.path = None
            self.revision = None
            self._reload_required = False

        now = time.time_ns()
        revision = self._revision(path) if path else None
        if (
            graph is not None
            and self.path == path
            and not self._reload_required
            and self._is_current(path, revision)
        ):
            return graph
        if graph is not None and self.path is None and not path:
            self.path = path
            return graph

        populated = (
            self.path == path and self.revision is not None and self.revision.size > 0
        )
        if path and populated and (revision is None or revision.size == 0):
            raise ValueError(
                "A populated graph source is missing or empty; "
                "repair it before retrying."
            )

        from .context_graph import ContextGraph

        candidate = ContextGraph(advanced_analytics=True)
        # Hashed before loading, so a racing write can only force a reload.
        digest = self._content_digest(path) if revision is not None else None
        if path:
            if revision is not None and revision.size > 0:
                candidate.load_from_file(path)
            if self._revision(path) != revision:
                raise ValueError(
                    "The graph source changed while loading; retry after it is stable."
                )

        self.graph = candidate
        self.path = path
        self.revision = revision
        self._recorded_ns = now
        self._digest = digest
        self._reload_required = False
        return candidate

    def save_graph(self, graph: Any, path: str) -> None:
        """Refuse a newer source and reload from disk after any save failure."""
        try:
            if (
                graph is not self.graph
                or path != self.path
                or self._reload_required
                or self._revision(path) != self.revision
            ):
                raise ValueError(
                    "The graph source changed before saving; retry after reloading it."
                )
            graph.save_to_file(path)
            self._recorded_ns = time.time_ns()
            self._digest = None
            self.revision = self._revision(path)
        except Exception:
            self._reload_required = True
            raise
