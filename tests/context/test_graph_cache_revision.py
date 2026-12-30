"""Revision checks for the persisted graph source cache.

Deleting and recreating a source with the same size inside one timestamp tick
can reuse the inode and leave the file's own stat unchanged (#2341), so the
containing directory's timestamps are part of the revision. The check must stay
stat only: a cache hit that reads the whole graph defeats the cache.
"""

import builtins
import os
from unittest.mock import patch

from semantica.context._graph_cache import _PersistedGraphCache


def test_revision_does_not_read_the_file(tmp_path):
    path = tmp_path / "graph.json"
    path.write_text('{"entities": [], "relationships": []}', encoding="utf-8")

    with patch.object(builtins, "open", side_effect=AssertionError("read")) as opened:
        revision = _PersistedGraphCache._revision(str(path))

    assert revision is not None
    assert revision.size == path.stat().st_size
    opened.assert_not_called()


def test_recreated_source_changes_the_revision(tmp_path):
    path = tmp_path / "graph.json"
    path.write_text('{"entities": [], "relationships": []}', encoding="utf-8")
    before = _PersistedGraphCache._revision(str(path))

    original = path.stat()
    path.unlink()
    path.write_text('{"entities": [], "relationships": []}', encoding="utf-8")
    os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))

    after = _PersistedGraphCache._revision(str(path))

    assert after.size == before.size
    assert after != before


def test_revision_is_none_when_the_source_is_gone(tmp_path):
    assert _PersistedGraphCache._revision(str(tmp_path / "missing.json")) is None


def test_revision_refuses_a_non_regular_source(tmp_path):
    directory = tmp_path / "graph.json"
    directory.mkdir()

    try:
        _PersistedGraphCache._revision(str(directory))
    except OSError as error:
        assert "not a regular file" in str(error)
    else:
        raise AssertionError("a directory passed the regular file check")
