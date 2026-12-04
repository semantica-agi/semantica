"""
HydraDB graph store.

HydraDB keeps the graph in S3-compatible object storage and serves it over
Bolt. This store uses the ``neo4j`` Python driver (the same optional
dependency as ``Neo4jStore``) and stays inside the OpenCypher subset HydraDB
actually accepts. It is one more backend next to Neo4j, Neptune, FalkorDB,
and Apache AGE. It is not a Neo4j drop-in and it is not Neptune-compatible.

HydraDB constraints this module works around:

* Node ids are caller-supplied non-negative integers, and ``id`` cannot be
  changed. The store allocates them. A caller-supplied ``id`` property is
  hashed to a stable 63-bit integer so the same application id upserts to
  the same node; otherwise the id is a random 63-bit value, retried if it
  is already taken. The integer is what ``create_node`` returns as ``id``.
  The original property map, including the caller's ``id``, is kept.
* There is no ``id(n)``, ``labels(n)``, ``properties(n)``, or ``RETURN n``.
  Labels and the full property map are stored as JSON strings (``_labels``
  and ``_props``) and rebuilt on read. Scalar properties are also written
  one by one so ``get_nodes(properties=...)`` can filter with ``=``.
  Lists and maps exist only in the JSON copy.
* An edgeless node is written with
  ``UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Label, ...``.
  That shape requires exactly one label. Further labels are applied with
  another batch. Batches are chunked at 1024 rows.
* A relationship pattern has exactly one type and a direction.
  ``direction="both"`` is an outgoing query and an incoming query, merged
  in the client. A variable-length walk is only legal when its source id
  is fixed, so outgoing ``get_neighbors`` uses ``*1..depth`` and incoming
  neighbors are expanded one hop at a time. Untyped reads walk a registry
  of relationship types (one ``_HydraRelType`` node per type, written on
  ``create_relationship``).
* Relationship ids are not returned by the server. Each edge stores an
  integer ``rid`` and the store returns ``"<TYPE>:<rid>"``, which
  ``delete_relationship`` looks up directly. Plain ``CREATE`` adds a new
  edge on every call, including a repeat of the same endpoints and type.
* Bolt ``BEGIN`` / ``COMMIT`` / ``ROLLBACK`` are rejected. Writes use
  ``session.run`` (auto-commit). ``get_session().begin_transaction()``
  raises instead of opening a transaction.
* There are no schema indexes. ``create_index`` does not send DDL.

``execute_query`` forwards the caller's Cypher unchanged. The statement
must be HydraDB's subset, and only one statement per call.

Install the driver with ``pip install "semantica[graph-neo4j]"``.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..utils.exceptions import ProcessingError, ValidationError
from ..utils.logging import get_logger
from ..utils.progress_tracker import get_progress_tracker
from .query_sanitize import sanitize_identifier

try:
    from neo4j import GraphDatabase
    from neo4j.exceptions import ServiceUnavailable, SessionExpired
except (ImportError, OSError):  # pragma: no cover - depends on the extra
    GraphDatabase = None  # type: ignore[assignment,misc]
    ServiceUnavailable = OSError  # type: ignore[misc,assignment]
    SessionExpired = OSError  # type: ignore[misc,assignment]

NEO4J_AVAILABLE = GraphDatabase is not None

# Admission control rejects UNWIND batches above this many rows.
BATCH_LIMIT = 1024
_ID_BITS = 63
_ID_SPACE = 1 << _ID_BITS
# Nodes written by this store carry this flag so scans can ignore the
# relationship-type registry and any unlabeled endpoints a raw query made.
_MARKER = "_semantica"
_LABELS_PROP = "_labels"
_PROPS_PROP = "_props"
_APP_ID_PROP = "_app_id"
_REL_ID_PROP = "rid"
_REL_TYPE_LABEL = "_HydraRelType"
_INTERNAL_PROPS = frozenset({_MARKER, _LABELS_PROP, _PROPS_PROP, _APP_ID_PROP})
_REL_RESERVED = frozenset({_REL_ID_PROP, _PROPS_PROP})
_MAX_ID_ATTEMPTS = 8
_RETRY_ATTEMPTS = 3


def stable_node_id(value: Any) -> int:
    """Stable non-negative 63-bit id for a caller-supplied property value.

    The same value always maps to the same HydraDB node id, so creating a
    node again with the same application ``id`` upserts that node instead
    of allocating a second one. Key order in a dict does not matter.
    A 63-bit space makes an accidental collision between two different
    application ids unlikely; it is still a hash, not a guarantee.
    """
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    digest = hashlib.blake2b(encoded.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") & (_ID_SPACE - 1)


def encode_rel_id(rel_type: str, rid: int) -> str:
    """Relationship id ``delete_relationship`` can resolve without a scan."""
    return f"{rel_type}:{rid}"


def decode_rel_id(rel_id: Any) -> Tuple[str, int]:
    """Split ``"<TYPE>:<rid>"`` into a sanitized type and a non-negative rid."""
    if not isinstance(rel_id, str) or ":" not in rel_id:
        raise ValidationError(
            "HydraDB relationship ids look like 'TYPE:rid' " f"(got {rel_id!r})."
        )
    rel_type, _, rid_text = rel_id.rpartition(":")
    rel_type = sanitize_identifier(rel_type, "relationship type")
    try:
        rid = int(rid_text)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            f"HydraDB relationship id {rel_id!r} has a non-integer rid."
        ) from exc
    if isinstance(rid, bool) or rid < 0:
        raise ValidationError(f"HydraDB relationship id {rel_id!r} has a negative rid.")
    return rel_type, rid


def _is_scalar(value: Any) -> bool:
    """Values HydraDB can store as a real property (not only inside JSON)."""
    if isinstance(value, bool):
        return True
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return value == value and value not in (float("inf"), float("-inf"))
    return isinstance(value, str)


def _dump_json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "HydraDB property values must be scalars, lists, or maps "
            f"of those ({exc})."
        ) from exc


def _canonical_app_id(value: Any) -> str:
    if isinstance(value, str):
        return value
    return _dump_json(value)


def _require_name(name: Any, kind: str) -> str:
    if not isinstance(name, str):
        raise ValidationError(
            f"Invalid {kind}: {name!r}. Must start with a letter or "
            "underscore and contain only alphanumeric characters and "
            "underscores."
        )
    return sanitize_identifier(name, kind)


def _scalar_items(properties: Dict[str, Any]) -> List[Tuple[str, Any]]:
    """Scalar user properties, in a stable key order.

    ``id`` is the caller's application id. It is stored in ``_props`` and
    as ``_app_id``, never assigned to ``n.id`` (that property is the node
    identity and HydraDB rejects changing it).
    """
    items: List[Tuple[str, Any]] = []
    for key in sorted(properties):
        if key == "id":
            continue
        if key in _INTERNAL_PROPS or key.startswith("_"):
            raise ValidationError(
                f"Property {key!r} is reserved by HydraDBStore "
                f"({', '.join(sorted(_INTERNAL_PROPS))}, and any key "
                "starting with '_')."
            )
        safe = _require_name(key, "property key")
        value = properties[key]
        if _is_scalar(value):
            items.append((safe, value))
    return items


def _node_from_columns(
    node_id: Any,
    labels_json: Any,
    props_json: Any,
    fallback_labels: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Rebuild the ``{"id", "labels", "properties"}`` shape from JSON copies."""
    labels: List[str] = []
    properties: Dict[str, Any] = {}
    if isinstance(labels_json, str) and labels_json:
        parsed_labels = json.loads(labels_json)
        if isinstance(parsed_labels, list):
            labels = [str(label) for label in parsed_labels]
    elif fallback_labels:
        labels = [str(label) for label in fallback_labels]
    if isinstance(props_json, str) and props_json:
        parsed_props = json.loads(props_json)
        if isinstance(parsed_props, dict):
            properties = parsed_props
    return {"id": int(node_id), "labels": labels, "properties": properties}


