"""
Qdrant Store Module

This module provides Qdrant vector database integration for vector storage and
similarity search in the Semantica framework, supporting collection management,
payload filtering, and efficient vector operations with distance metrics.

Key Features:
    - Collection-based vector organization
    - Distance metrics (Cosine, Euclidean, Dot Product)
    - Payload (metadata) filtering and querying
    - Point-based vector operations
    - Batch insert and search operations
    - Collection statistics and monitoring
    - Optional dependency handling

Main Classes:
    - QdrantStore: Main Qdrant store for vector operations
    - QdrantClient: Qdrant client wrapper
    - QdrantCollection: Collection wrapper with operations
    - QdrantSearch: Search operations and filtering

Example Usage:
    >>> from semantica.vector_store import QdrantStore
    >>> store = QdrantStore(url="http://localhost:6333")
    >>> store.connect()
    >>> collection = store.create_collection("my-collection", vector_size=768, distance="Cosine")
    >>> store.insert_vectors(vectors, ids, payloads=metadata)
    >>> results = store.search_vectors(query_vector, limit=10, filter={"category": "science"})
    >>> stats = store.get_stats()

Author: Semantica Contributors
License: MIT
"""

import uuid
from typing import Any, Dict, List, Optional, Union

import numpy as np

from ..utils.exceptions import ProcessingError, ValidationError
from ..utils.logging import get_logger
from ..utils.progress_tracker import get_progress_tracker

# Optional Qdrant import
try:
    from qdrant_client import QdrantClient as QdrantClientLib
    from qdrant_client.models import (
        CollectionStatus,
        Distance,
        FieldCondition,
        Filter,
        MatchAny,
        MatchValue,
        OverwritePayloadOperation,
        PointStruct,
        PointVectors,
        Range,
        SetPayload,
        UpdateVectors,
        UpdateVectorsOperation,
        VectorParams,
    )

    QDRANT_AVAILABLE = True
except (ImportError, OSError):
    QDRANT_AVAILABLE = False
    QdrantClientLib = None
    Distance = None
    VectorParams = None
    PointStruct = None
    PointVectors = None
    UpdateVectors = None
    UpdateVectorsOperation = None
    SetPayload = None
    OverwritePayloadOperation = None
    Filter = None
    FieldCondition = None
    MatchAny = None
    MatchValue = None
    Range = None
    CollectionStatus = None


class QdrantClient:
    """Qdrant client wrapper."""

    def __init__(self, client: Any):
        """Initialize Qdrant client wrapper."""
        self.client = client
        self.logger = get_logger("qdrant_client")

    def create_collection(
        self,
        collection_name: str,
        vector_size: int,
        distance: str = "Cosine",
        **options,
    ) -> bool:
        """Create a collection in Qdrant."""
        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            distance_map = {
                "Cosine": Distance.COSINE,
                "Euclidean": Distance.EUCLID,
                "Dot": Distance.DOT,
            }

            distance_enum = distance_map.get(distance, Distance.COSINE)

            self.client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=vector_size, distance=distance_enum),
                **options,
            )
            return True
        except Exception as e:
            raise ProcessingError(f"Failed to create collection: {str(e)}")

    def get_collection(self, collection_name: str) -> Any:
        """Get collection info."""
        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            return self.client.get_collection(collection_name)
        except Exception as e:
            raise ProcessingError(f"Failed to get collection: {str(e)}")


