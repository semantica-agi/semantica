"""Round-trip tests for Explorer annotations across export/import (#2408).

Annotations created via ``POST /api/annotations`` lived only in the
session's in-memory dict: a restart lost them, ``POST /api/export`` never
carried them, and ``POST /api/import`` ignored an ``annotations`` key. The
JSON export now includes them and the JSON import restores them; the other
export formats are unchanged.
"""

import json
import threading

import pytest

from semantica.context.context_graph import ContextGraph

# fastapi ships in the optional `explorer` extra; skip rather than fail
# collection when it is absent (same guard as test_import_replace.py).
pytest.importorskip("fastapi")

from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402

from starlette.testclient import TestClient  # noqa: E402


def _fresh_session():
    """A session over the small graph the tests annotate."""
    graph = ContextGraph(advanced_analytics=False)
    sess = GraphSession(graph)
    sess.add_nodes_and_edges(
        [
            {"id": "A", "type": "entity", "properties": {"content": "apple"}},
            {"id": "K", "type": "entity", "properties": {"content": "kiwi"}},
        ],
        [],
    )
    return sess


@pytest.fixture()
def session():
    return _fresh_session()


@pytest.fixture()
def client(session):
    with TestClient(create_app(session=session)) as test_client:
        yield test_client


def _create_annotation(client, node_id, content, tags=None):
    response = client.post(
        "/api/annotations",
        json={"node_id": node_id, "content": content, "tags": tags or []},
    )
    assert response.status_code == 201
    return response.json()


def _export_json(client, **body):
    response = client.post("/api/export", json={"format": "json", **body})
    assert response.status_code == 200
    return response.json()


def _import_json(client, payload, *, mode=None):
    params = {"mode": mode} if mode is not None else None
    return client.post(
        "/api/import",
        params=params,
        files={"file": ("graph.json", json.dumps(payload), "application/json")},
    )


class TestExportCarriesAnnotations:
    def test_json_export_includes_session_annotations(self, client, session):
        created = _create_annotation(client, "A", "about A", ["fav"])

        annotations = _export_json(client)["annotations"]

        assert len(annotations) == 1
        assert annotations[0]["annotation_id"] == created["annotation_id"]
        assert annotations[0]["node_id"] == "A"
        assert annotations[0]["content"] == "about A"
        assert annotations[0]["tags"] == ["fav"]
        assert annotations[0]["visibility"] == "public"
        assert annotations[0]["created_at"]

    def test_export_node_subset_filters_annotations(self, client):
        _create_annotation(client, "A", "about A")
        _create_annotation(client, "K", "about K")

        payload = _export_json(client, node_ids=["K"])

        assert [a["node_id"] for a in payload["annotations"]] == ["K"]
        # Entities follow the same subset.
        assert [e["id"] for e in payload["entities"]] == ["K"]

    def test_other_export_formats_are_unchanged(self, client):
        _create_annotation(client, "A", "about A")

        response = client.post("/api/export", json={"format": "csv"})

        assert response.status_code == 200
        assert "about A" not in response.text


