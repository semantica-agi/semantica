"""Offline tests for HydraDBStore. No server.

The Bolt driver is mocked the same way the Neptune tests mock it. Live
checks live in test_hydradb_live.py and skip unless HYDRADB_URI is set.
"""

import pytest

from semantica.graph_store.config import GraphStoreConfig
from semantica.graph_store.graph_store import GraphStore
from semantica.graph_store.hydradb_store import (
    BATCH_LIMIT,
    HydraDBStore,
    _node_from_columns,
    decode_rel_id,
    encode_rel_id,
    stable_node_id,
)
from semantica.utils.exceptions import ProcessingError, ValidationError


class _Result(list):
    """A session.run() result that is just its records."""


class _Session:
    def __init__(self, handler):
        self.calls = []
        self.handler = handler

    def run(self, query, parameters=None):
        parameters = parameters or {}
        self.calls.append((query, parameters))
        if self.handler is None:
            return _Result()
        return self.handler(query, parameters)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _Driver:
    def __init__(self, handler=None):
        self.session_obj = _Session(handler)
        self.database = None
        self.closed = False

    def verify_connectivity(self):
        return None

    def session(self, database=None):
        self.database = database
        return self.session_obj

    def close(self):
        self.closed = True


@pytest.fixture
def driver(monkeypatch):
    built = {}

    def factory(*args, **kwargs):
        built["auth"] = kwargs.get("auth")
        built["uri"] = args[0] if args else None
        drv = _Driver(built.get("handler"))
        built["driver"] = drv
        return drv

    monkeypatch.setattr(
        "semantica.graph_store.hydradb_store.GraphDatabase.driver", factory
    )
    built["factory"] = factory
    return built


def _connect(driver, handler=None, **kwargs):
    driver["handler"] = handler
    store = HydraDBStore(
        uri=kwargs.get("uri", "bolt://localhost:7687"),
        token=kwargs.get("token", "token"),
        graph=kwargs.get("graph", "default"),
    )
    assert store.connect() is True
    drv = driver["driver"]
    drv.session_obj.calls.clear()
    return store, drv


def test_stable_node_id_is_63_bit_and_order_independent():
    first = stable_node_id("ada")
    assert first == stable_node_id("ada")
    assert first != stable_node_id("bob")
    assert 0 <= first < 2**63
    assert stable_node_id({"b": 1, "a": 2}) == stable_node_id({"a": 2, "b": 1})


def test_rel_id_round_trip_and_rejection():
    assert decode_rel_id(encode_rel_id("KNOWS", 42)) == ("KNOWS", 42)
    with pytest.raises(ValidationError):
        decode_rel_id(42)
    with pytest.raises(ValidationError):
        decode_rel_id("KNOWS")
    with pytest.raises(ValidationError):
        decode_rel_id("Bad-Type:1")


def test_json_property_round_trip():
    node = _node_from_columns(
        7,
        '["Person", "Employee"]',
        '{"id": "ada", "name": "Ada", "tags": ["a", "b"], "meta": {"city": "London"}}',
    )
    assert node == {
        "id": 7,
        "labels": ["Person", "Employee"],
        "properties": {
            "id": "ada",
            "name": "Ada",
            "tags": ["a", "b"],
            "meta": {"city": "London"},
        },
    }


def test_env_config(monkeypatch):
    monkeypatch.setenv("GRAPH_STORE_HYDRADB_URI", "bolt://db.example:7687")
    monkeypatch.setenv("GRAPH_STORE_HYDRADB_TOKEN", "sekret")
    monkeypatch.setenv("GRAPH_STORE_HYDRADB_GRAPH", "analytics")
    config = GraphStoreConfig()
    assert config.get_hydradb_config() == {
        "uri": "bolt://db.example:7687",
        "token": "sekret",
        "graph": "analytics",
    }


def test_missing_driver_raises(monkeypatch):
    monkeypatch.setattr("semantica.graph_store.hydradb_store.NEO4J_AVAILABLE", False)
    with pytest.raises(ProcessingError, match="graph-neo4j"):
        HydraDBStore(token="t")


def test_graphstore_registers_both_names():
    store = GraphStore(backend="hydradb", token="t")
    assert isinstance(store._store_backend, HydraDBStore)
    alias = GraphStore(backend="hydra_db", token="t")
    assert isinstance(alias._store_backend, HydraDBStore)


def test_connect_uses_token_as_password_and_graph_as_database(driver):
    store, drv = _connect(driver, graph="analytics")
    assert driver["auth"] == ("neo4j", "token")
    assert drv.database == "analytics"
    assert store.get_status()["connected"] is True
    assert "token" not in store.get_status()


def test_connect_requires_token():
    store = HydraDBStore(uri="bolt://localhost:7687", token=None)
    with pytest.raises(ValidationError, match="token"):
        store.connect()


