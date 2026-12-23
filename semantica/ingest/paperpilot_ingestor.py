"""
PaperPilot Ingestion Module

This module provides document ingestion capabilities powered by PaperPilot
(``usepaperpilot``), enabling conversion of PDF, DOCX, PPTX, XLSX, HTML, and
other documents into Markdown or RAG-ready chunks.

Key Features:
    - Lazy ``paperpilot`` import with clear installation guidance
    - Markdown conversion via ``paperpilot.document_to_markdown``
    - RAG chunking via ``paperpilot.chunk_rag``
    - Single-file and directory ingestion interfaces

Main Classes:
    - PaperPilotIngestor: Main PaperPilot ingestion class
    - PaperPilotData: Data representation for PaperPilot ingestion

Example Usage:
    >>> from semantica.ingest import PaperPilotIngestor
    >>> ingestor = PaperPilotIngestor()
    >>> doc = ingestor.ingest_file("paper.pdf", mode="markdown")
    >>> chunks = ingestor.ingest_file("paper.pdf", mode="chunks")
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from ..utils.exceptions import ProcessingError, ValidationError
from ..utils.logging import get_logger
from ..utils.progress_tracker import get_progress_tracker


@dataclass
class PaperPilotData:
    """Data representation for PaperPilot ingestion results.

    Attributes:
        source: Path to the ingested source file.
        mode: Ingestion mode used (``"markdown"`` or ``"chunks"``).
        content: Markdown string when ``mode="markdown"``, or ``None``.
        chunks: List of chunk objects/dicts when ``mode="chunks"``, or ``None``.
        metadata: Additional metadata about the ingested document.
        ingested_at: Timestamp when the document was ingested.
    """

    source: str
    mode: str
    content: Optional[str] = None
    chunks: Optional[List[Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    ingested_at: datetime = field(default_factory=datetime.now)


class PaperPilotIngestor:
    """PaperPilot ingestion handler.

    This class provides document ingestion using ``usepaperpilot``, supporting
    both Markdown extraction and RAG chunking for individual files and
    directories.

    Example Usage:
        >>> ingestor = PaperPilotIngestor()
        >>> data = ingestor.ingest_file("document.pdf", mode="markdown")
        >>> dir_data = ingestor.ingest_directory("./docs", mode="chunks")
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs: Any):
        """Initialize PaperPilot ingestor.

        Args:
            config: Optional PaperPilot ingestion configuration dictionary.
            **kwargs: Additional configuration parameters merged into config.
        """
        self.logger = get_logger("paperpilot_ingestor")
        self.config: Dict[str, Any] = config or {}
        self.config.update(kwargs)

        self.progress_tracker = get_progress_tracker()

        self.logger.debug("PaperPilot ingestor initialized")

    @staticmethod
    def _import_paperpilot() -> Any:
        """Lazily import ``paperpilot`` and raise a helpful error if missing.

        Returns:
            The imported ``paperpilot`` module.

        Raises:
            ImportError: If ``paperpilot`` is not installed.
        """
        try:
            import paperpilot

            return paperpilot
        except ImportError as exc:
            raise ImportError(
                "paperpilot is required for PaperPilotIngestor. "
                "Install it with: pip install usepaperpilot"
            ) from exc

    def ingest_file(
        self,
        file_path: Union[str, Path],
        mode: str = "markdown",
        format: Optional[str] = None,
        max_tokens: int = 512,
        overlap: int = 50,
        page_chunks: bool = False,
        **options: Any,
    ) -> PaperPilotData:
        """Ingest a single document file using PaperPilot.

        Args:
            file_path: Path to the document file to ingest.
            mode: Ingestion mode, either ``"markdown"`` or ``"chunks"``.
            format: Optional explicit format hint (e.g., ``"pdf"``, ``"docx"``).
                If ``None``, PaperPilot infers the format from the file.
            max_tokens: Maximum tokens per chunk when ``mode="chunks"``.
            overlap: Token overlap between chunks when ``mode="chunks"``.
            page_chunks: Whether to return per-page chunks in markdown mode.
            **options: Additional options recorded in metadata.

        Returns:
            PaperPilotData: Ingested document representation.

        Raises:
            ImportError: If ``usepaperpilot`` is not installed.
            ValidationError: If ``file_path`` does not exist, is not a file,
                or ``mode`` is invalid.
            ProcessingError: If PaperPilot fails to process the document.
        """
        if mode not in ("markdown", "chunks"):
            raise ValidationError(
                f"Unsupported mode '{mode}'. Expected 'markdown' or 'chunks'."
            )

        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise ValidationError(f"File not found: {path}")

        max_bytes = 100 * 1024 * 1024
        if path.stat().st_size > max_bytes:
            raise ValidationError(
                f"File '{path}' exceeds maximum allowed size of {max_bytes} bytes."
            )

        sensitive_tokens = ("api_key", "token", "secret", "password", "credential", "auth")
        safe_options = {
            k: v
            for k, v in options.items()
            if not any(tok in k.lower() for tok in sensitive_tokens)
        }

        paperpilot = self._import_paperpilot()
        inferred_format = format or (path.suffix.lstrip(".").lower() or None)

        try:
            data = path.read_bytes()
            if mode == "markdown":
                result = paperpilot.document_to_markdown(
                    data, format=inferred_format, page_chunks=page_chunks
                )
                return PaperPilotData(
                    source=str(path),
                    mode=mode,
                    content=result if isinstance(result, str) else None,
                    chunks=result if isinstance(result, list) else None,
                    metadata={
                        "format": inferred_format,
                        "page_chunks": page_chunks,
                        "size_bytes": len(data),
                        **safe_options,
                    },
                )
            else:
                chunks = paperpilot.chunk_rag(
                    data,
                    max_tokens=max_tokens,
                    overlap=overlap,
                    format=inferred_format,
                )
                return PaperPilotData(
                    source=str(path),
                    mode=mode,
                    chunks=list(chunks) if chunks is not None else [],
                    metadata={
                        "format": inferred_format,
                        "max_tokens": max_tokens,
                        "overlap": overlap,
                        "size_bytes": len(data),
                        **safe_options,
                    },
                )
        except (ValidationError, ImportError):
            raise
        except Exception as exc:
            raise ProcessingError(
                f"Failed to ingest file '{path}' with PaperPilot: {exc}"
            ) from exc

    def ingest_directory(
        self,
        directory_path: Union[str, Path],
        mode: str = "markdown",
        recursive: bool = False,
        extensions: Optional[List[str]] = None,
        **options: Any,
    ) -> List[PaperPilotData]:
        """Ingest all matching files in a directory using PaperPilot.

        Args:
            directory_path: Path to the directory to scan.
            mode: Ingestion mode, either ``"markdown"`` or ``"chunks"``.
            recursive: Whether to search subdirectories recursively.
            extensions: Optional list of file extensions to include
                (e.g., ``[".pdf", ".docx"]``). Case-insensitive.
            **options: Additional keyword arguments forwarded to
                :meth:`ingest_file`.

        Returns:
            List[PaperPilotData]: List of ingested document representations.

        Raises:
            ImportError: If ``usepaperpilot`` is not installed.
            ValidationError: If ``directory_path`` does not exist or is not a
                directory.
        """
        dir_path = Path(directory_path)
        if not dir_path.exists() or not dir_path.is_dir():
            raise ValidationError(f"Directory not found: {dir_path}")

        default_exts = {
            ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm",
            ".epub", ".csv", ".json", ".md", ".txt", ".xml",
            ".png", ".jpg", ".jpeg", ".webp", ".tiff",
        }
        normalized_exts = (
            {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions}
            if extensions is not None
            else default_exts
        )

        iterator = dir_path.rglob("*") if recursive else dir_path.iterdir()
        files = sorted(
            p
            for p in iterator
            if p.is_file() and p.suffix.lower() in normalized_exts
        )

        results: List[PaperPilotData] = []
        for file_path in files:
            try:
                results.append(self.ingest_file(file_path, mode=mode, **options))
            except (ProcessingError, ValidationError) as exc:
                self.logger.warning("Skipping '%s': %s", file_path, exc)
        return results