class QdrantCollection:
    """Qdrant collection wrapper."""

    def __init__(self, client: Any, collection_name: str):
        """Initialize Qdrant collection wrapper."""
        self.client = client
        self.collection_name = collection_name
        self._vectors_config = None
        self.logger = get_logger("qdrant_collection")

    def upsert_points(self, points: List[PointStruct], **options) -> Dict[str, Any]:
        """Upsert points to collection."""
        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            response = self.client.upsert(
                collection_name=self.collection_name, points=points, **options
            )
            return {"status": response.status}
        except Exception as e:
            raise ProcessingError(f"Failed to upsert points: {str(e)}")

    def search_points(
        self,
        query_vector: np.ndarray,
        limit: int = 10,
        query_filter: Optional[Filter] = None,
        **options,
    ) -> List[Dict[str, Any]]:
        """Search for similar points."""
        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            if self._vectors_config is None:
                try:
                    info = self.client.get_collection(self.collection_name)
                    self._vectors_config = info.config.params.vectors
                except Exception as e:
                    self.logger.warning(f"Could not determine collection distance: {e}")
            vector_config = self._vectors_config
            if isinstance(vector_config, dict):
                vector_config = vector_config.get(options.get("using"))
            distance = getattr(vector_config, "distance", None)

            # qdrant-client >=1.10.0: query_points() supersedes the removed search().
            # It returns a QueryResponse whose .points attribute is a list of
            # ScoredPoint objects (id, score, payload, …).
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_vector.tolist(),
                limit=limit,
                query_filter=query_filter,
                with_payload=True,
                with_vectors=False,
                **options,
            )

            results = []
            for point in response.points:
                score = float(point.score)
                if distance in ("Euclid", "Manhattan"):
                    similarity = 1.0 / (1.0 + max(0.0, score))
                else:
                    # Preserve the existing normalization for Cosine and unbounded Dot.
                    similarity = (score / (1.0 + abs(score)) + 1.0) / 2.0
                results.append(
                    {
                        "id": point.id,
                        "score": similarity,
                        "metadata": point.payload or {},
                        "vector": None,
                        "distance": None,
                    }
                )

            return results
        except Exception as e:
            raise ProcessingError(f"Failed to search points: {str(e)}")

    def delete_points(
        self, point_ids: List[Union[str, int]], **options
    ) -> Dict[str, Any]:
        """Delete points from collection."""
        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            response = self.client.delete(
                collection_name=self.collection_name,
                points_selector=point_ids,
                **options,
            )
            return {"status": response.status}
        except Exception as e:
            raise ProcessingError(f"Failed to delete points: {str(e)}")


class QdrantSearch:
    """Qdrant search operations."""

    def __init__(self, collection: QdrantCollection):
        """Initialize Qdrant search."""
        self.collection = collection
        self.logger = get_logger("qdrant_search")

    def similarity_search(
        self,
        query_vector: np.ndarray,
        limit: int = 10,
        filter: Optional[Dict[str, Any]] = None,
        **options,
    ) -> List[Dict[str, Any]]:
        """
        Perform similarity search.

        Args:
            query_vector: Query vector
            limit: Number of results
            filter: Metadata filter
            **options: Additional options

        Returns:
            List of search results
        """
        query_filter = None
        if filter and QDRANT_AVAILABLE:
            # Build Qdrant filter from dict
            conditions = []
            for key, value in filter.items():
                conditions.append(
                    FieldCondition(key=key, match=MatchValue(value=value))
                )
            if conditions:
                query_filter = Filter(must=conditions)

        return self.collection.search_points(
            query_vector, limit, query_filter, **options
        )


