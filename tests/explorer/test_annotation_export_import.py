"""Round-trip tests for Explorer annotations across export/import (#2408).

Annotations created via ``POST /api/annotations`` lived only in the
session's in-memory dict: a restart lost them, ``POST /api/export`` never
carried them, and ``POST /api/import`` ignored an ``annotations`` key. The
JSON export now includes them and the JSON import restores them; the other
export formats are unchanged.
"""

import json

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