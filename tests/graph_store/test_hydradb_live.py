"""Live HydraDB checks. Skipped unless HYDRADB_URI is set.

The token defaults to the local-development token from USING-HYDRADB.md
when HYDRADB_TOKEN is unset. Nothing in this file runs in the offline CI
command unless that variable is exported.
"""

import os
import uuid

import pytest

from semantica.graph_store.graph_store import GraphStore
from semantica.graph_store.hydradb_store import HydraDBStore

pytestmark = pytest.mark.skipif(
    not os.getenv("HYDRADB_URI"),
    reason="HYDRADB_URI is not set; live HydraDB tests are skipped",
)

_TOKEN = os.getenv("HYDRADB_TOKEN") or "local-development-token-32-bytes"
_GRAPH = os.getenv("HYDRADB_GRAPH") or "default"


@pytest.fixture(scope="module")
def store():
    backend = HydraDBStore(
        uri=os.environ["HYDRADB_URI"],
        token=_TOKEN,
        graph=_GRAPH,
    )
    assert backend.connect() is True
    yield backend
    backend.close()


def _suffix():
    return uuid.uuid4().hex[:10]


def _delete_nodes(store, node_ids):
    for node_id in node_ids:
        store.delete_node(node_id, detach=True)


def test_node_crud_and_json_properties(store):
    suffix = _suffix()
    created = store.create_node(
        ["Person", "Employee"],
        {
            "id": f"ada-{suffix}",
            "name": "Ada",
            "score": 1.5,
            "active": True,
            "tags": ["math", "engines"],
            "meta": {"city": "London"},
        },
    )
    try:
        assert isinstance(created["id"], int)
        fetched = store.get_node(created["id"])
        assert fetched["labels"] == ["Person", "Employee"]
        assert fetched["properties"]["name"] == "Ada"
        assert fetched["properties"]["tags"] == ["math", "engines"]
        assert fetched["properties"]["meta"] == {"city": "London"}
        assert fetched["properties"]["id"] == f"ada-{suffix}"

        matched = store.get_nodes(
            labels=["Person"], properties={"name": "Ada", "id": f"ada-{suffix}"}
        )
        assert any(node["id"] == created["id"] for node in matched)

        updated = store.update_node(created["id"], {"name": "Ada Lovelace"}, merge=True)
        assert updated["properties"]["name"] == "Ada Lovelace"
        assert updated["properties"]["active"] is True

        replaced = store.update_node(
            created["id"], {"id": f"ada-{suffix}", "name": "Countess"}, merge=False
        )
        assert replaced["properties"]["name"] == "Countess"
        assert "active" not in replaced["properties"]
        assert "tags" not in replaced["properties"]
    finally:
        _delete_nodes(store, [created["id"]])
        assert store.get_node(created["id"]) is None


def test_create_nodes_over_batch_limit(store):
    suffix = _suffix()
    count = 1025
    nodes = [
        {
            "labels": ["BatchPerson"],
            "properties": {"id": f"batch-{suffix}-{i}", "name": f"n{i}"},
        }
        for i in range(count)
    ]
    before = store.get_stats()
    created = store.create_nodes(nodes)
    try:
        assert len(created) == count
        assert len({node["id"] for node in created}) == count
        first = store.get_node(created[0]["id"])
        last = store.get_node(created[-1]["id"])
        assert first["properties"]["name"] == "n0"
        assert last["properties"]["name"] == f"n{count - 1}"
        after = store.get_stats()
        assert after["node_count"] - before["node_count"] == count
    finally:
        _delete_nodes(store, [node["id"] for node in created])


