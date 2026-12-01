"""Opt-in withdrawal admission for snapshot restoration (issue #2202).

The checked restore must refuse a snapshot that would revive a withdrawn
source version, and it must do that without disturbing the live graph, its
derived indexes or its retraction records.  With the check off, behaviour is
exactly the pre-existing replacement path.

The provenance store is a real ``InMemoryStorage``; the withdrawal records are
invalidated ``source_version`` entries, as documented on
:class:`~semantica.context.withdrawal_check.WithdrawalPolicy`.
"""

import json

import pytest

from semantica.context import (
    ContextGraph,
    RestoreRefusedError,
    RestoreUncertainError,
    SourceVersion,
    WithdrawalPolicy,
    context_graph as context_graph_module,
)
from semantica.explorer.session import GraphSession
from semantica.provenance import InMemoryStorage, ProvenanceEntry
from semantica.utils.exceptions import ValidationError


def provenance_entry(
    entity_id, source, version=None, *, entity_type="entity", invalidated=False
):
    metadata = {} if version is None else {"source_version": version}
    return ProvenanceEntry(
        entity_id=entity_id,
        entity_type=entity_type,
        activity_id="test",
        source_document=source,
        metadata=metadata,
        invalidated=invalidated,
    )


def withdraw(storage, source, version=None):
    label = f"source:{source}" + (f"@{version}" if version is not None else "")
    storage.store(
        provenance_entry(
            label, source, version, entity_type="source_version", invalidated=True
        )
    )


def write_snapshot(path, nodes, edges=()):
    graph = ContextGraph(advanced_analytics=False)
    graph.add_nodes(nodes)
    if edges:
        graph.add_edges(edges)
    graph.save_to_file(path)
    return path


def live_graph():
    graph = ContextGraph(advanced_analytics=False)
    graph.add_node("live", "Document", "live")
    graph.add_node("kept", "Document", "kept")
    graph.add_edge("live", "kept", "related_to")
    return graph


def snapshot_nodes():
    return [
        {"id": "a", "type": "Document", "content": "A"},
        {"id": "b", "type": "Document", "content": "B"},
    ]


def snapshot_edges():
    return [{"source": "a", "target": "b", "type": "related_to"}]


def bind_entities(storage, source, version):
    for entity_id in ("a", "b"):
        storage.store(provenance_entry(entity_id, source, version))