def _chunks(items: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _bounded_int(value: Any, name: str, minimum: int = 1) -> int:
    if isinstance(value, bool):
        raise ValidationError(f"Invalid {name}: {value!r}")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Invalid {name}: {value!r}") from exc
    if number < minimum:
        raise ValidationError(f"{name} must be >= {minimum}")
    return number


def _cypher_string_list(values: Sequence[str]) -> str:
    """Inline a list of already-sanitized identifiers as Cypher strings.

    ``algo.SPpaths`` rejects list parameters (``relTypes: $types``). The
    values have been through ``sanitize_identifier``, so they cannot close
    the quote.
    """
    return "[" + ", ".join("'" + value + "'" for value in values) + "]"


class _PreparedNode:
    """One node ready to be written, with its allocated HydraDB id."""

    def __init__(
        self,
        node_id: int,
        labels: List[str],
        properties: Dict[str, Any],
        scalars: List[Tuple[str, Any]],
        app_id: Optional[str],
    ) -> None:
        self.node_id = node_id
        self.labels = labels
        self.properties = properties
        self.scalars = scalars
        self.app_id = app_id

    def as_dict(self) -> Dict[str, Any]:
        return {
            "id": self.node_id,
            "labels": list(self.labels),
            "properties": dict(self.properties),
        }


class HydraDBSession:
    """Auto-commit session wrapper.

    HydraDB rejects Bolt ``BEGIN``. Calling ``begin_transaction`` here
    raises before the driver can send one.
    """

    def __init__(self, session: Any) -> None:
        self.session = session

    def run(self, query: str, parameters: Optional[Dict[str, Any]] = None) -> Any:
        return self.session.run(query, parameters or {})

    def begin_transaction(self) -> None:
        raise ProcessingError(
            "HydraDB rejects Bolt transactions (BEGIN, COMMIT, ROLLBACK). "
            "Use session.run(), which auto-commits each statement."
        )

    def execute_read(self, *args: Any, **kwargs: Any) -> None:
        self.begin_transaction()

    def execute_write(self, *args: Any, **kwargs: Any) -> None:
        self.begin_transaction()

    def close(self) -> None:
        if self.session is not None:
            self.session.close()

    def __enter__(self) -> "HydraDBSession":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class HydraDBStore:
    """HydraDB property-graph store using the Neo4j Bolt driver."""

    def __init__(
        self,
        uri: Optional[str] = None,
        token: Optional[str] = None,
        graph: Optional[str] = None,
        user: str = "neo4j",
        **config: Any,
    ) -> None:
        """
        Args:
            uri: Bolt URI. Defaults to ``GRAPH_STORE_HYDRADB_URI`` or
                ``bolt://localhost:7687``.
            token: Bearer token, sent as the Bolt password. Any username
                is accepted; ``user`` defaults to ``neo4j``.
            graph: HydraDB graph id, passed as the Bolt ``database``.
                Defaults to ``default``.
            user: Bolt username. Ignored by HydraDB beyond being non-empty.
            **config: Ignored extras so ``GraphStore`` can forward its
                config dict. Recognized keys are ``uri``, ``token``,
                ``graph``, and ``user`` when the matching argument is
                omitted.
        """
        if not NEO4J_AVAILABLE:
            raise ProcessingError(
                "neo4j driver is required for HydraDBStore. "
                'Install with: pip install "semantica[graph-neo4j]"'
            )

        self.logger = get_logger("hydradb_store")
        self.progress_tracker = get_progress_tracker()
        if not self.progress_tracker.enabled:
            self.progress_tracker.enabled = True

        self.uri = uri or config.get("uri") or "bolt://localhost:7687"
        if token is None:
            token = config.get("token")
        self.token = token
        self.graph = graph or config.get("graph") or "default"
        self.user = user or config.get("user") or "neo4j"
        self._driver: Any = None
        self._connected = False
        self._rel_types: set[str] = set()

    def connect(self, **options: Any) -> bool:
        """Open a Bolt driver and load the relationship-type registry."""
        if not self.uri:
            raise ValidationError("HydraDB URI is required")
        if not self.token:
            raise ValidationError(
                "HydraDB token is required. Set GRAPH_STORE_HYDRADB_TOKEN "
                "or pass token=."
            )
        if self._connected and self._driver is not None:
            return True
        try:
            # verify_connectivity() does the Bolt handshake. A Cypher
            # "RETURN 1" is not in HydraDB's subset.
            self._driver = GraphDatabase.driver(self.uri, auth=(self.user, self.token))
            self._driver.verify_connectivity()
            self._connected = True
            self._rel_types = set()
            self._load_rel_types()
            self.logger.info(
                "Connected to HydraDB at %s graph %s", self.uri, self.graph
            )
            return True
        except (ProcessingError, ValidationError):
            self._abandon_driver()
            raise
        except Exception as exc:
            self._abandon_driver()
            raise ProcessingError(f"Failed to connect to HydraDB: {exc}") from exc

    def _abandon_driver(self) -> None:
        self._connected = False
        driver = self._driver
        self._driver = None
        if driver is not None:
            try:
                driver.close()
            except Exception as exc:
                self.logger.warning("Error closing HydraDB driver: %s", exc)

    def close(self) -> None:
        """Close the Bolt driver."""
        if self._driver is not None:
            try:
                self._driver.close()
            except Exception as exc:
                self.logger.warning("Error closing HydraDB driver: %s", exc)
            self._driver = None
        self._connected = False
        self._rel_types = set()
        self.logger.info("Disconnected from HydraDB")

    def get_session(self, database: Optional[str] = None) -> HydraDBSession:
        """Return an auto-commit session. Transactions are refused."""
        self._ensure_connected()
        session = self._driver.session(database=database or self.graph)
        return HydraDBSession(session)

    def create_node(
        self,
        labels: List[str],
        properties: Dict[str, Any],
        **options: Any,
    ) -> Dict[str, Any]:
        """Create one node. See ``create_nodes`` for the write shape."""
        tracking_id = self.progress_tracker.start_tracking(
            module="graph_store",
            submodule="HydraDBStore",
            message=f"Creating node with labels {labels}",
        )
        try:
            created = self.create_nodes(
                [{"labels": labels, "properties": properties}], **options
            )
            node = created[0]
            self.progress_tracker.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Created node with ID {node['id']}",
            )
            return node
        except (ProcessingError, ValidationError):
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message="create_node failed"
            )
            raise
        except Exception as exc:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(exc)
            )
            raise ProcessingError(f"Failed to create node: {exc}") from exc

    def create_nodes(
        self,
        nodes: List[Dict[str, Any]],
        **options: Any,
    ) -> List[Dict[str, Any]]:
        """
        Create nodes in UNWIND batches of at most 1024 rows.

        Nodes are grouped by primary label and by the set of scalar
        property keys, because one batch can assign exactly one label
        and a fixed list of ``SET`` targets. Extra labels are applied
        in follow-up batches. With ``merge=False`` (default is True) an
        existing id raises instead of being updated.
        """
        tracking_id = self.progress_tracker.start_tracking(
            module="graph_store",
            submodule="HydraDBStore",
            message=f"Creating {len(nodes)} nodes in batch",
        )
        try:
            if not nodes:
                self.progress_tracker.stop_tracking(
                    tracking_id, status="completed", message="Created 0 nodes"
                )
                return []
            self._ensure_connected()
            prepared = [
                self._prepare_node(
                    node.get("labels") or [],
                    node.get("properties") or {},
                    options,
                )
                for node in nodes
            ]
            self._write_nodes(prepared)
            self.progress_tracker.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Created {len(prepared)} nodes",
            )
            return [node.as_dict() for node in prepared]
        except (ProcessingError, ValidationError):
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message="create_nodes failed"
            )
            raise
        except Exception as exc:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(exc)
            )
            raise ProcessingError(f"Failed to create nodes: {exc}") from exc

    def get_node(self, node_id: Any, **options: Any) -> Optional[Dict[str, Any]]:
        """Return one node by its HydraDB integer id, or None."""
        try:
            self._ensure_connected()
            hydra_id = self._coerce_node_id(node_id)
            rows = self._run(
                "MATCH (n {id: $id}) RETURN n.id AS id, "
                "n._labels AS labels, n._props AS props",
                {"id": hydra_id},
            )
            if not rows:
                return None
            row = rows[0]
            if row.get("id") is None:
                return None
            return _node_from_columns(
                row.get("id"), row.get("labels"), row.get("props")
            )
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to get node: {exc}") from exc

    def get_nodes(
        self,
        labels: Optional[List[str]] = None,
        properties: Optional[Dict[str, Any]] = None,
        limit: int = 100,
        **options: Any,
    ) -> List[Dict[str, Any]]:
        """
        Nodes with the store marker set, optionally filtered.

        Property filters use ``=`` and only work for scalars that were
        written as real properties. A filter on ``id`` matches the
        caller's application id (``_app_id``), not the HydraDB integer.
        Lists and maps are not filterable.
        """
        limit = _bounded_int(limit, "limit", minimum=0)
        try:
            self._ensure_connected()
            if labels:
                label = _require_name(labels[0], "label")
                query = f"MATCH (n:{label})"
            else:
                query = "MATCH (n)"
            params: Dict[str, Any] = {}
            conditions = ["n._semantica = true"]
            for index, (key, value) in enumerate((properties or {}).items()):
                param = f"p{index}"
                if key == "id":
                    conditions.append(f"n.{_APP_ID_PROP} = ${param}")
                    params[param] = _canonical_app_id(value)
                    continue
                if not _is_scalar(value):
                    raise ValidationError(
                        f"Cannot filter on {key!r}: HydraDB only supports "
                        "= comparisons of scalar properties. Lists and maps "
                        "are stored in the JSON copy and are not filterable."
                    )
                safe = _require_name(key, "property key")
                conditions.append(f"n.{safe} = ${param}")
                params[param] = value
            query += " WHERE " + " AND ".join(conditions)
            query += (
                " RETURN n.id AS id, n._labels AS labels, n._props AS props"
                f" LIMIT {limit}"
            )
            rows = self._run(query, params)
            return [
                _node_from_columns(row.get("id"), row.get("labels"), row.get("props"))
                for row in rows
                if row.get("id") is not None
            ]
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to get nodes: {exc}") from exc

    def update_node(
        self,
        node_id: Any,
        properties: Dict[str, Any],
        merge: bool = True,
        **options: Any,
    ) -> Dict[str, Any]:
        """
        Update properties. ``merge=True`` keeps existing keys.

        HydraDB has no ``SET n += $props``. The new map is written with
        one ``SET`` per key. ``merge=False`` ``REMOVE``s keys that were
        in the previous ``_props`` and are not in the replacement.
        The HydraDB node id does not change.
        """
        try:
            self._ensure_connected()
            hydra_id = self._coerce_node_id(node_id)
            if not isinstance(properties, dict):
                raise ValidationError("properties must be a dict")
            current = self.get_node(hydra_id)
            if current is None:
                raise ProcessingError(f"Node with ID {node_id} not found")
            old_props = dict(current.get("properties") or {})
            if merge:
                new_props = dict(old_props)
                new_props.update(properties)
            else:
                new_props = dict(properties)
            _dump_json(new_props)
            new_scalars = _scalar_items(new_props)
            old_scalars = _scalar_items(old_props)
            remove_keys = sorted(
                {key for key, _ in old_scalars} - {key for key, _ in new_scalars}
            )
            if "id" in old_props and "id" not in new_props:
                remove_keys.append(_APP_ID_PROP)

            assignments = ["n._props = $props_json"]
            params = {"id": hydra_id, "props_json": _dump_json(new_props)}
            if "id" in new_props:
                assignments.append(f"n.{_APP_ID_PROP} = $app_id")
                params["app_id"] = _canonical_app_id(new_props["id"])
            for index, (key, value) in enumerate(new_scalars):
                assignments.append(f"n.{key} = $v{index}")
                params[f"v{index}"] = value
            query = "MATCH (n {id: $id}) SET " + ", ".join(assignments)
            if remove_keys:
                removed = ", ".join(
                    f"n.{_require_name(key, 'property key')}" for key in remove_keys
                )
                query += " REMOVE " + removed
            self._run(query, params)
            updated = self.get_node(hydra_id)
            if updated is None:
                raise ProcessingError(f"Node with ID {node_id} not found")
            return updated
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to update node: {exc}") from exc

    def delete_node(self, node_id: Any, detach: bool = True, **options: Any) -> bool:
        """Delete a node. ``detach=True`` also deletes its relationships."""
        try:
            self._ensure_connected()
            hydra_id = self._coerce_node_id(node_id)
            verb = "DETACH DELETE" if detach else "DELETE"
            self._run(f"MATCH (n {{id: $id}}) {verb} n", {"id": hydra_id})
            return True
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to delete node: {exc}") from exc

    def create_relationship(
        self,
        start_node_id: Any,
        end_node_id: Any,
        rel_type: str,
        properties: Optional[Dict[str, Any]] = None,
        **options: Any,
    ) -> Dict[str, Any]:
        """
        Create one directed relationship.

        Uses plain ``CREATE``, which adds another edge every time it is
        run, including when the endpoints and type are unchanged. The
        returned id is ``"<TYPE>:<rid>"``. Both endpoints must already
        exist; this method does not invent unlabeled nodes for a missing
        id.
        """
        tracking_id = self.progress_tracker.start_tracking(
            module="graph_store",
            submodule="HydraDBStore",
            message=f"Creating relationship [{rel_type}]",
        )
        try:
            self._ensure_connected()
            start = self._coerce_node_id(start_node_id)
            end = self._coerce_node_id(end_node_id)
            safe_type = _require_name(rel_type, "relationship type")
            props = dict(properties or {})
            if not isinstance(properties, dict) and properties is not None:
                raise ValidationError("properties must be a dict")
            _dump_json(props)
            found = self._run(
                "MATCH (a {id: $start_id}), (b {id: $end_id}) "
                "RETURN a.id AS a, b.id AS b",
                {"start_id": start, "end_id": end},
            )
            if not found:
                raise ProcessingError(
                    "Failed to create relationship - nodes not found "
                    f"({start}, {end})"
                )
            self._ensure_rel_type(safe_type)
            rid = secrets.randbits(_ID_BITS)
            scalars = _relationship_scalars(props)
            prop_parts = ["rid: $rid", "_props: $props_json"]
            params = {
                "start_id": start,
                "end_id": end,
                "rid": rid,
                "props_json": _dump_json(props),
            }
            for index, (key, value) in enumerate(scalars):
                prop_parts.append(f"{key}: $v{index}")
                params[f"v{index}"] = value
            prop_map = ", ".join(prop_parts)
            self._run(
                "CREATE (a {id: $start_id})-"
                f"[:{safe_type} {{{prop_map}}}]->"
                "(b {id: $end_id})",
                params,
            )
            rel = {
                "id": encode_rel_id(safe_type, rid),
                "type": safe_type,
                "start_node_id": start,
                "end_node_id": end,
                "properties": props,
            }
            self.progress_tracker.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Created relationship with ID {rel['id']}",
            )
            return rel
        except (ProcessingError, ValidationError):
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message="create_relationship failed"
            )
            raise
        except Exception as exc:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(exc)
            )
            raise ProcessingError(f"Failed to create relationship: {exc}") from exc

    def get_relationships(
        self,
        node_id: Optional[Any] = None,
        rel_type: Optional[str] = None,
        direction: str = "both",
        limit: int = 100,
        **options: Any,
    ) -> List[Dict[str, Any]]:
        """
        Relationships of one type, or of every type in the registry.

        ``direction="both"`` runs an outgoing query and an incoming query
        and merges them. An untyped call with an empty registry returns
        an empty list: HydraDB cannot scan "any relationship type".
        """
        limit = _bounded_int(limit, "limit", minimum=0)
        if direction not in ("in", "out", "both"):
            raise ValidationError(
                f"direction must be 'in', 'out', or 'both' (got {direction!r})"
            )
        try:
            self._ensure_connected()
            hydra_id = None if node_id is None else self._coerce_node_id(node_id)
            types = self._types_for(rel_type)
            if not types or limit == 0:
                return []
            # A graph-wide read is directed. "both" only matters when the
            # filter is a node that can sit at either end.
            if hydra_id is None or direction == "out":
                directions: Tuple[str, ...] = ("out",)
            elif direction == "in":
                directions = ("in",)
            else:
                directions = ("out", "in")
            found: List[Dict[str, Any]] = []
            seen: set[str] = set()
            for rel in types:
                for way in directions:
                    for row in self._run(
                        self._relationship_query(rel, way, hydra_id is not None, limit),
                        {"node_id": hydra_id} if hydra_id is not None else {},
                    ):
                        item = self._relationship_from_row(rel, row)
                        if item is None or item["id"] in seen:
                            continue
                        seen.add(item["id"])
                        found.append(item)
                        if len(found) >= limit:
                            return found
            return found
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to get relationships: {exc}") from exc

    def delete_relationship(self, rel_id: Any, **options: Any) -> bool:
        """Delete the edge whose ``rid`` matches ``"<TYPE>:<rid>"``."""
        try:
            self._ensure_connected()
            rel_type, rid = decode_rel_id(rel_id)
            self._run(
                f"MATCH (a)-[r:{rel_type}]->(b) WHERE r.rid = $rid DELETE r",
                {"rid": rid},
            )
            return True
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to delete relationship: {exc}") from exc

    def execute_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
        **options: Any,
    ) -> Dict[str, Any]:
        """
        Run one Cypher statement unchanged.

        The statement has to be HydraDB's OpenCypher subset. This method
        does not rewrite it, and it does not update the relationship-type
        registry. Untyped reads and ``get_stats`` only see types created
        through ``create_relationship``.
        """
        tracking_id = self.progress_tracker.start_tracking(
            module="graph_store",
            submodule="HydraDBStore",
            message="Executing OpenCypher query",
        )
        try:
            self._ensure_connected()
            records = self._run(query, parameters or {})
            self.progress_tracker.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Query returned {len(records)} records",
            )
            return {
                "success": True,
                "records": records,
                "keys": list(records[0].keys()) if records else [],
                "metadata": {"query": query},
            }
        except (ProcessingError, ValidationError):
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message="query failed"
            )
            raise
        except Exception as exc:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(exc)
            )
            raise ProcessingError(f"Query execution failed: {exc}") from exc

    def get_neighbors(
        self,
        node_id: Any,
        rel_type: Optional[str] = None,
        direction: str = "both",
        depth: int = 1,
        **options: Any,
    ) -> List[Dict[str, Any]]:
        """
        Nodes reached within ``depth`` hops.

        Outgoing walks use one bounded ``*1..depth`` pattern per type.
        HydraDB only allows that pattern when the source id is fixed, so
        an incoming walk cannot be a variable-length match. Incoming
        neighbors are expanded one hop at a time. ``direction="both"``
        is the union of those two directed walks. The start node is
        dropped if a cycle walks back to it.
        """
        depth = _bounded_int(depth, "depth", minimum=1)
        if direction not in ("in", "out", "both"):
            raise ValidationError(
                f"direction must be 'in', 'out', or 'both' (got {direction!r})"
            )
        try:
            self._ensure_connected()
            hydra_id = self._coerce_node_id(node_id)
            types = self._types_for(rel_type)
            if not types:
                return []
            ways = ("out", "in") if direction == "both" else (direction,)
            found: Dict[int, Dict[str, Any]] = {}
            for rel in types:
                safe = _require_name(rel, "relationship type")
                if "out" in ways:
                    self._collect_outgoing(hydra_id, safe, depth, found)
                if "in" in ways:
                    self._collect_incoming(hydra_id, safe, depth, found)
            return list(found.values())
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to get neighbors: {exc}") from exc

    def shortest_path(
        self,
        start_node_id: Any,
        end_node_id: Any,
        rel_type: Optional[str] = None,
        max_depth: int = 10,
        **options: Any,
    ) -> Optional[Dict[str, Any]]:
        """
        Shortest path via ``algo.SPpaths``.

        ``max_depth`` is passed as ``maxLen`` (edges, not nodes) and is
        always bounded. ``relDirection`` is ``both``. Relationship types
        come from ``rel_type`` or the registry. List parameters are not
        accepted in the procedure map, so the type list is inlined after
        sanitizing. Returns None when no path exists within ``max_depth``.
        """
        max_depth = _bounded_int(max_depth, "max_depth", minimum=1)
        try:
            self._ensure_connected()
            start = self._coerce_node_id(start_node_id)
            end = self._coerce_node_id(end_node_id)
            types = self._types_for(rel_type)
            if not types:
                return None
            literal = _cypher_string_list(
                [_require_name(rel, "relationship type") for rel in types]
            )
            query = (
                "CALL algo.SPpaths({sourceNode: $source, targetNode: $target, "
                f"relTypes: {literal}, relDirection: 'both', "
                "maxLen: $max_len, pathCount: 1}) "
                "YIELD path, pathWeight RETURN path, pathWeight"
            )
            try:
                records = self._run_raw(
                    query, {"source": start, "target": end, "max_len": max_depth}
                )
            except ProcessingError as exc:
                self.logger.warning(
                    "algo.SPpaths failed (%s); falling back to bounded MATCH",
                    exc,
                )
                return self._shortest_path_bounded(start, end, types, max_depth)
            if not records:
                return None
            return self._path_result(records[0], start, end)
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"Failed to find shortest path: {exc}") from exc

    def create_index(
        self,
        label: str,
        property_name: str,
        index_type: str = "btree",
        **options: Any,
    ) -> bool:
        """
        HydraDB has no schema indexes.

        Nothing is sent to the server. Returns True so callers that create
        indexes before a bulk load (the same call Neptune acknowledges)
        keep working.
        """
        self.logger.warning(
            "HydraDB has no schema, fulltext, or vector indexes; "
            "create_index(%s, %s, %s) was not sent.",
            label,
            property_name,
            index_type,
        )
        return True

    def get_stats(self) -> Dict[str, Any]:
        """
        Node count (store-marked nodes) and relationship count.

        The relationship count is the sum of one ``count(*)`` per type in
        the registry. Types written only through ``execute_query`` are
        not included. The registry nodes themselves are not in the node
        count.
        """
        try:
            self._ensure_connected()
            node_rows = self._run(
                "MATCH (n) WHERE n._semantica = true RETURN count(*) AS count"
            )
            node_count = int(node_rows[0]["count"]) if node_rows else 0
            rel_count = 0
            for rel_type in sorted(self._rel_types):
                safe = _require_name(rel_type, "relationship type")
                rows = self._run(f"MATCH ()-[r:{safe}]->() RETURN count(*) AS count")
                if rows:
                    rel_count += int(rows[0]["count"])
            return {
                "node_count": node_count,
                "relationship_count": rel_count,
                "backend": "hydradb",
                "uri": self.uri,
                "graph": self.graph,
                "protocol": "bolt",
            }
        except Exception as exc:
            self.logger.warning("Failed to get stats: %s", exc)
            return {"status": "error", "message": str(exc)}

    def get_status(self) -> Dict[str, Any]:
        """Connection status. The token is not included."""
        return {
            "backend": "hydradb",
            "uri": self.uri,
            "graph": self.graph,
            "user": self.user,
            "protocol": "bolt",
            "connected": self._connected,
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _ensure_connected(self) -> None:
        if self._driver is None or not self._connected:
            self.connect()

    def _run(
        self, query: str, parameters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        records = self._run_raw(query, parameters)
        rows: List[Dict[str, Any]] = []
        for record in records:
            if isinstance(record, dict):
                rows.append(record)
                continue
            data = getattr(record, "data", None)
            if callable(data):
                row = data()
                if isinstance(row, dict):
                    rows.append(row)
                continue
            rows.append(dict(record))
        return rows

    def _run_raw(
        self, query: str, parameters: Optional[Dict[str, Any]] = None
    ) -> List[Any]:
        self._ensure_connected()
        params = parameters or {}

        def _execute() -> List[Any]:
            with self._driver.session(database=self.graph) as session:
                result = session.run(query, params)
                return list(result)

        try:
            return self._retry(_execute)
        except (ProcessingError, ValidationError):
            raise
        except Exception as exc:
            raise ProcessingError(f"HydraDB query failed: {exc}") from exc

    def _retry(self, func: Any) -> Any:
        delay = 0.2
        last: Optional[BaseException] = None
        for attempt in range(_RETRY_ATTEMPTS):
            try:
                return func()
            except Exception as exc:
                last = exc
                if not self._is_retriable(exc) or attempt == _RETRY_ATTEMPTS - 1:
                    raise
                self.logger.warning(
                    "HydraDB query attempt %s failed: %s", attempt + 1, exc
                )
                time.sleep(delay)
                delay *= 2
        if last is not None:
            raise last
        raise ProcessingError("HydraDB query failed")

    def _is_retriable(self, exc: BaseException) -> bool:
        if isinstance(
            exc, (ServiceUnavailable, SessionExpired, OSError, ConnectionError)
        ):
            return True
        message = str(exc).lower()
        return (
            "connection is closed" in message
            or "failed to read from defunct connection" in message
        )

    def _load_rel_types(self) -> None:
        rows = self._run(f"MATCH (n:{_REL_TYPE_LABEL}) RETURN n.rel_type AS rel_type")
        self._rel_types = {
            str(row["rel_type"])
            for row in rows
            if isinstance(row.get("rel_type"), str) and row["rel_type"]
        }

    def _ensure_rel_type(self, rel_type: str) -> None:
        if rel_type in self._rel_types:
            return
        node_id = stable_node_id(f"__hydradb_reltype__:{rel_type}")
        props = {"rel_type": rel_type}
        self._run(
            "UNWIND $rows AS row MERGE (n {id: row.id}) "
            f"SET n:{_REL_TYPE_LABEL}, n.rel_type = row.rel_type, "
            "n._labels = row.labels_json, n._props = row.props_json",
            {
                "rows": [
                    {
                        "id": node_id,
                        "rel_type": rel_type,
                        "labels_json": _dump_json([_REL_TYPE_LABEL]),
                        "props_json": _dump_json(props),
                    }
                ]
            },
        )
        self._rel_types.add(rel_type)

    def _types_for(self, rel_type: Optional[str]) -> List[str]:
        if rel_type:
            return [_require_name(rel_type, "relationship type")]
        return sorted(self._rel_types)

    def _prepare_node(
        self,
        labels: List[str],
        properties: Dict[str, Any],
        options: Dict[str, Any],
    ) -> _PreparedNode:
        if not isinstance(properties, dict):
            raise ValidationError("properties must be a dict")
        if not labels:
            labels = ["Node"]
        clean_labels = [_require_name(label, "label") for label in labels]
        props = dict(properties)
        _dump_json(props)
        if "id" in props:
            node_id = stable_node_id(props["id"])
            app_id: Optional[str] = _canonical_app_id(props["id"])
        else:
            node_id = self._allocate_node_id()
            app_id = None
        use_merge = options.get("merge", True)
        if not use_merge and self._node_exists(node_id):
            raise ProcessingError(f"Node {node_id} already exists")
        return _PreparedNode(
            node_id=node_id,
            labels=clean_labels,
            properties=props,
            scalars=_scalar_items(props),
            app_id=app_id,
        )

    def _allocate_node_id(self) -> int:
        for _ in range(_MAX_ID_ATTEMPTS):
            candidate = secrets.randbits(_ID_BITS)
            if not self._node_exists(candidate):
                return candidate
        raise ProcessingError("Could not allocate a HydraDB node id")

    def _node_exists(self, node_id: int) -> bool:
        rows = self._run("MATCH (n {id: $id}) RETURN n.id AS id", {"id": node_id})
        return bool(rows)

    def _write_nodes(self, prepared: Sequence[_PreparedNode]) -> None:
        groups: Dict[Tuple[str, Tuple[str, ...], bool], List[_PreparedNode]] = {}
        for node in prepared:
            key = (
                node.labels[0],
                tuple(name for name, _ in node.scalars),
                node.app_id is not None,
            )
            groups.setdefault(key, []).append(node)
        for (label, scalar_keys, with_app_id), group in groups.items():
            query = _node_batch_query(label, scalar_keys, with_app_id)
            for chunk in _chunks(group, BATCH_LIMIT):
                self._run(query, {"rows": [_node_row(node) for node in chunk]})
        extras: Dict[str, List[int]] = {}
        for node in prepared:
            for extra in node.labels[1:]:
                extras.setdefault(extra, []).append(node.node_id)
        for label, node_ids in extras.items():
            query = (
                "UNWIND $rows AS row MERGE (n {id: row.id}) "
                f"SET n:{_require_name(label, 'label')}"
            )
            for chunk in _chunks(node_ids, BATCH_LIMIT):
                self._run(query, {"rows": [{"id": node_id} for node_id in chunk]})

    def _coerce_node_id(self, node_id: Any) -> int:
        if isinstance(node_id, bool) or not isinstance(node_id, (int, str)):
            raise ValidationError(
                "HydraDB node ids are non-negative integers " f"(got {node_id!r})."
            )
        if isinstance(node_id, str):
            if not node_id.isdigit():
                raise ValidationError(
                    "HydraDB node ids are non-negative integers "
                    f"(got {node_id!r}). Pass the id returned by create_node."
                )
            node_id = int(node_id)
        if node_id < 0 or node_id >= _ID_SPACE:
            raise ValidationError(
                f"HydraDB node id {node_id} is outside the non-negative 63-bit range."
            )
        return int(node_id)

    def _collect_outgoing(
        self,
        start: int,
        rel_type: str,
        depth: int,
        found: Dict[int, Dict[str, Any]],
    ) -> None:
        query = (
            f"MATCH (start {{id: $id}})-[:{rel_type}*1..{depth}]->(neighbor) "
            "RETURN neighbor.id AS id, neighbor._labels AS labels, "
            "neighbor._props AS props"
        )
        for row in self._run(query, {"id": start}):
            self._remember_neighbor(found, start, row)

    def _collect_incoming(
        self,
        start: int,
        rel_type: str,
        depth: int,
        found: Dict[int, Dict[str, Any]],
    ) -> None:
        """One hop at a time.

        ``(start)<-[:T*1..n]-(neighbor)`` is rejected: the source of a
        variable-length pattern has to be a fixed id, and here the source
        would be the unbound neighbor.
        """
        frontier = [start]
        queued = {start}
        for _hop in range(depth):
            nxt: List[int] = []
            for node_id in frontier:
                query = (
                    f"MATCH (start {{id: $id}})<-[:{rel_type}]-(neighbor) "
                    "RETURN neighbor.id AS id, neighbor._labels AS labels, "
                    "neighbor._props AS props"
                )
                for row in self._run(query, {"id": node_id}):
                    neighbor = self._remember_neighbor(found, start, row)
                    if neighbor is None or neighbor["id"] in queued:
                        continue
                    queued.add(neighbor["id"])
                    nxt.append(neighbor["id"])
            frontier = nxt
            if not frontier:
                break

    def _remember_neighbor(
        self,
        found: Dict[int, Dict[str, Any]],
        start: int,
        row: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        if row.get("id") is None:
            return None
        neighbor = _node_from_columns(row["id"], row.get("labels"), row.get("props"))
        if neighbor["id"] == start:
            return None
        found[neighbor["id"]] = neighbor
        return neighbor

    def _relationship_query(
        self, rel_type: str, direction: str, has_node: bool, limit: int
    ) -> str:
        safe = _require_name(rel_type, "relationship type")
        if direction == "out":
            pattern = f"(a)-[r:{safe}]->(b)"
            start_expr, end_expr = "a.id", "b.id"
        else:
            pattern = f"(a)<-[r:{safe}]-(b)"
            start_expr, end_expr = "b.id", "a.id"
        where = " WHERE a.id = $node_id" if has_node else ""
        return (
            f"MATCH {pattern}{where} "
            f"RETURN r.rid AS rid, {start_expr} AS start_id, "
            f"{end_expr} AS end_id, r._props AS props "
            f"LIMIT {limit}"
        )

    def _relationship_from_row(
        self, rel_type: str, row: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        rid = row.get("rid")
        if rid is None:
            return None
        props_json = row.get("props")
        properties: Dict[str, Any] = {}
        if isinstance(props_json, str) and props_json:
            parsed = json.loads(props_json)
            if isinstance(parsed, dict):
                properties = parsed
        return {
            "id": encode_rel_id(rel_type, int(rid)),
            "type": rel_type,
            "start_node_id": (
                int(row["start_id"]) if row.get("start_id") is not None else None
            ),
            "end_node_id": (
                int(row["end_id"]) if row.get("end_id") is not None else None
            ),
            "properties": properties,
        }

    def _shortest_path_bounded(
        self,
        start: int,
        end: int,
        types: Sequence[str],
        max_depth: int,
    ) -> Optional[Dict[str, Any]]:
        """Per-type directed probe used when ``algo.SPpaths`` is unavailable.

        This does not mix directions inside one path. ``algo.SPpaths`` with
        ``relDirection: 'both'`` is the path that does.
        """
        for depth in range(1, max_depth + 1):
            for rel_type in types:
                safe = _require_name(rel_type, "relationship type")
                for arrow in (
                    f"-[:{safe}*1..{depth}]->",
                    f"<-[:{safe}*1..{depth}]-",
                ):
                    rows = self._run(
                        f"MATCH (start {{id: $start}}){arrow}(end {{id: $end}}) "
                        "RETURN end.id AS id LIMIT 1",
                        {"start": start, "end": end},
                    )
                    if not rows:
                        continue
                    start_node = self.get_node(start) or {
                        "id": start,
                        "labels": [],
                        "properties": {},
                    }
                    end_node = self.get_node(end) or {
                        "id": end,
                        "labels": [],
                        "properties": {},
                    }
                    return {
                        "length": depth,
                        "nodes": [start_node, end_node],
                        "relationships": [],
                        "start_node": start_node,
                        "end_node": end_node,
                        "found": True,
                    }
        return None

    def _path_result(self, record: Any, start: int, end: int) -> Dict[str, Any]:
        path = record["path"] if not isinstance(record, dict) else record.get("path")
        weight = (
            record["pathWeight"]
            if not isinstance(record, dict)
            else record.get("pathWeight")
        )
        nodes = [_node_from_bolt(node) for node in getattr(path, "nodes", []) or []]
        relationships = [
            _rel_from_bolt(rel) for rel in getattr(path, "relationships", []) or []
        ]
        if relationships:
            length = len(relationships)
        elif weight is not None:
            length = int(weight)
        else:
            length = max(len(nodes) - 1, 0)
        if not nodes:
            start_node = self.get_node(start) or {
                "id": start,
                "labels": [],
                "properties": {},
            }
            end_node = self.get_node(end) or {
                "id": end,
                "labels": [],
                "properties": {},
            }
            nodes = [start_node, end_node]
        return {
            "length": length,
            "nodes": nodes,
            "relationships": relationships,
            "start_node": nodes[0],
            "end_node": nodes[-1],
            "found": True,
        }


def _node_batch_query(label: str, scalar_keys: Sequence[str], with_app_id: bool) -> str:
    safe_label = _require_name(label, "label")
    assignments = [
        f"n:{safe_label}",
        "n._semantica = row.marker",
        "n._labels = row.labels_json",
        "n._props = row.props_json",
    ]
    if with_app_id:
        assignments.append("n._app_id = row.app_id")
    for index, key in enumerate(scalar_keys):
        safe_key = _require_name(key, "property key")
        assignments.append(f"n.{safe_key} = row.v{index}")
    return "UNWIND $rows AS row MERGE (n {id: row.id}) SET " + ", ".join(assignments)


def _node_row(node: _PreparedNode) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "id": node.node_id,
        "marker": True,
        "labels_json": _dump_json(node.labels),
        "props_json": _dump_json(node.properties),
    }
    if node.app_id is not None:
        row["app_id"] = node.app_id
    for index, (_, value) in enumerate(node.scalars):
        row[f"v{index}"] = value
    return row


def _relationship_scalars(properties: Dict[str, Any]) -> List[Tuple[str, Any]]:
    items: List[Tuple[str, Any]] = []
    for key in sorted(properties):
        if key in _REL_RESERVED or key.startswith("_"):
            raise ValidationError(
                f"Relationship property {key!r} is reserved "
                "(rid and _props, and any key starting with '_')."
            )
        safe = _require_name(key, "property key")
        value = properties[key]
        if _is_scalar(value):
            items.append((safe, value))
    return items


def _bolt_node_id(node: Any) -> int:
    element_id = getattr(node, "element_id", None)
    if isinstance(element_id, str) and element_id.isdigit():
        return int(element_id)
    legacy = getattr(node, "id", None)
    if isinstance(legacy, int) and not isinstance(legacy, bool):
        return legacy
    props = dict(node)
    if isinstance(props.get("id"), int) and not isinstance(props.get("id"), bool):
        return int(props["id"])
    raise ProcessingError("HydraDB path node did not include an id")


def _node_from_bolt(node: Any) -> Dict[str, Any]:
    props = dict(node)
    return _node_from_columns(
        _bolt_node_id(node),
        props.get(_LABELS_PROP),
        props.get(_PROPS_PROP),
        fallback_labels=list(getattr(node, "labels", []) or []),
    )


def _rel_from_bolt(rel: Any) -> Dict[str, Any]:
    props = dict(rel)
    rel_type = getattr(rel, "type", None)
    rid = props.get(_REL_ID_PROP)
    user: Dict[str, Any] = {}
    raw = props.get(_PROPS_PROP)
    if isinstance(raw, str) and raw:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            user = parsed
    rel_id = None
    if isinstance(rel_type, str) and rid is not None:
        rel_id = encode_rel_id(rel_type, int(rid))
    return {"id": rel_id, "type": rel_type, "properties": user}