class QdrantStore:
    """
    Qdrant store for vector storage and similarity search.

    • Qdrant connection and authentication
    • Collection and point management
    • Vector storage and retrieval
    • Similarity search and filtering
    • Performance optimization
    • Error handling and recovery
    """

    def __init__(
        self, url: Optional[str] = None, api_key: Optional[str] = None, **config
    ):
        """Initialize Qdrant store."""
        self.logger = get_logger("qdrant_store")
        self.config = config
        self.progress_tracker = get_progress_tracker()
        # Ensure progress tracker is enabled
        if not self.progress_tracker.enabled:
            self.progress_tracker.enabled = True
        self.url = url or config.get("url", "http://localhost:6333")
        self.api_key = api_key or config.get("api_key")

        self.client: Optional[Any] = None
        self.collection: Optional[QdrantCollection] = None
        self.search_engine: Optional[QdrantSearch] = None

        # Check Qdrant availability
        if not QDRANT_AVAILABLE:
            self.logger.warning(
                "Qdrant not available. Install with: pip install qdrant-client"
            )

    def connect(
        self, url: Optional[str] = None, api_key: Optional[str] = None, **options
    ) -> bool:
        """
        Connect to Qdrant service.

        Args:
            url: Qdrant URL
            api_key: API key for authentication
            **options: Connection options

        Returns:
            True if connected successfully
        """
        if not QDRANT_AVAILABLE:
            raise ProcessingError(
                "Qdrant is not available. Install it with: pip install qdrant-client"
            )

        url = url or self.url
        api_key = api_key or self.api_key

        try:
            if api_key:
                self.client = QdrantClientLib(url=url, api_key=api_key, **options)
            else:
                self.client = QdrantClientLib(url=url, **options)

            self.logger.info(f"Connected to Qdrant at {url}")
            return True
        except Exception as e:
            raise ProcessingError(f"Failed to connect to Qdrant: {str(e)}")

    def create_collection(
        self,
        collection_name: str,
        vector_size: int,
        distance: str = "Cosine",
        **options,
    ) -> QdrantCollection:
        """
        Create Qdrant collection.

        Args:
            collection_name: Name of the collection
            vector_size: Vector dimension
            distance: Distance metric ("Cosine", "Euclidean", "Dot")
            **options: Additional options

        Returns:
            QdrantCollection instance
        """
        if self.client is None:
            self.connect()

        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            client_wrapper = QdrantClient(self.client)
            client_wrapper.create_collection(
                collection_name, vector_size, distance, **options
            )

            self.collection = QdrantCollection(self.client, collection_name)
            self.search_engine = QdrantSearch(self.collection)

            self.logger.info(f"Created Qdrant collection: {collection_name}")
            return self.collection

        except Exception as e:
            raise ProcessingError(f"Failed to create collection: {str(e)}")

    def get_collection(self, collection_name: str) -> QdrantCollection:
        """
        Get existing collection.

        Args:
            collection_name: Name of the collection

        Returns:
            QdrantCollection instance
        """
        if self.client is None:
            self.connect()

        if not QDRANT_AVAILABLE:
            raise ProcessingError("Qdrant not available")

        try:
            client_wrapper = QdrantClient(self.client)
            client_wrapper.get_collection(collection_name)

            self.collection = QdrantCollection(self.client, collection_name)
            self.search_engine = QdrantSearch(self.collection)
            return self.collection
        except Exception as e:
            raise ProcessingError(f"Failed to get collection: {str(e)}")

    def _ensure_default_collection(self, dim: int = 384) -> QdrantCollection:
        """Lazily attach the configured collection, creating it on first use.

        Mirrors FAISSStore's automatic index creation so the VectorStore
        facade can read/write without an explicit create_collection() call.
        Reuses the existing collection if a previous process created it.
        """
        name = self._configured_collection_name()
        try:
            self.create_collection(name, vector_size=dim)
        except ProcessingError:
            self.get_collection(name)
        self.logger.info(f"Auto-initialized Qdrant collection '{name}' (dim={dim})")
        return self.collection

    def _configured_collection_name(self) -> str:
        """Name of the collection this store reads and writes."""
        # ``collection_name`` is the option the VectorStore facade and the
        # docs pass through; accept the legacy ``collection`` spelling too.
        return (
            self.config.get("collection_name")
            or self.config.get("collection")
            or "semantica_default"
        )

    def _attach_existing_collection(self) -> bool:
        """Attach the configured collection if it already exists on the server.

        Writes and searches attach the collection lazily through
        _ensure_default_collection(), but reads did not: a new process that
        opened an existing collection got None from get_vector() and an
        error from iter_all() until it had searched or written once. Reads
        call this instead. Unlike _ensure_default_collection() it never
        creates a collection, so a read cannot leave an empty one behind.

        Returns:
            True when a collection is attached, False when the configured
            collection does not exist or cannot be reached.
        """
        if self.collection is not None:
            return True
        if not QDRANT_AVAILABLE:
            return False
        try:
            self.get_collection(self._configured_collection_name())
        except ProcessingError as e:
            self.logger.debug(f"Qdrant collection not attached: {e}")
            return False
        return self.collection is not None

    @staticmethod
    def _point_key(point_id: Any) -> Optional[Union[str, int]]:
        """Canonical form of a point ID, or None if Qdrant cannot hold it.

        Qdrant point IDs are unsigned 64-bit integers or UUIDs, and the
        server returns UUIDs in canonical lower-case form, so a caller's
        upper-case UUID would otherwise never match the ID the server echoes
        back. Results from iter_all()/iter_vectors() carry every ID as a
        string, so an integer point 1 comes back as ``"1"``. An ASCII decimal
        string of at most 20 digits below 2**64 therefore maps back to that
        integer. A longer digit string is not an integer ID and falls through
        to the UUID parse, where a 32-digit one is still valid UUID hex.
        """
        if isinstance(point_id, bool):
            return None
        if isinstance(point_id, (int, np.integer)):
            return int(point_id) if point_id >= 0 else None
        text = str(point_id)
        if text.isascii() and text.isdigit() and len(text) <= 20:
            value = int(text)
            if value < 2**64:
                return value
        try:
            return str(uuid.UUID(text))
        except ValueError:
            return None

    def insert_vectors(
        self,
        vectors: List[Union[np.ndarray, List[float]]],
        ids: List[Union[str, int]],
        payloads: Optional[List[Dict[str, Any]]] = None,
        **options,
    ) -> Dict[str, Any]:
        """
        Insert vectors into collection.

        Args:
            vectors: List of vectors
            ids: Point IDs
            payloads: Optional metadata payloads
            **options: Additional options

        Returns:
            Insert response
        """
        if len(ids) != len(vectors):
            # Points are paired with zip(vectors, ids), so a mismatched ID
            # list would silently drop the unpaired vectors while the
            # completion message still reports the full batch as inserted.
            raise ValidationError(
                f"Number of ids ({len(ids)}) must match number of vectors ({len(vectors)})"
            )

        tracking_id = self.progress_tracker.start_tracking(
            module="vector_store",
            submodule="QdrantStore",
            message=f"Inserting {len(vectors)} vectors into Qdrant collection",
        )

        try:
            if self.collection is None:
                # len() not truthiness: vectors may be a 2-D ndarray, whose
                # truth value is ambiguous.
                dim = int(len(vectors[0])) if len(vectors) else 384
                self._ensure_default_collection(dim)

            if not QDRANT_AVAILABLE:
                self.progress_tracker.stop_tracking(
                    tracking_id, status="failed", message="Qdrant not available"
                )
                raise ProcessingError("Qdrant not available")

            self.progress_tracker.update_tracking(
                tracking_id, message="Preparing points..."
            )
            points = []
            for i, (vector, point_id) in enumerate(zip(vectors, ids)):
                if isinstance(vector, np.ndarray):
                    vector = vector.tolist()

                payload = payloads[i] if payloads and i < len(payloads) else {}

                points.append(PointStruct(id=point_id, vector=vector, payload=payload))

            self.progress_tracker.update_tracking(
                tracking_id, message="Upserting points to collection..."
            )
            result = self.collection.upsert_points(points, **options)

            self.progress_tracker.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Inserted {len(vectors)} vectors",
            )
            return result

        except Exception as e:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(e)
            )
            raise ProcessingError(f"Failed to insert vectors: {str(e)}")

    def search_vectors(
        self,
        query_vector: np.ndarray,
        limit: int = 10,
        filter: Optional[Dict[str, Any]] = None,
        **options,
    ) -> List[Dict[str, Any]]:
        """
        Search vectors in collection.

        Args:
            query_vector: Query vector
            limit: Number of results
            filter: Metadata filter
            **options: Additional options

        Returns:
            List of search results
        """
        tracking_id = self.progress_tracker.start_tracking(
            module="vector_store",
            submodule="QdrantStore",
            message=f"Searching for {limit} similar vectors in Qdrant",
        )

        try:
            if self.search_engine is None:
                self._ensure_default_collection(int(len(query_vector)))

            self.progress_tracker.update_tracking(
                tracking_id, message="Performing similarity search..."
            )
            results = self.search_engine.similarity_search(
                query_vector, limit, filter, **options
            )

            self.progress_tracker.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Found {len(results)} similar vectors",
            )
            return results
        except Exception as e:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(e)
            )
            raise

    def get_vector(self, vector_id: str) -> Optional[np.ndarray]:
        """Get vector by ID."""
        if not QDRANT_AVAILABLE or not self._attach_existing_collection():
            return None
        
        try:
            results = self.client.retrieve(
                collection_name=self.collection.collection_name,
                ids=[vector_id],
                with_vectors=True,
                with_payload=False
            )
            if results and results[0].vector:
                return np.array(results[0].vector)
            return None
        except Exception as e:
            self.logger.warning(f"Failed to get vector {vector_id}: {e}")
            return None

    def get_metadata(self, vector_id: str) -> Optional[Dict[str, Any]]:
        """Get metadata by ID."""
        if not QDRANT_AVAILABLE or not self._attach_existing_collection():
            return None
            
        try:
            results = self.client.retrieve(
                collection_name=self.collection.collection_name,
                ids=[vector_id],
                with_vectors=False,
                with_payload=True
            )
            if results and results[0].payload is not None:
                return results[0].payload
            return None
        except Exception as e:
            self.logger.warning(f"Failed to get metadata for {vector_id}: {e}")
            return None

    def filter_by_metadata(
        self, filters: Dict[str, Any], limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Filter vectors by metadata using Qdrant payload filtering.

        Args:
            filters: Metadata filter criteria
            limit: Maximum number of results

        Returns:
            List of matching result dicts with 'id', 'metadata', and 'vector'
        """
        if (
            not QDRANT_AVAILABLE
            or not self._attach_existing_collection()
            or self.client is None
        ):
            return []

        conditions = []
        if filters:
            for key, value in filters.items():
                if isinstance(value, dict):
                    cond_kwargs = {}
                    if "min" in value and value["min"] is not None:
                        cond_kwargs["gte"] = value["min"]
                    if "max" in value and value["max"] is not None:
                        cond_kwargs["lte"] = value["max"]
                    if cond_kwargs:
                        conditions.append(
                            FieldCondition(key=key, range=Range(**cond_kwargs))
                        )
                elif isinstance(value, list):
                    conditions.append(
                        FieldCondition(key=key, match=MatchAny(any=value))
                    )
                else:
                    conditions.append(
                        FieldCondition(key=key, match=MatchValue(value=value))
                    )

        query_filter = Filter(must=conditions) if conditions else None

        try:
            records, _ = self.client.scroll(
                collection_name=self.collection.collection_name,
                scroll_filter=query_filter,
                limit=limit,
                with_payload=True,
                with_vectors=True,
            )
            return [self._record_to_result(rec) for rec in records]
        except Exception as e:
            self.logger.warning(f"Failed to scroll Qdrant points by metadata filter: {e}")
            return []

    @staticmethod
    def _record_to_result(rec: Any) -> Dict[str, Any]:
        return {
            "id": str(rec.id),
            "metadata": rec.payload or {},
            "vector": np.array(rec.vector) if rec.vector is not None else None,
        }

    def iter_all(self, batch_size: int = 500):
        """
        Iterate over every stored point using Qdrant's scroll cursor.

        Paginates by point-ID cursor rather than row offset, which is why this
        exists instead of scan_vectors(offset, limit). An integer offset is a
        point ID, not a rank.

        Assumes a single unnamed vector per point, as insert_vectors() and
        get_vector() already do. Named and multi-vector collections are not
        handled.

        Args:
            batch_size: Points to request per scroll call

        Yields:
            Result dicts with 'id', 'metadata', and 'vector', in scroll order

        Raises:
            ProcessingError: If the collection or client is not initialized, or
                if the cursor stops advancing before the scan completes.
        """
        if (
            not QDRANT_AVAILABLE
            or not self._attach_existing_collection()
            or self.client is None
        ):
            raise ProcessingError(
                "Collection not initialized. Call create_collection() or get_collection() first."
            )

        next_offset = None
        last_offset = object()
        while True:
            records, next_offset = self.client.scroll(
                collection_name=self.collection.collection_name,
                limit=batch_size,
                offset=next_offset,
                with_payload=True,
                with_vectors=True,
            )

            for rec in records:
                yield self._record_to_result(rec)

            # A final page can carry records alongside a null cursor, so they
            # are yielded above before stopping. Passing offset=None back to
            # scroll() would restart from the beginning, not continue.
            if next_offset is None:
                return

            # An empty page with a live cursor isn't necessarily truncation —
            # a batch window that lands entirely on deleted points comes back
            # this way too, and there's more to scan past it. Only treat it as
            # stuck if the cursor itself stops moving.
            if not records and next_offset == last_offset:
                raise ProcessingError(
                    "Qdrant scroll cursor stopped advancing without reaching "
                    "the end of the collection, so the scan cannot complete."
                )
            last_offset = next_offset

    def count(self) -> int:
        """
        Return the exact number of points in the collection.

        Backs VectorStore.count(), which VectorManager statistics and
        maintenance depend on. Uses Qdrant's exact count rather than the
        approximate ``points_count`` that get_stats() reports.

        Returns:
            Number of points stored in the collection

        Raises:
            ProcessingError: If the collection does not exist or cannot be
                reached, or if the count request fails. A missing collection
                is not reported as zero, so an empty store and an
                unavailable one stay distinguishable.
        """
        if (
            not QDRANT_AVAILABLE
            or not self._attach_existing_collection()
            or self.client is None
        ):
            raise ProcessingError(
                "Collection not initialized. Call create_collection() or get_collection() first."
            )

        try:
            result = self.client.count(
                collection_name=self.collection.collection_name, exact=True
            )
        except Exception as e:
            raise ProcessingError(f"Failed to count points: {str(e)}") from e
        return int(result.count)

    def update(
        self,
        ids: List[Union[str, int]],
        vectors: Optional[Union[List[np.ndarray], np.ndarray]] = None,
        metadata: Optional[List[Dict[str, Any]]] = None,
        **options,
    ) -> List[Union[str, int]]:
        """
        Update existing points in place.

        Follows PgVectorStore.update(): only points that already exist are
        changed. An upsert would create a point for an unknown ID, so the
        IDs are looked up first and unknown ones are skipped. New vectors go
        through Qdrant's update_vectors(), which keeps the payload. New
        metadata replaces the payload, as pgvector replaces its metadata
        column. A repeated ID is applied once with its last values, the same
        end state pgvector's row-by-row UPDATE leaves.

        IDs are matched in the form the iteration methods emit them, so the
        string ``"1"`` from iter_all()/iter_vectors() updates integer point 1.

        Not atomic: all changes go out as one ``batch_update_points()``
        request (the vector update first, then one payload overwrite per
        point), but Qdrant has no multi-operation transactions and applies a
        batch operation by operation. If it fails midway, the operations
        before the failure stay applied, so an update with both vectors and
        metadata can leave some points changed and others not. PgVectorStore
        runs its updates in one database transaction and rolls back instead.
        Repeating the same call is safe, since every operation sets absolute
        values.

        Args:
            ids: Point IDs to update
            vectors: Optional new vectors, one per ID
            metadata: Optional new metadata, one per ID
            **options: Passed to ``batch_update_points()`` (e.g. ``wait``)

        Returns:
            IDs that matched an existing point, as the caller gave them, in
            request order and without duplicates. Unknown IDs, and values
            that cannot be Qdrant point IDs, are omitted. An empty request
            returns an empty list.

        Raises:
            ValidationError: If neither vectors nor metadata is given, or a
                length does not match ``ids``
            ProcessingError: If the collection does not exist or a Qdrant
                call fails. A failed batch may be partly applied.
        """
        if not ids:
            return []

        if vectors is None and metadata is None:
            raise ValidationError(
                "Either vectors or metadata must be provided for update"
            )

        if vectors is not None:
            if isinstance(vectors, np.ndarray):
                vectors = [vectors[i] for i in range(len(vectors))]
            if len(vectors) != len(ids):
                raise ValidationError("Vectors length must match IDs length")

        if metadata is not None and len(metadata) != len(ids):
            raise ValidationError("Metadata length must match IDs length")

        if (
            not QDRANT_AVAILABLE
            or not self._attach_existing_collection()
            or self.client is None
        ):
            raise ProcessingError(
                "Collection not initialized. Call create_collection() or get_collection() first."
            )

        keys = [self._point_key(point_id) for point_id in ids]
        lookup = [key for key in dict.fromkeys(keys) if key is not None]
        if not lookup:
            return []

        collection_name = self.collection.collection_name
        try:
            records = self.client.retrieve(
                collection_name=collection_name,
                ids=lookup,
                with_payload=False,
                with_vectors=False,
            )
        except Exception as e:
            raise ProcessingError(
                f"Failed to look up points for update: {str(e)}"
            ) from e
        existing = {self._point_key(rec.id) for rec in records}

        # key -> index of the last request entry for that point
        latest: Dict[Union[str, int], int] = {}
        confirmed: List[Union[str, int]] = []
        for i, (point_id, key) in enumerate(zip(ids, keys)):
            if key is None or key not in existing:
                continue
            if key not in latest:
                confirmed.append(point_id)
            latest[key] = i

        if not latest:
            return []

        try:
            operations: List[Any] = []
            if vectors is not None:
                points = []
                for key, i in latest.items():
                    vector = vectors[i]
                    if isinstance(vector, np.ndarray):
                        vector = vector.tolist()
                    points.append(PointVectors(id=key, vector=list(vector)))
                operations.append(
                    UpdateVectorsOperation(update_vectors=UpdateVectors(points=points))
                )
            if metadata is not None:
                for key, i in latest.items():
                    operations.append(
                        OverwritePayloadOperation(
                            overwrite_payload=SetPayload(
                                payload=metadata[i] or {}, points=[key]
                            )
                        )
                    )
        except Exception as e:
            raise ProcessingError(f"Failed to update points: {str(e)}") from e

        try:
            self.client.batch_update_points(
                collection_name=collection_name,
                update_operations=operations,
                **options,
            )
        except Exception as e:
            raise ProcessingError(
                "Failed to update points: Qdrant applies a batch without a "
                "transaction, so part of the update may already be applied "
                f"({str(e)})"
            ) from e

        self.logger.info(f"Updated {len(confirmed)} of {len(ids)} points")
        return confirmed

    def delete_vectors(
        self, point_ids: List[Union[str, int]], **options
    ) -> Dict[str, Any]:
        """
        Delete vectors from collection.

        Args:
            point_ids: Point IDs to delete
            **options: Additional options

        Returns:
            Delete response
        """
        if not self._attach_existing_collection():
            raise ProcessingError(
                "Collection not initialized. Call create_collection() or get_collection() first."
            )

        return self.collection.delete_points(point_ids, **options)

    def get_stats(self, collection_name: Optional[str] = None) -> Dict[str, Any]:
        """Get collection statistics."""
        if self.collection is None and collection_name:
            self.get_collection(collection_name)

        if not self._attach_existing_collection():
            raise ProcessingError(
                "Collection not initialized. Call create_collection() or get_collection() first."
            )

        try:
            collection_info = self.client.get_collection(
                self.collection.collection_name
            )
            # vectors_count was removed in qdrant-client 1.16.0.
            # When it is absent, only infer the total from points_count if we
            # can confirm the collection uses a single unnamed vector per point
            # (VectorParams). Named/multi-vector collections (dict of VectorParams)
            # have an unknown multiplier, so return None rather than a wrong value.
            # get_collection() accepts externally-created collections without schema
            # validation, so the schema must be inspected at stats time.
            vectors_count_fallback: Optional[int]
            try:
                vectors_cfg = collection_info.config.params.vectors
                vectors_count_fallback = (
                    collection_info.points_count
                    if QDRANT_AVAILABLE and isinstance(vectors_cfg, VectorParams)
                    else None
                )
            except Exception:
                vectors_count_fallback = None

            return {
                "points_count": collection_info.points_count,
                "vectors_count": getattr(
                    collection_info,
                    "vectors_count",
                    vectors_count_fallback,
                ),
                "status": str(collection_info.status)
                if hasattr(collection_info, "status")
                else "unknown",
            }
        except Exception as e:
            self.logger.warning(f"Failed to get stats: {str(e)}")
            return {"status": "unknown"}
