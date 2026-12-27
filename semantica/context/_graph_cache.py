"""Session-local caching of a persisted ContextGraph's file revision."""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import threading
from typing import Any, Iterator, NamedTuple, Optional

if os.name == "posix":
    import fcntl
else:  # pragma: no cover - exercised via unit mock on non-Windows hosts
    import msvcrt

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCK_DEPTH = threading.local()


def _thread_lock_for(lock_path: str) -> threading.RLock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(lock_path)
        if lock is None:
            lock = threading.RLock()
            _THREAD_LOCKS[lock_path] = lock
        return lock


def _acquire_os_lock(fd: int) -> None:
    if os.name == "posix":
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    if os.fstat(fd).st_size == 0:
        os.write(fd, b"\0")
    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(  # type: ignore[attr-defined]
                fd, msvcrt.LK_LOCK, 1  # type: ignore[attr-defined]
            )
            return
        except OSError as exc:
            if exc.errno != errno.EDEADLK:
                raise


def _release_os_lock(fd: int) -> None:
    if os.name == "posix":
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    os.lseek(fd, 0, os.SEEK_SET)
    msvcrt.locking(  # type: ignore[attr-defined]
        fd, msvcrt.LK_UNLCK, 1  # type: ignore[attr-defined]
    )


@contextlib.contextmanager
def graph_file_lock(path: str) -> Iterator[None]:
    """Acquire an exclusive, re-entrant lock on a sibling file for ``path``.

    The lock lives at ``<abspath(path)>.lock`` because atomic saves replace
    ``path`` itself. It serializes both threads within one process and separate
    OS processes, and is never unlinked on release so concurrent waiters share
    the same inode.

    Args:
        path: Graph file path whose sibling ``.lock`` file should be locked.
            An empty string is a no-op.

    Yields:
        Control while the exclusive lock is held (or immediately for an empty
        path).
    """
    if not path:
        yield
        return

    lock_path = f"{os.path.abspath(path)}.lock"
    parent = os.path.dirname(lock_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    counts: Optional[dict[str, int]] = getattr(_THREAD_LOCK_DEPTH, "counts", None)
    if counts is None:
        counts = {}
        _THREAD_LOCK_DEPTH.counts = counts

    thread_lock = _thread_lock_for(lock_path)
    with thread_lock:
        depth = counts.get(lock_path, 0)
        if depth > 0:
            counts[lock_path] = depth + 1
            try:
                yield
            finally:
                counts[lock_path] = depth
            return

        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        acquired = False
        try:
            _acquire_os_lock(fd)
            acquired = True
            counts[lock_path] = 1
            yield
        finally:
            counts.pop(lock_path, None)
            try:
                if acquired:
                    _release_os_lock(fd)
            finally:
                os.close(fd)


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
    leave every field of the file's own stat unchanged (#2341).
    """

    def __init__(self) -> None:
        self.graph: Optional[Any] = None
        self.path: Optional[str] = None
        self.revision: Optional[_FileRevision] = None
        self._reload_required = False

    @staticmethod
    def _revision_from_stat(source: os.stat_result, path: str) -> _FileRevision:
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

    @classmethod
    def _revision(cls, path: str) -> Optional[_FileRevision]:
        try:
            source = os.stat(path)
        except FileNotFoundError:
            return None
        return cls._revision_from_stat(source, path)

    def get_graph(self, graph: Optional[Any], path: str) -> Any:
        """Return the cached graph or load its changed configured source."""
        if graph is not self.graph:
            # Preserve the entry points' explicit reset/injected-graph behavior.
            self.graph = graph
            self.path = None
            self.revision = None
            self._reload_required = False

        revision = self._revision(path) if path else None
        if (
            graph is not None
            and self.path == path
            and self.revision == revision
            and not self._reload_required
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
        if path:
            if revision is not None and revision.size > 0:
                candidate.load_from_file(path)
            if self._revision(path) != revision:
                raise ValueError(
                    "The graph source changed while loading; "
                    "retry after it is stable."
                )

        self.graph = candidate
        self.path = path
        self.revision = revision
        self._reload_required = False
        return candidate

    def save_graph(self, graph: Any, path: str) -> None:
        """Refuse a newer source and reload from disk after any save failure."""
        try:
            with graph_file_lock(path):
                if (
                    graph is not self.graph
                    or path != self.path
                    or self._reload_required
                    or self._revision(path) != self.revision
                ):
                    raise ValueError(
                        "The graph source changed before saving; "
                        "retry after reloading it."
                    )
                assert graph is not None
                try:
                    graph._last_saved_stat = None
                except Exception:
                    pass
                graph.save_to_file(path)
                saved = getattr(graph, "_last_saved_stat", None)
                if (
                    isinstance(saved, tuple)
                    and len(saved) == 2
                    and saved[0] == os.path.abspath(path)
                    and isinstance(saved[1], os.stat_result)
                ):
                    self.revision = self._revision_from_stat(saved[1], path)
                else:
                    self._reload_required = True
        except Exception:
            self._reload_required = True
            raise
