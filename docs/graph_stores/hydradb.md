---
title: "HydraDB Graph Store"
description: "Bolt backend for HydraDB's OpenCypher subset, with the graph stored in object storage."
icon: "database"
---

**Backend**: [HydraDB](https://github.com/hydra-db/hydradb)
**Driver**: `neo4j` (same optional extra as Neo4j)

`HydraDBStore` is another labeled-property-graph backend next to Neo4j, Amazon Neptune, FalkorDB, and Apache AGE. HydraDB keeps the graph in S3-compatible object storage and accepts Bolt connections. The store uses the `neo4j` Python driver Semantica already uses for Neo4j and Neptune. There is no separate `graph-hydradb` extra.

HydraDB speaks Bolt and an OpenCypher subset. It is not a Neo4j drop-in, and it is not Neptune-compatible. `execute_query` forwards your Cypher unchanged, so a statement has to be in that subset (one statement per call).

## Prerequisites

| Component | Version |
| :----------- | :--------- |
| HydraDB | 0.5.0 (what the live tests ran against) |
| neo4j driver | 5+ |

```bash
pip install "semantica[graph-neo4j]"
```

A local node, from the HydraDB README:

```bash
mkdir -p .hydradb/store
printf '%s\n' 'local-development-token-32-bytes' > .hydradb/auth-token
chmod 600 .hydradb/auth-token

docker run -d --name hydradb \
  -p 127.0.0.1:7687:7687 -p 127.0.0.1:8443:8443 -p 127.0.0.1:9090:9090 \
  -v "$PWD/.hydradb/store:/data" \
  -v "$PWD/.hydradb/auth-token:/run/secrets/auth-token:ro" \
  -e CLOUD_PROVIDER=local -e LOCAL_PATH=/data \
  -e GRAPH_NAMESPACE=default -e GRAPH_ID=default \
  -e GRAPH_CELL_ID=cell-0 -e GRAPH_CELLS=cell-0 -e GRAPH_NODE_ID=node-0 \
  -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
  -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
  -e GRAPH_AUTH_TOKEN_FILE=/run/secrets/auth-token -e GRAPH_ALLOW_PLAINTEXT=true \
  ghcr.io/hydra-db/hydradb:0.5.0
```

On Linux the data directory and the token file need to be owned by uid `10001` before `docker run`. Wait until `http://127.0.0.1:9090/readyz` returns 200. Bolt auth is any username (`neo4j`) with the bearer token as the password. `graph="default"` is the Bolt database name.

## Quick Start

```python
from semantica.graph_store import GraphStore

store = GraphStore(
    backend="hydradb",  # or "hydra_db"
    uri="bolt://localhost:7687",
    token="local-development-token-32-bytes",
    graph="default",
)
store.connect()

ada = store.create_node(["Person"], {"id": "ada", "name": "Ada"})
engine = store.create_node(["Invention"], {"id": "engine", "name": "Analytical Engine"})
rel = store.create_relationship(ada["id"], engine["id"], "DESIGNED", {"year": 1843})

print(store.get_node(ada["id"]))
print(store.get_neighbors(ada["id"], rel_type="DESIGNED", depth=1))
store.delete_relationship(rel["id"])
store.close()
```

`ada["id"]` is the integer HydraDB assigned, not the string `"ada"`. The string is still in `ada["properties"]["id"]`, and `GraphStore.create_relationship` resolves string application ids it has seen from `add_nodes` / `create_node`.

## What the store does about HydraDB's limits

**Node ids.** HydraDB node ids are non-negative integers and cannot be changed. If you pass an `id` property, the store hashes it to a stable 63-bit integer and uses that as the node id, so writing the same application id again upserts the same node. Without an `id` property the store draws a random 63-bit integer and retries if that id is already taken. The returned `id` is that integer.

**Properties.** Property values on the wire are integers, floats, booleans, and strings. The full property map, including lists and maps, is also stored as a JSON string in `_props`, and the label list is stored in `_labels`. `get_node` rebuilds `{"id", "labels", "properties"}` from those two strings. Scalar keys are written individually so `get_nodes(properties={"name": "Ada"})` can filter with `=`. Filtering on a list or a map raises `ValidationError`. Keys starting with `_`, and the key `id` as a stored HydraDB property, are reserved: `id` in your property map is kept in the JSON copy and mirrored to `_app_id` for filters. `get_nodes(properties={"id": "ada"})` matches that application id.

**Labels.** Edgeless nodes are created with `UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Label, ...`, which requires exactly one label. The first label is that label. Further labels are applied with another batch of the same shape. An empty label list is stored as `Node`. Batches are split at 1024 rows, which is HydraDB's admission-control cap.

**Relationships.** A pattern has one type and a direction. `direction="both"` runs the outgoing query and the incoming query and merges them in the client. Untyped `get_relationships`, `get_neighbors`, and `get_stats` need the set of types, so `create_relationship` records each type on a node labelled `_HydraRelType`. Types written only through `execute_query` are invisible to those methods until something creates them through the store.

There is no `id(r)`. Each edge stores an integer `rid`, and the id returned to you is `"<TYPE>:<rid>"`. `delete_relationship` deletes by that type and `rid`. Plain `CREATE` is what the store sends, and HydraDB adds another edge every time that statement runs, including a repeat of the same endpoints and type. `MERGE` would collapse those repeats, which is not what `create_relationship` does on the other backends.

**Paths.** Outgoing `get_neighbors` uses a bounded `*1..depth` pattern, one type at a time, starting at the node's id. HydraDB rejects a variable-length pattern whose source id is not fixed, so an incoming walk is expanded one hop at a time. `direction="both"` is the union of those two directed walks. `shortest_path` calls `algo.SPpaths` with `relDirection: 'both'`, `maxLen` set to `max_depth`, and the type list inlined (the procedure rejects a list parameter). `max_depth` is always a finite integer.

**Transactions and indexes.** Bolt `BEGIN` / `COMMIT` / `ROLLBACK` are rejected. The store uses `session.run` (auto-commit). `get_session().begin_transaction()` raises `ProcessingError` and does not open a transaction. HydraDB has no schema indexes; `create_index` logs a warning and returns `True` without sending DDL, same as the Neptune store acknowledging an index it does not create itself.

**Stats.** `get_stats` counts nodes that carry the store's `_semantica` marker, and sums `count(*)` over each registered relationship type. Registry nodes are not included in the node count.

## Configuration

| Variable | Description | Default |
| :----------- | :--------- | :--------- |
| `GRAPH_STORE_HYDRADB_URI` | Bolt URI | `bolt://localhost:7687` |
| `GRAPH_STORE_HYDRADB_TOKEN` | Bearer token, sent as the Bolt password | none |
| `GRAPH_STORE_HYDRADB_GRAPH` | Graph id, passed as the Bolt database | `default` |

`GraphStore(backend="hydradb", uri=..., token=..., graph=...)` overrides the environment. The environment is read when `GraphStoreConfig` is constructed (at import, for the global instance), which is the same as the other backends.

## GraphBuilder

`GraphBuilder.build(..., )` with `graph_store=GraphStore(backend="hydradb", ...)` persists entities through `add_nodes` / `add_edges`. Pass entities and relationships you already have if you do not want an LLM extraction pass:

```python
from semantica.kg import GraphBuilder
from semantica.graph_store import GraphStore

store = GraphStore(
    backend="hydradb",
    uri="bolt://localhost:7687",
    token="local-development-token-32-bytes",
)
store.connect()
graph = GraphBuilder(graph_store=store, resolve_conflicts=False).build(
    {
        "entities": [
            {"id": "ada", "type": "Person", "properties": {"name": "Ada"}},
            {"id": "engine", "type": "Invention", "properties": {"name": "Analytical Engine"}},
        ],
        "relationships": [
            {"source": "ada", "target": "engine", "type": "DESIGNED"},
        ],
    }
)
```