def test_random_id_retries_when_the_first_candidate_exists(driver, monkeypatch):
    drawn = {"n": 0}

    def randbits(bits):
        drawn["n"] += 1
        return 5 if drawn["n"] == 1 else 6

    monkeypatch.setattr(
        "semantica.graph_store.hydradb_store.secrets.randbits", randbits
    )

    def handler(query, params):
        if "RETURN n.id AS id" in query:
            return _Result([{"id": params["id"]}]) if params["id"] == 5 else _Result()
        return _Result()

    store, drv = _connect(driver, handler)
    node = store.create_node(["Person"], {"name": "Ada"})
    assert node["id"] == 6
    assert node["properties"]["name"] == "Ada"
    writes = [
        query for query, _ in drv.session_obj.calls if "MERGE (n {id: row.id})" in query
    ]
    assert writes
    assert "n:Person" in writes[-1]
    assert "$rows" in writes[-1]


def test_caller_id_is_stable_and_kept_in_properties(driver):
    store, drv = _connect(driver)
    node = store.create_node(["Person"], {"id": "ada", "name": "Ada"})
    assert node["id"] == stable_node_id("ada")
    assert node["properties"]["id"] == "ada"
    write = [
        call for call in drv.session_obj.calls if "MERGE (n {id: row.id})" in call[0]
    ]
    assert len(write) == 1
    row = write[0][1]["rows"][0]
    assert row["id"] == node["id"]
    assert row["app_id"] == "ada"
    assert "n.id =" not in write[0][0]


def test_create_nodes_chunks_at_1024(driver):
    store, drv = _connect(driver)
    nodes = [
        {"labels": ["Person"], "properties": {"id": f"n{i}", "name": f"n{i}"}}
        for i in range(BATCH_LIMIT + 1)
    ]
    created = store.create_nodes(nodes)
    assert len(created) == BATCH_LIMIT + 1
    batches = [
        params["rows"]
        for query, params in drv.session_obj.calls
        if query.startswith("UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Person")
    ]
    assert [len(batch) for batch in batches] == [BATCH_LIMIT, 1]


def test_both_directions_are_merged(driver):
    def handler(query, params):
        if "<-" in query:
            return _Result(
                [
                    {
                        "rid": 2,
                        "start_id": 4,
                        "end_id": 5,
                        "props": '{"since": 1}',
                    }
                ]
            )
        if "->" in query:
            return _Result(
                [
                    {
                        "rid": 1,
                        "start_id": 5,
                        "end_id": 6,
                        "props": "{}",
                    }
                ]
            )
        return _Result()

    store, _drv = _connect(driver, handler)
    store._rel_types.add("KNOWS")
    rels = store.get_relationships(node_id=5, direction="both")
    assert [rel["id"] for rel in rels] == ["KNOWS:1", "KNOWS:2"]
    assert rels[1]["start_node_id"] == 4
    assert rels[1]["properties"] == {"since": 1}


def test_create_relationship_registers_type_and_uses_plain_create(driver, monkeypatch):
    monkeypatch.setattr(
        "semantica.graph_store.hydradb_store.secrets.randbits", lambda bits: 15
    )

    def handler(query, params):
        if "RETURN a.id AS a" in query:
            return _Result([{"a": params["start_id"], "b": params["end_id"]}])
        return _Result()

    store, drv = _connect(driver, handler)
    first = store.create_relationship(1, 2, "KNOWS", {"since": 2020, "tags": ["a"]})
    second = store.create_relationship(1, 2, "KNOWS", {})
    assert first["id"] == "KNOWS:15"
    assert second["id"] == "KNOWS:15"
    creates = [
        query for query, _ in drv.session_obj.calls if query.startswith("CREATE ")
    ]
    assert len(creates) == 2
    assert all("MERGE" not in query for query in creates)
    registry = [query for query, _ in drv.session_obj.calls if "_HydraRelType" in query]
    assert len(registry) == 1


def test_delete_relationship_uses_type_and_rid(driver):
    store, drv = _connect(driver)
    assert store.delete_relationship("KNOWS:15") is True
    query, params = drv.session_obj.calls[-1]
    assert "DELETE r" in query
    assert "KNOWS" in query
    assert params["rid"] == 15
    with pytest.raises(ValidationError):
        store.delete_relationship(15)


def test_begin_transaction_is_refused(driver):
    store, drv = _connect(driver)
    session = store.get_session()
    with pytest.raises(ProcessingError, match="auto-commit"):
        session.begin_transaction()
    with pytest.raises(ProcessingError, match="auto-commit"):
        session.execute_write(lambda tx: None)
    assert drv.session_obj.calls == []


def test_label_injection_does_not_reach_the_driver(driver):
    store, drv = _connect(driver)
    with pytest.raises(ValidationError):
        store.create_node(["Person) DETACH DELETE n //"], {"name": "Ada"})
    with pytest.raises(ValidationError):
        store.create_relationship(1, 2, "KNOWS) DETACH DELETE r //", {})
    assert drv.session_obj.calls == []