class TestImportRestoresAnnotations:
    def test_export_then_import_survives_a_restart(self, client, session):
        created = _create_annotation(client, "A", "about A", ["fav"])
        exported = _export_json(client)

        # What the server looks like after a restart from the same graph
        # file: the annotations are gone.
        restarted = _fresh_session()
        with TestClient(create_app(session=restarted)) as restarted_client:
            response = _import_json(restarted_client, exported, mode="replace")
            assert response.status_code == 200
            restored = restarted_client.get("/api/annotations").json()

        assert len(restored) == 1
        assert restored[0]["annotation_id"] == created["annotation_id"]
        assert restored[0]["node_id"] == "A"
        assert restored[0]["content"] == "about A"
        assert restored[0]["tags"] == ["fav"]

    def test_round_trip_is_stable(self, client, session):
        _create_annotation(client, "A", "about A")
        exported = _export_json(client)

        restarted = _fresh_session()
        with TestClient(create_app(session=restarted)) as restarted_client:
            _import_json(restarted_client, exported, mode="replace")
            again = _export_json(restarted_client)

        # Ids and timestamps are preserved, so exporting the restored state
        # yields the same annotations.
        assert again["annotations"] == exported["annotations"]

    def test_add_mode_merges_with_existing_annotations(self, client, session):
        session.add_annotation({"node_id": "K", "content": "kept"})

        response = _import_json(
            client,
            {
                "nodes": [{"id": "B", "type": "entity", "text": "banana"}],
                "annotations": [
                    {"node_id": "B", "content": "about B", "tags": ["new"]}
                ],
            },
        )

        assert response.status_code == 200
        assert "annotations restored: 1, skipped: 0" in response.json()["message"]
        contents = {a["content"] for a in client.get("/api/annotations").json()}
        assert contents == {"kept", "about B"}

    def test_replace_keeps_annotations_on_surviving_nodes(self, client, session):
        # The pinned replace behaviour (#1817): annotations follow their
        # nodes. Restoring the file's annotations is additive on top.
        on_a = session.add_annotation({"node_id": "A", "content": "about A"})
        on_k = session.add_annotation({"node_id": "K", "content": "about K"})

        response = _import_json(
            client,
            {
                "nodes": [{"id": "K", "type": "entity", "text": "kiwi"}],
                "edges": [],
                "annotations": [{"node_id": "K", "content": "from file"}],
            },
            mode="replace",
        )

        assert response.status_code == 200
        assert response.json()["annotations_removed"] == 1  # the one on A
        assert session.get_annotation(on_a) is None
        assert session.get_annotation(on_k) is not None
        contents = {
            a["content"] for a in client.get("/api/annotations").json()
        }
        assert contents == {"about K", "from file"}

    def test_reimporting_an_exported_file_is_idempotent(self, client):
        _create_annotation(client, "A", "about A")
        exported = _export_json(client)

        restarted = _fresh_session()
        with TestClient(create_app(session=restarted)) as restarted_client:
            _import_json(restarted_client, exported, mode="replace")
            _import_json(restarted_client, exported, mode="replace")
            annotations = restarted_client.get("/api/annotations").json()

        # Exported entries carry their annotation_id, so re-importing the
        # same file overwrites rather than duplicates.
        assert len(annotations) == 1
        assert annotations[0]["annotation_id"] == (
            exported["annotations"][0]["annotation_id"]
        )

    def test_entries_without_ids_get_new_ids_like_post(self, client):
        payload = {
            "nodes": [{"id": "A", "type": "entity", "text": "apple"}],
            "annotations": [{"node_id": "A", "content": "about A"}],
        }

        _import_json(client, payload)
        _import_json(client, payload)

        annotations = client.get("/api/annotations").json()
        assert len(annotations) == 2
        assert len({a["annotation_id"] for a in annotations}) == 2

    def test_json_without_annotations_key_is_unchanged(self, client, session):
        """Backward compatibility: a JSON file with no ``annotations`` key
        imports exactly as before and leaves existing annotations alone."""
        existing = session.add_annotation({"node_id": "K", "content": "kept"})

        response = _import_json(
            client,
            {"nodes": [{"id": "B", "type": "entity", "text": "banana"}]},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["message"] == "Import successful"
        assert "B" in session.graph.nodes
        assert [a["content"] for a in client.get("/api/annotations").json()] == ["kept"]
        assert session.get_annotation(existing) is not None

    def test_malformed_entries_are_skipped_and_counted(self, client, session):
        session.add_annotation({"node_id": "A", "content": "existing"})

        response = _import_json(
            client,
            {
                "nodes": [{"id": "A", "type": "entity", "text": "apple"}],
                "annotations": [
                    {"node_id": "A", "content": "good"},
                    {"node_id": "GHOST", "content": "no such node"},
                    {"content": "no node id"},
                    "not an object",
                    {"node_id": "A"},  # no content
                ],
            },
        )

        assert response.status_code == 200
        assert "annotations restored: 1, skipped: 4" in response.json()["message"]
        contents = [a["content"] for a in client.get("/api/annotations").json()]
        assert contents == ["existing", "good"]

    def test_annotations_key_must_be_a_list(self, client, session):
        response = _import_json(
            client,
            {
                "nodes": [{"id": "B", "type": "entity", "text": "banana"}],
                "annotations": {"oops": 1},
            },
        )

        assert response.status_code == 422
        # The structural rejection happens before the graph is touched.
        assert "B" not in session.graph.nodes
        assert client.get("/api/annotations").json() == []

    def test_explicit_null_annotations_key_is_rejected(self, client, session):
        """``"annotations": null`` is a supplied value, not an absent key.

        ``dict.get()`` cannot tell the two apart, so presence is tracked
        with ``in``: a file that supplies the key must supply a list.
        """
        response = _import_json(
            client,
            {
                "nodes": [{"id": "B", "type": "entity", "text": "banana"}],
                "annotations": None,
            },
        )

        assert response.status_code == 422
        assert "B" not in session.graph.nodes

    def test_non_string_tags_are_dropped_not_stored(self, client):
        """A malformed tag must not break the annotations listing.

        ``AnnotationResponse`` requires every tag to be a string, so storing
        ``tags: [{}]`` would fail response construction for *every*
        annotation. The import repairs the field instead: non-string
        elements are dropped, the annotation itself stays valid.
        """
        payload = {
            "nodes": [{"id": "A", "type": "entity", "text": "apple"}],
            "annotations": [
                {
                    "node_id": "A",
                    "content": "tagged",
                    "tags": ["ok", {}, None, 3, "also ok"],
                },
            ],
        }

        response = _import_json(client, payload)

        assert response.status_code == 200
        assert "annotations restored: 1, skipped: 0" in response.json()["message"]
        annotations = client.get("/api/annotations").json()
        assert annotations[0]["tags"] == ["ok", "also ok"]

    def test_imported_id_on_another_node_gets_a_fresh_id(self, client, session):
        """Reusing an existing annotation id must not move that annotation.

        A colliding id belongs to a different node's annotation, so the
        import takes a fresh id instead of silently relocating the original.
        Re-imports of the *same* annotation (same id, same node) still
        overwrite, which is what makes export/import idempotent.
        """
        on_a = session.add_annotation({"node_id": "A", "content": "about A"})
        payload = {
            "nodes": [{"id": "B", "type": "entity", "text": "banana"}],
            "annotations": [
                {"annotation_id": on_a, "node_id": "B", "content": "stolen id"},
            ],
        }

        response = _import_json(client, payload)

        assert response.status_code == 200
        assert "annotations restored: 1, skipped: 0" in response.json()["message"]
        kept = session.get_annotation(on_a)
        assert kept is not None and kept["node_id"] == "A"
        stolen = session.get_annotations("B")
        assert len(stolen) == 1
        assert stolen[0]["annotation_id"] != on_a
        assert stolen[0]["content"] == "stolen id"


class TestJsonSnapshotUnit:
    def test_snapshot_locks_across_both_reads(self, session):
        """The lock must be held from the graph read through the annotation read.

        ``build_json_snapshot`` takes ``self._lock`` once and calls the two
        reads inside it, so no concurrent mutation can interleave. The old
        code called ``build_graph_dict`` and ``get_annotations`` separately,
        each locking per read -- a mutation between the two reads could
        capture an annotation whose node is not in the graph snapshot, and
        the import would then skip that annotation as dangling.
        """
        session.add_annotation({"node_id": "A", "content": "about A"})

        locked_during_graph_read = []
        locked_during_annotation_read = []
        real_build_graph_dict = session.build_graph_dict
        real_get_annotations = session.get_annotations

        def probe_build_graph_dict(node_ids=None):
            locked_during_graph_read.append(session._lock._is_owned())
            return real_build_graph_dict(node_ids)

        def probe_get_annotations(node_id=None):
            locked_during_annotation_read.append(session._lock._is_owned())
            return real_get_annotations(node_id)

        session.build_graph_dict = probe_build_graph_dict
        session.get_annotations = probe_get_annotations
        try:
            session.build_json_snapshot()
        finally:
            session.build_graph_dict = real_build_graph_dict
            session.get_annotations = real_get_annotations

        # Both reads happen while the snapshot lock is already held.
        assert locked_during_graph_read == [True]
        assert locked_during_annotation_read == [True]

    def test_concurrent_mutation_is_serialized_by_the_snapshot_lock(self, session):
        """A concurrent add+annotate cannot interleave with the snapshot.

        The old export called ``build_graph_dict`` and ``get_annotations``
        separately, each locking per read, so a second request that added a
        node and annotated it between the two reads could land an
        annotation in the export without its node -- which the import would
        then skip as dangling. ``build_json_snapshot`` holds one lock across
        both reads, so the second request waits for the snapshot.

        The mutator is synchronised to attempt its add+annotate exactly
        while the snapshot holds the lock, so the interleaving is forced
        rather than left to chance.
        """
        session.add_annotation({"node_id": "A", "content": "about A"})

        snapshot_has_graph = threading.Event()
        mutation_done = threading.Event()
        real_build_graph_dict = session.build_graph_dict

        def build_graph_dict_then_yield(node_ids=None):
            graph_dict = real_build_graph_dict(node_ids)
            # The snapshot has captured the graph and still holds the lock;
            # let the mutator attempt its add+annotate now.
            snapshot_has_graph.set()
            return graph_dict

        def mutator():
            # Wait until the snapshot is mid-read, then try to mutate. The
            # session lock is held by the snapshot, so this blocks until
            # the snapshot finishes.
            snapshot_has_graph.wait(timeout=5)
            session.add_nodes_and_edges(
                [{"id": "B", "type": "entity", "properties": {"content": "banana"}}],
                [],
            )
            session.add_annotation({"node_id": "B", "content": "about B"})
            mutation_done.set()

        session.build_graph_dict = build_graph_dict_then_yield
        mutator_thread = threading.Thread(target=mutator)
        try:
            mutator_thread.start()
            payload = session.build_json_snapshot()
            mutator_thread.join(timeout=5)
        finally:
            session.build_graph_dict = real_build_graph_dict

        # The mutator was blocked while the snapshot ran, so the snapshot
        # carries no dangling annotation: every annotated node is present.
        annotated = {a["node_id"] for a in payload["annotations"]}
        nodes = {e["id"] for e in payload["entities"]}
        assert annotated <= nodes
        # The mutator completed only after the snapshot released the lock.
        assert mutation_done.is_set()

    def test_snapshot_subset_filters_annotations(self, session):
        session.add_annotation({"node_id": "A", "content": "about A"})
        session.add_annotation({"node_id": "K", "content": "about K"})

        payload = session.build_json_snapshot(node_ids=["K"])

        assert [e["id"] for e in payload["entities"]] == ["K"]
        assert [a["node_id"] for a in payload["annotations"]] == ["K"]


class TestRestoreAnnotationsUnit:
    def test_missing_fields_get_defaults(self, session):
        counts = session.restore_annotations(
            [{"node_id": "A", "content": "bare"}]
        )

        assert counts == {"restored": 1, "skipped": 0}
        ann = session.get_annotations("A")[0]
        assert ann["annotation_id"]
        assert ann["created_at"]
        assert ann["tags"] == []
        assert ann["visibility"] == "public"

    def test_existing_ids_and_timestamps_are_kept(self, session):
        counts = session.restore_annotations(
            [
                {
                    "annotation_id": "fixed-id",
                    "node_id": "A",
                    "content": "about A",
                    "created_at": "2024-01-30T12:00:00+00:00",
                }
            ]
        )

        assert counts == {"restored": 1, "skipped": 0}
        ann = session.get_annotation("fixed-id")
        assert ann is not None
        assert ann["created_at"] == "2024-01-30T12:00:00+00:00"