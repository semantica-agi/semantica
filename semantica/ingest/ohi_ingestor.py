"""OHI ontology catalog ingestion.

Loads an ontology release published in the `OHI catalog <https://ohi.dev>`_
by reference, verifies the downloaded artifact against the catalog's size and
SHA-256, and parses it with :class:`~semantica.ingest.OntologyIngestor`.

The catalog is free and open; no account or API key is needed. A release is
immutable once published, so ``namespace/name@version`` identifies exact
ontology bytes.

Key features:
    - Reference resolution (latest release, exact version, or revision)
    - Catalog search returning ``namespace/name@version`` references
    - Size and SHA-256 verification before parsing
    - Downloads restricted to HTTPS URLs on ``api.ohi.dev``

Optional dependency:
    Install ``ohi-sdk`` before using this module::

        pip install "semantica[ingest-ohi]"

    The module itself imports cleanly without the SDK; ``OhiIngestor`` raises
    an ``ImportError`` naming the extra when it is constructed without it.

Example usage:
    >>> from semantica.ingest import OhiIngestor
    >>> ingestor = OhiIngestor()
    >>> ingestor.search("provenance")[0]["reference"]
    'w3c/prov-o@2013'
    >>> ontology = ingestor.ingest_ontology("w3c/prov-o@2013")
    >>> ontology.metadata["ohi"]["artifact"]["sha256"]
    '7d203989f67b...'
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, NoReturn, Optional
from urllib.parse import urlsplit

from ..utils.exceptions import ProcessingError, ValidationError
from ..utils.logging import get_logger
from ..utils.progress_tracker import get_progress_tracker
from .ontology_ingestor import OntologyData, OntologyIngestor

try:
    import ohi as _ohi
    from ohi import CatalogClient, CatalogException, SearchRequest

    OHI_AVAILABLE = True
except (ImportError, OSError):
    _ohi = None
    CatalogClient = None  # type: ignore[assignment,misc]
    CatalogException = None  # type: ignore[assignment,misc]
    SearchRequest = None  # type: ignore[assignment,misc]
    OHI_AVAILABLE = False

__all__ = ["OhiIngestor"]

_logger = get_logger("ohi_ingestor")

_OHI_HOST = "api.ohi.dev"

# ``namespace/name`` or ``namespace/name@version``; versions may contain
# dots, dashes, and revision suffixes such as ``1.0-revision-2026-12-01``.
_REFERENCE_RE = re.compile(r"^[^\s/@]+/[^\s/@]+(?:@[^\s/@]+)?$")

# Artifact formats that OntologyIngestor can parse, mapped to the rdflib
# format name. LinkML/YAML and SHACL artifacts are not ontologies and are not
# selected automatically.
_FORMAT_TO_RDFLIB = {
    "owl-turtle": "turtle",
    "rdfs-turtle": "turtle",
    "owl-rdfxml": "xml",
}
_DEFAULT_FORMAT_ORDER = ("owl-turtle", "rdfs-turtle", "owl-rdfxml")
_FORMAT_SUFFIX = {"turtle": ".ttl", "xml": ".owl"}

_CATALOG_ERRORS: tuple[type[BaseException], ...] = (
    (CatalogException,) if OHI_AVAILABLE else ()
)


class OhiIngestor:
    """Ingest ontology releases from the OHI catalog.

    Args:
        client: Optional catalog client. It must provide the
            ``search(request)``, ``inspect(reference)``, and ``get(url)``
            methods of :class:`ohi.CatalogClient`; supplying one keeps tests
            and callers off the network.
        config: Optional configuration dictionary.
        **kwargs: Additional configuration parameters. ``timeout_ms`` sets
            the catalog request timeout.

    Raises:
        ImportError: When ``ohi-sdk`` is not installed and no ``client`` is
            supplied.
    """

    def __init__(
        self,
        client: Optional[Any] = None,
        config: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        self.logger = _logger
        self.progress = get_progress_tracker()
        self.config: Dict[str, Any] = dict(config or {})
        self.config.update(kwargs)

        if client is not None:
            self.client = client
            return

        if not OHI_AVAILABLE:
            raise ImportError(
                "OHI ingestion requires optional dependency 'ohi-sdk'. "
                "Install it with: pip install 'semantica[ingest-ohi]'"
            )

        timeout_ms = self.config.get("timeout_ms")
        catalog_config = None
        if timeout_ms is not None:
            try:
                timeout_ms = int(timeout_ms)
            except (TypeError, ValueError) as exc:
                raise ValidationError("timeout_ms must be an integer") from exc
            if timeout_ms < 1:
                raise ValidationError("timeout_ms must be positive")
            catalog_config = _ohi.CatalogConfig(timeout_ms=timeout_ms)
        self.client = CatalogClient(catalog_config)

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        page: int = 1,
        all_releases: bool = False,
    ) -> List[Dict[str, Any]]:
        """Search the catalog for published ontologies.

        Args:
            query: Text query over the catalog's indexed fields. Use ``"*"``
                to browse.
            limit: Maximum number of hits to return (1-250).
            page: One-based result page.
            all_releases: Search every release instead of each ontology's
                latest version.

        Returns:
            A list of hit dictionaries. Each contains ``reference`` (a value
            accepted by :meth:`ingest_ontology`), catalog metadata, and the
            artifact formats available for that release.
        """
        query = (query or "").strip()
        if not query:
            raise ValidationError("query must be a non-empty string")
        if not 1 <= limit <= 250:
            raise ValidationError("limit must be between 1 and 250")
        if page < 1:
            raise ValidationError("page must be at least 1")

        request = SearchRequest(
            q=query,
            per_page=limit,
            page=page,
            all_releases=all_releases,
        )
        try:
            result = self.client.search(request)
        except _CATALOG_ERRORS as exc:
            self._raise_catalog_error(exc, "search", query)
        return [self._hit_to_dict(hit) for hit in result.hits]

    def ingest_ontology(
        self,
        reference: str,
        *,
        format: Optional[str] = None,
    ) -> OntologyData:
        """Load and parse an ontology release from the catalog.

        Args:
            reference: ``namespace/name`` (latest release) or
                ``namespace/name@version`` (a specific release or revision).
            format: Optional artifact format to choose. One of
                ``owl-turtle``, ``rdfs-turtle``, or ``owl-rdfxml``. By default
                Turtle is preferred, then RDF/XML.

        Returns:
            The parsed :class:`OntologyData`. ``source_path`` is the immutable
            artifact URL, and ``metadata["ohi"]`` carries the catalog release
            details, including the verified artifact hash.

        Raises:
            ValidationError: When the reference or format is invalid, no
                supported artifact exists, the artifact URL is not on
                ``api.ohi.dev``, or the downloaded bytes do not match the
                catalog's size or SHA-256.
            ProcessingError: When the catalog cannot be reached, the
                download fails, or the RDF cannot be parsed.
        """
        reference = (reference or "").strip()
        if not _REFERENCE_RE.fullmatch(reference):
            raise ValidationError(
                "OHI reference must look like 'namespace/name' or "
                "'namespace/name@version'"
            )

        expected_format = None
        if format is not None:
            expected_format = str(format).strip().lower()
            if expected_format not in _FORMAT_TO_RDFLIB:
                supported = ", ".join(sorted(_FORMAT_TO_RDFLIB))
                raise ValidationError(
                    f"Unsupported OHI artifact format {format!r}; "
                    f"expected one of: {supported}"
                )

        tracking_id = self.progress.start_tracking(
            file=reference,
            module="ingest",
            submodule="OhiIngestor",
            message=f"OHI: {reference}",
        )

        try:
            try:
                publication = self.client.inspect(reference)
            except _CATALOG_ERRORS as exc:
                self._raise_catalog_error(exc, "resolve", reference)

            artifact = self._select_artifact(publication, expected_format)
            artifact_url = artifact.url
            self._validate_artifact_url(artifact_url)

            self.progress.update_tracking(
                tracking_id, message="Downloading ontology artifact..."
            )
            try:
                payload = self.client.get(artifact_url)
            except _CATALOG_ERRORS as exc:
                self._raise_catalog_error(exc, "download", artifact_url)
            payload = bytes(payload)

            self._verify_artifact(payload, artifact, artifact_url)

            rdf_format = _FORMAT_TO_RDFLIB[self._artifact_format(artifact)]
            self.progress.update_tracking(tracking_id, message="Parsing RDF graph...")
            with TemporaryDirectory(prefix="semantica-ohi-") as tmpdir:
                path = Path(tmpdir) / f"ontology{_FORMAT_SUFFIX[rdf_format]}"
                path.write_bytes(payload)
                ontology = OntologyIngestor().ingest_ontology(path, format=rdf_format)

            ontology.source_path = artifact_url
            ontology.data.setdefault("metadata", {})["source_path"] = artifact_url
            ontology.metadata["ohi"] = self._publication_metadata(
                reference, publication, artifact
            )

            self.progress.stop_tracking(
                tracking_id,
                status="completed",
                message=f"Successfully loaded OHI ontology {reference}",
            )
            return ontology

        except Exception as exc:
            self.progress.stop_tracking(tracking_id, status="failed", message=str(exc))
            raise

    @staticmethod
    def _artifact_format(artifact: Any) -> str:
        value = getattr(artifact, "format", "")
        return str(getattr(value, "value", value))

    def _select_artifact(
        self,
        publication: Any,
        expected_format: Optional[str],
    ) -> Any:
        by_format: Dict[str, List[Any]] = {}
        for artifact in getattr(publication, "artifacts", ()) or ():
            by_format.setdefault(self._artifact_format(artifact), []).append(artifact)

        order = (expected_format,) if expected_format else _DEFAULT_FORMAT_ORDER
        for artifact_format in order:
            artifacts = by_format.get(artifact_format)
            if artifacts:
                return artifacts[0]

        available = ", ".join(sorted(by_format)) or "none"
        base_url = getattr(publication, "base_url", "")
        raise ValidationError(
            f"OHI publication {base_url!r} has no supported RDF artifact; "
            f"available formats: {available}"
        )

    @staticmethod
    def _validate_artifact_url(url: str) -> None:
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as exc:
            raise ValidationError(f"Invalid OHI artifact URL: {url!r}") from exc

        if (
            parts.scheme != "https"
            or parts.hostname != _OHI_HOST
            or port not in (None, 443)
            or parts.username is not None
            or parts.password is not None
        ):
            raise ValidationError(
                "OHI artifact URL must be an HTTPS URL on " f"{_OHI_HOST}: {url!r}"
            )

    @staticmethod
    def _verify_artifact(payload: bytes, artifact: Any, url: str) -> None:
        expected_size = int(artifact.size_bytes)
        if len(payload) != expected_size:
            raise ValidationError(
                f"OHI artifact size mismatch for {url}: "
                f"expected {expected_size} bytes, got {len(payload)}"
            )

        expected_hash = str(artifact.sha256).lower()
        actual_hash = hashlib.sha256(payload).hexdigest()
        if actual_hash != expected_hash:
            raise ValidationError(
                f"OHI artifact SHA-256 mismatch for {url}: "
                f"expected {expected_hash}, got {actual_hash}"
            )

    def _hit_to_dict(self, hit: Any) -> Dict[str, Any]:
        reference = f"{hit.namespace}/{hit.name}@{hit.version}"
        return {
            "reference": reference,
            "namespace": hit.namespace,
            "name": hit.name,
            "version": hit.version,
            "title": hit.title,
            "description": hit.description,
            "base_url": hit.base_url,
            "formats": [str(getattr(fmt, "value", fmt)) for fmt in hit.formats],
            "licenses": list(hit.licenses),
            "keywords": list(hit.keywords),
            "published_at": _json_datetime(hit.published_at),
        }

    def _publication_metadata(
        self,
        reference: str,
        publication: Any,
        artifact: Any,
    ) -> Dict[str, Any]:
        artifact_format = self._artifact_format(artifact)
        origin = getattr(artifact, "origin", None)
        return {
            "reference": reference,
            "base_url": publication.base_url,
            "namespace": publication.namespace,
            "name": publication.name,
            "version": publication.version,
            "title": publication.title,
            "description": publication.description,
            "published_at": _json_datetime(publication.published_at),
            "licenses": list(publication.licenses),
            "keywords": list(publication.keywords),
            "original_sources": list(publication.original_sources),
            "dependencies": [
                dependency.base_url for dependency in publication.dependencies
            ],
            "artifact": {
                "format": artifact_format,
                "rdf_format": _FORMAT_TO_RDFLIB[artifact_format],
                "origin": str(getattr(origin, "value", origin)),
                "url": artifact.url,
                "sha256": artifact.sha256,
                "size_bytes": int(artifact.size_bytes),
            },
        }

    def _raise_catalog_error(
        self,
        exc: BaseException,
        operation: str,
        subject: str,
    ) -> NoReturn:
        error = getattr(exc, "error", None)
        code = getattr(getattr(error, "code", None), "value", None)
        status = getattr(error, "status", None)
        detail = getattr(error, "message", None) or str(exc)
        message = (
            f"OHI catalog {operation} failed for {subject!r}: "
            f"{code or 'CATALOG_ERROR'}: {detail}"
        )

        if code == "INVALID_INPUT" or status in (404, 410):
            raise ValidationError(message) from exc
        raise ProcessingError(message) from exc


def _json_datetime(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)