def test_execute_query_is_passed_through(driver):
    def handler(query, params):
        if "RETURN n.name" in query:
            return _Result([{"name": "Ada"}])
        return _Result()

    store, drv = _connect(driver, handler)
    statement = "MATCH (n {id: $id}) RETURN n.name AS name"
    result = store.execute_query(statement, {"id": 1})
    assert result["success"] is True
    assert result["records"] == [{"name": "Ada"}]
    assert result["keys"] == ["name"]
    assert drv.session_obj.calls[-1] == (statement, {"id": 1})


def test_create_index_sends_no_ddl(driver):
    store, drv = _connect(driver)
    assert store.create_index("Person", "name") is True
    assert drv.session_obj.calls == []


def test_update_merge_false_removes_old_keys(driver):
    def handler(query, params):
        if "RETURN n.id AS id, n._labels AS labels" in query:
            return _Result(
                [
                    {
                        "id": params["id"],
                        "labels": '["Person"]',
                        "props": '{"name": "Ada", "city": "London", "id": "ada"}',
                    }
                ]
            )
        return _Result()

    store, drv = _connect(driver, handler)
    updated = store.update_node(7, {"name": "Ada Lovelace"}, merge=False)
    assert updated["id"] == 7
    writes = [call for call in drv.session_obj.calls if "SET " in call[0]]
    assert writes
    query, params = writes[-1]
    assert "REMOVE" in query
    assert "n.city" in query
    assert "n._props = $props_json" in query
    assert '"name": "Ada Lovelace"' in params["props_json"]


def test_shortest_path_builds_a_bounded_sppaths_call(driver):
    class _Node:
        def __init__(self, element_id, labels, props):
            self.element_id = element_id
            self.labels = frozenset(labels)
            self._props = props

        def __iter__(self):
            return iter(self._props.items())

    class _Rel:
        def __init__(self):
            self.type = "KNOWS"
            self._props = {"rid": 9, "_props": "{}"}

        def __iter__(self):
            return iter(self._props.items())

    class _Path:
        nodes = [
            _Node(
                "1", ["Person"], {"_labels": '["Person"]', "_props": '{"name": "A"}'}
            ),
            _Node(
                "2", ["Person"], {"_labels": '["Person"]', "_props": '{"name": "B"}'}
            ),
        ]
        relationships = [_Rel()]

    class _Record:
        def __getitem__(self, key):
            if key == "path":
                return _Path()
            if key == "pathWeight":
                return 1
            raise KeyError(key)

    def handler(query, params):
        if "algo.SPpaths" in query:
            return _Result([_Record()])
        return _Result()

    store, drv = _connect(driver, handler)
    found = store.shortest_path(1, 2, rel_type="KNOWS", max_depth=4)
    query = drv.session_obj.calls[-1][0]
    assert "algo.SPpaths" in query
    assert "relTypes: ['KNOWS']" in query
    assert "relDirection: 'both'" in query
    assert "maxLen: $max_len" in query
    assert drv.session_obj.calls[-1][1]["max_len"] == 4
    assert found["found"] is True
    assert found["length"] == 1
    assert [node["id"] for node in found["nodes"]] == [1, 2]
    assert found["relationships"][0]["id"] == "KNOWS:9"


def test_shortest_path_falls_back_when_the_procedure_is_rejected(driver):
    def handler(query, params):
        if "algo.SPpaths" in query:
            raise RuntimeError("procedure rejected")
        if "RETURN end.id AS id" in query:
            return _Result([{"id": params["end"]}])
        if "n._labels" in query:
            return _Result(
                [
                    {
                        "id": params["id"],
                        "labels": '["Person"]',
                        "props": "{}",
                    }
                ]
            )
        return _Result()

    store, drv = _connect(driver, handler)
    found = store.shortest_path(1, 2, rel_type="KNOWS", max_depth=3)
    assert found["found"] is True
    assert found["length"] == 1
    matched = [query for query, _ in drv.session_obj.calls if "*1..1" in query]
    assert matched


def test_neighbors_keep_varlength_on_the_fixed_source(driver):
    store, drv = _connect(driver)
    store._rel_types.add("KNOWS")
    store.get_neighbors(5, rel_type="KNOWS", direction="both", depth=2)
    queries = [query for query, _params in drv.session_obj.calls]
    assert any("-[:KNOWS*1..2]->" in query for query in queries)
    assert any("<-[:KNOWS]-" in query and "*1.." not in query for query in queries)
    assert not any("<-[:KNOWS*1.." in query for query in queries)


def test_malicious_depth_never_reaches_the_driver(driver):
    store, drv = _connect(driver)
    with pytest.raises(ValidationError):
        store.get_neighbors(1, depth="1 DETACH DELETE n")
    with pytest.raises(ValidationError):
        store.shortest_path(1, 2, max_depth="1) DETACH DELETE n")
    assert drv.session_obj.calls == []


def test_get_node_none_when_missing(driver):
    store, _drv = _connect(driver)
    assert store.get_node(99) is None