def test_check_off_keeps_the_existing_replacement_behaviour(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")
    withdraw(storage, "docA", "1")

    graph = live_graph()
    graph.load_from_file(path)

    assert set(graph.nodes) == {"a", "b"}
    assert not graph.has_node("live")

    explicit_off = live_graph()
    explicit_off.load_from_file(path, check_withdrawals=False, provenance_store=storage)
    assert set(explicit_off.nodes) == {"a", "b"}


def test_withdrawn_source_version_refuses_before_publication(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")
    withdraw(storage, "docA", "1")

    graph = live_graph()
    graph.retract_node("kept", reason="reviewed")
    graph_id = graph.graph_id
    retractions = dict(graph._retractions)

    with pytest.raises(RestoreRefusedError) as refused:
        graph.load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert refused.value.reason == "withdrawn_source_version"
    assert "docA@1" in str(refused.value)
    assert set(graph.nodes) == {"live", "kept"}
    assert graph.graph_id == graph_id
    assert graph._retractions == retractions
    assert graph.has_node("live")


def test_edge_entity_withdrawal_is_screened_too(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes(), snapshot_edges())
    stored = json.loads(path.read_text(encoding="utf-8"))
    edge_id = stored["edges"][0]["id"]
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")
    storage.store(provenance_entry(edge_id, "docA", "1"))
    withdraw(storage, "docA", "1")

    with pytest.raises(RestoreRefusedError) as refused:
        live_graph().load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert edge_id in refused.value.details["withdrawals"][0]["entity_ids"]


def test_unrelated_source_version_is_admitted(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")
    withdraw(storage, "docA", "2")
    withdraw(storage, "docB", "1")

    graph = live_graph()
    graph.load_from_file(str(path), check_withdrawals=True, provenance_store=storage)

    assert set(graph.nodes) == {"a", "b"}


def test_source_level_withdrawal_covers_every_version(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")
    withdraw(storage, "docA", None)
    # A source-level withdrawal and an exact-version withdrawal of the same
    # source can coexist; refusal detail ordering must not compare None to str.
    withdraw(storage, "docA", "1")

    with pytest.raises(RestoreRefusedError) as refused:
        live_graph().load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert refused.value.reason == "withdrawn_source_version"
    details = refused.value.details["withdrawals"]
    assert {item["version"] for item in details} == {None, "1"}


def test_provenance_change_before_publication_refuses(tmp_path, monkeypatch):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")

    revisions = iter(["revision-one", "revision-two"])
    monkeypatch.setattr(WithdrawalPolicy, "revision", lambda self: next(revisions))

    graph = live_graph()
    with pytest.raises(RestoreRefusedError) as refused:
        graph.load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert refused.value.reason == "provenance_changed"
    assert set(graph.nodes) == {"live", "kept"}


def test_input_change_before_publication_refuses(tmp_path, monkeypatch):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")
    original = path.read_bytes()
    replacement = json.dumps(
        {"nodes": [{"id": "z", "type": "Document"}], "edges": []}
    ).encode("utf-8")
    reads = iter([original, replacement])
    monkeypatch.setattr(
        context_graph_module, "_read_snapshot_bytes", lambda _path: next(reads)
    )

    graph = live_graph()
    with pytest.raises(RestoreRefusedError) as refused:
        graph.load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert refused.value.reason == "input_changed"
    assert set(graph.nodes) == {"live", "kept"}


def test_malformed_snapshot_leaves_the_live_graph_untouched(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text('{"nodes": [', encoding="utf-8")
    storage = InMemoryStorage()

    graph = live_graph()
    with pytest.raises(ValueError):
        graph.load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert set(graph.nodes) == {"live", "kept"}
    assert graph.has_node("live")


def test_successful_restore_matches_the_unchecked_load(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes(), snapshot_edges())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")

    graph = live_graph()
    graph.load_from_file(str(path), check_withdrawals=True, provenance_store=storage)

    reference = ContextGraph(advanced_analytics=False)
    reference.load_from_file(str(path))

    assert set(graph.nodes) == set(reference.nodes)
    assert sorted(
        (edge.source_id, edge.target_id, edge.edge_type) for edge in graph.edges
    ) == sorted(
        (edge.source_id, edge.target_id, edge.edge_type) for edge in reference.edges
    )
    assert dict(graph.node_type_index) == dict(reference.node_type_index)
    assert {node_id: len(edges) for node_id, edges in graph._adjacency.items()} == {
        node_id: len(edges) for node_id, edges in reference._adjacency.items()
    }


def test_publication_failure_is_reported_as_uncertain(tmp_path, monkeypatch):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()

    graph = live_graph()
    original = ContextGraph._replace_from_snapshot_data

    def flaky(self, data):
        if self is graph:
            raise RuntimeError("publication exploded")
        return original(self, data)

    monkeypatch.setattr(ContextGraph, "_replace_from_snapshot_data", flaky)

    with pytest.raises(RestoreUncertainError) as uncertain:
        graph.load_from_file(
            str(path), check_withdrawals=True, provenance_store=storage
        )

    assert uncertain.value.processing_context["state"] == "uncertain"


def test_check_withdrawals_requires_a_store(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())

    with pytest.raises(ValidationError) as invalid:
        live_graph().load_from_file(str(path), check_withdrawals=True)

    assert "provenance_store" in str(invalid.value)


def test_check_withdrawals_is_json_only(tmp_path):
    directory = tmp_path / "graph-md"
    directory.mkdir()
    (directory / "graph.md").write_text("# Graph\n", encoding="utf-8")
    storage = InMemoryStorage()

    with pytest.raises(ValidationError) as invalid:
        live_graph().load_from_file(
            str(directory),
            format="markdown",
            check_withdrawals=True,
            provenance_store=storage,
        )

    assert "JSON" in str(invalid.value)


def test_graph_session_forwards_the_check(tmp_path):
    path = write_snapshot(tmp_path / "graph.json", snapshot_nodes())
    storage = InMemoryStorage()
    bind_entities(storage, "docA", "1")

    session = GraphSession.from_file(
        str(path), check_withdrawals=True, provenance_store=storage
    )
    assert session.graph.has_node("a")

    withdrawn = InMemoryStorage()
    bind_entities(withdrawn, "docA", "1")
    withdraw(withdrawn, "docA", "1")
    with pytest.raises(RestoreRefusedError):
        GraphSession.from_file(
            str(path), check_withdrawals=True, provenance_store=withdrawn
        )

    default_session = GraphSession.from_file(str(path))
    assert default_session.graph.has_node("a")


def test_withdrawal_policy_revision_tracks_store_changes():
    storage = InMemoryStorage()
    policy = WithdrawalPolicy(storage)
    before = policy.revision()

    storage.store(provenance_entry("a", "docA", "1"))
    after_insert = policy.revision()
    assert after_insert != before

    withdraw(storage, "docA", "1")
    assert policy.revision() != after_insert


def test_withdrawal_policy_rejects_an_invalid_store():
    with pytest.raises(ValidationError):
        WithdrawalPolicy(object())


def test_withdrawal_policy_rejects_a_non_string_version():
    storage = InMemoryStorage()
    storage.store(
        provenance_entry(
            "a", "docA", None, entity_type="source_version", invalidated=True
        )
    )
    storage.store(
        ProvenanceEntry(
            entity_id="source:docA@1",
            entity_type="source_version",
            activity_id="test",
            source_document="docA",
            metadata={"version": 1},
            invalidated=True,
        )
    )

    with pytest.raises(ValidationError):
        WithdrawalPolicy(storage).withdrawn_source_versions()


def test_source_version_string_rendering():
    assert str(SourceVersion("docA", "1")) == "docA@1"
    assert str(SourceVersion("docA")) == "docA"