def test_relationships_both_directions_and_repeat_create(store):
    suffix = _suffix()
    rel_type = "R" + suffix
    a = store.create_node(["Person"], {"id": f"a-{suffix}", "name": "A"})
    b = store.create_node(["Person"], {"id": f"b-{suffix}", "name": "B"})
    c = store.create_node(["Person"], {"id": f"c-{suffix}", "name": "C"})
    try:
        out_rel = store.create_relationship(a["id"], b["id"], rel_type, {"since": 2020})
        again = store.create_relationship(a["id"], b["id"], rel_type, {"since": 2021})
        in_rel = store.create_relationship(c["id"], a["id"], rel_type, {})
        assert out_rel["id"] != again["id"]
        assert out_rel["id"].startswith(rel_type + ":")

        outgoing = store.get_relationships(
            node_id=a["id"], rel_type=rel_type, direction="out"
        )
        assert len(outgoing) == 2
        assert {rel["end_node_id"] for rel in outgoing} == {b["id"]}

        both = store.get_relationships(
            node_id=a["id"], rel_type=rel_type, direction="both"
        )
        assert {rel["id"] for rel in both} == {
            out_rel["id"],
            again["id"],
            in_rel["id"],
        }

        untyped = store.get_relationships(node_id=a["id"], direction="both")
        assert {rel["id"] for rel in both} <= {rel["id"] for rel in untyped}

        assert store.delete_relationship(out_rel["id"]) is True
        remaining = store.get_relationships(
            node_id=a["id"], rel_type=rel_type, direction="out"
        )
        assert out_rel["id"] not in {rel["id"] for rel in remaining}
        assert again["id"] in {rel["id"] for rel in remaining}
    finally:
        _delete_nodes(store, [a["id"], b["id"], c["id"]])


def test_neighbors_and_shortest_path(store):
    suffix = _suffix()
    rel_type = "P" + suffix
    a = store.create_node(["Person"], {"id": f"pa-{suffix}", "name": "A"})
    b = store.create_node(["Person"], {"id": f"pb-{suffix}", "name": "B"})
    c = store.create_node(["Person"], {"id": f"pc-{suffix}", "name": "C"})
    try:
        store.create_relationship(a["id"], b["id"], rel_type, {})
        store.create_relationship(b["id"], c["id"], rel_type, {})
        depth_one = store.get_neighbors(a["id"], rel_type=rel_type, depth=1)
        depth_two = store.get_neighbors(a["id"], rel_type=rel_type, depth=2)
        assert {node["id"] for node in depth_one} == {b["id"]}
        assert {node["id"] for node in depth_two} == {b["id"], c["id"]}

        path = store.shortest_path(a["id"], c["id"], rel_type=rel_type, max_depth=4)
        assert path is not None
        assert path["found"] is True
        assert path["length"] == 2
        assert path["start_node"]["id"] == a["id"]
        assert path["end_node"]["id"] == c["id"]
        assert path["nodes"][0]["id"] == a["id"]
        assert path["nodes"][-1]["id"] == c["id"]
    finally:
        _delete_nodes(store, [a["id"], b["id"], c["id"]])


def test_execute_query_round_trip(store):
    suffix = _suffix()
    node = store.create_node(["Person"], {"id": f"q-{suffix}", "name": "Query"})
    try:
        result = store.execute_query(
            "MATCH (n {id: $id}) RETURN n.name AS name",
            {"id": node["id"]},
        )
        assert result["success"] is True
        assert result["records"] == [{"name": "Query"}]
    finally:
        _delete_nodes(store, [node["id"]])


def test_graphbuilder_persists_a_hand_built_graph(store):
    from semantica.kg.graph_builder import GraphBuilder

    suffix = _suffix()
    ada = f"ada-{suffix}"
    engine = f"engine-{suffix}"
    facade = GraphStore(
        backend="hydradb",
        uri=os.environ["HYDRADB_URI"],
        token=_TOKEN,
        graph=_GRAPH,
    )
    facade.connect()
    created_ids = []
    try:
        graph = GraphBuilder(graph_store=facade, resolve_conflicts=False).build(
            {
                "entities": [
                    {
                        "id": ada,
                        "type": "Person",
                        "properties": {"name": "Ada"},
                    },
                    {
                        "id": engine,
                        "type": "Invention",
                        "properties": {"name": "Analytical Engine"},
                    },
                ],
                "relationships": [
                    {"source": ada, "target": engine, "type": "DESIGNED"},
                ],
            }
        )
        assert graph["metadata"]["num_entities"] == 2
        assert graph["metadata"]["num_relationships"] == 1
        people = facade.get_nodes(labels=["Person"], properties={"id": ada})
        assert len(people) == 1
        created_ids.append(people[0]["id"])
        inventions = facade.get_nodes(labels=["Invention"], properties={"id": engine})
        assert len(inventions) == 1
        created_ids.append(inventions[0]["id"])
        rels = facade.get_relationships(
            node_id=people[0]["id"], rel_type="DESIGNED", direction="out"
        )
        assert len(rels) == 1
        assert rels[0]["end_node_id"] == inventions[0]["id"]
    finally:
        facade.close()
        _delete_nodes(store, created_ids)
