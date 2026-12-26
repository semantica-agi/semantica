"""
Semantic Chunker Module

This module provides meaning-based document splitting using spaCy and other
NLP libraries for optimal semantic boundaries, preserving sentence and
paragraph coherence.

Key Features:
    - Semantic boundary detection using NLP
    - Sentence-aware chunking
    - Paragraph preservation
    - Configurable chunk size and overlap
    - spaCy integration with fallback
    - Metadata tracking (sentence count, token count)

Main Classes:
    - SemanticChunker: Main semantic chunking coordinator
    - Chunk: Chunk representation dataclass

Example Usage:
    >>> from semantica.split import SemanticChunker
    >>> chunker = SemanticChunker(chunk_size=1000, chunk_overlap=200)
    >>> chunks = chunker.chunk(text)
    >>> sentence_chunks = chunker.chunk_by_sentences(text, max_sentences=5)

Author: Semantica Contributors
License: MIT
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..utils.exceptions import ProcessingError, ValidationError
from ..utils.helpers import safe_import
from ..utils.logging import get_logger
from ..utils.progress_tracker import get_progress_tracker


_, SPACY_AVAILABLE = safe_import("spacy")


@dataclass
class Chunk:
    """Chunk representation."""
    text: str
    start_index: int
    end_index: int
    metadata: Dict[str, Any] = field(default_factory=dict)
    id: Optional[str] = None


class SemanticChunker:
    """Semantic chunker for meaning-based splitting."""

    def __init__(self, **config):
        """
        Initialize semantic chunker.

        Args:
            **config: Configuration options:
                - model: spaCy model name (default: "en_core_web_sm")
                - chunk_size: Maximum chunk size in characters (default: 1000).
                  Only a single sentence or paragraph longer than this can
                  produce a larger chunk.
                - chunk_overlap: Maximum characters repeated from the end of the
                  previous chunk; reduced when the next chunk would otherwise
                  exceed chunk_size. Must be less than chunk_size (default: 200,
                  or chunk_size // 5 when chunk_size is 200 or less).
                - language: Language code

        Raises:
            ValidationError: If chunk_size is not positive, or chunk_overlap is
                negative or not less than chunk_size.
        """
        self.logger = get_logger("semantic_chunker")
        self.config = config

        self.chunk_size = config.get("chunk_size", 1000)
        self.chunk_overlap = config.get("chunk_overlap")
        if self.chunk_overlap is None:
            # The usual default of 200 is not a valid overlap for small chunks.
            self.chunk_overlap = 200 if self.chunk_size > 200 else self.chunk_size // 5

        if self.chunk_size <= 0:
            raise ValidationError("chunk_size must be positive")
        if self.chunk_overlap < 0:
            raise ValidationError("chunk_overlap must be non-negative")
        if self.chunk_overlap >= self.chunk_size:
            raise ValidationError("chunk_overlap must be less than chunk_size")

        self.language = config.get("language", "en")
        self.progress_tracker = get_progress_tracker()
        # Ensure progress tracker is enabled
        if not self.progress_tracker.enabled:
            self.progress_tracker.enabled = True

        # Initialize spaCy model if available
        self.nlp = None
        if SPACY_AVAILABLE:
            model_name = config.get("model", "en_core_web_sm")
            try:
                from ..semantic_extract.methods import load_spacy_model
                self.nlp = load_spacy_model(model_name)
            except OSError:
                self.logger.warning(
                    f"spaCy model {model_name} not found. Using fallback chunking."
                )
            except Exception:
                self.logger.warning(
                    "spaCy model %s failed to initialize and will be disabled "
                    "for this chunker instance. Using fallback chunking.",
                    model_name,
                    exc_info=True,
                )

    def chunk(self, text: str, **options) -> List[Chunk]:
        """
        Split text into semantic chunks.

        Args:
            text: Input text to chunk
            **options: Chunking options:
                - preserve_sentences: Preserve sentence boundaries (default: True)
                - preserve_paragraphs: Preserve paragraph boundaries (default: True)

        Returns:
            list: List of chunks
        """
        tracking_id = self.progress_tracker.start_tracking(
            module="split",
            submodule="SemanticChunker",
            message="Splitting text into semantic chunks",
        )

        try:
            if not text:
                self.progress_tracker.stop_tracking(
                    tracking_id, status="completed", message="No text provided"
                )
                return []

            # Use spaCy if available
            if self.nlp:
                self.progress_tracker.update_tracking(
                    tracking_id, message="Chunking with spaCy..."
                )
                chunks = self._chunk_with_spacy(text, **options)
            else:
                self.progress_tracker.update_tracking(
                    tracking_id, message="Chunking with fallback method..."
                )
                chunks = self._chunk_fallback(text, **options)

            self.progress_tracker.stop_tracking(
                tracking_id, status="completed", message=f"Created {len(chunks)} chunks"
            )
            return chunks

        except Exception as e:
            self.progress_tracker.stop_tracking(
                tracking_id, status="failed", message=str(e)
            )
            raise

    @staticmethod
    def _strip_span(text: str, start: int, end: int) -> Tuple[int, int]:
        """Trim leading and trailing whitespace indices from a text span."""
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        return start, end

    @classmethod
    def _split_spans(
        cls, text: str, separator_pattern: str
    ) -> List[Tuple[int, int]]:
        """Split text by regex separator pattern into stripped (start, end) spans."""
        spans: List[Tuple[int, int]] = []
        cursor = 0
        for match in re.finditer(separator_pattern, text):
            start, end = cls._strip_span(text, cursor, match.start())
            if start < end:
                spans.append((start, end))
            cursor = match.end()
        start, end = cls._strip_span(text, cursor, len(text))
        if start < end:
            spans.append((start, end))
        return spans

    def _spacy_sentence_spans(
        self, text: str, doc: Any
    ) -> List[Tuple[int, int]]:
        """Extract stripped (start, end) character spans from spaCy sentences."""
        spans: List[Tuple[int, int]] = []
        cursor = 0
        for sent in doc.sents:
            sent_text = sent.text
            start_char = getattr(sent, "start_char", None)
            end_char = getattr(sent, "end_char", None)
            if (
                isinstance(start_char, int)
                and isinstance(end_char, int)
                and 0 <= start_char <= end_char <= len(text)
                and text[start_char:end_char] == sent_text
            ):
                raw_start, raw_end = start_char, end_char
            else:
                stripped = sent_text.strip()
                if not stripped:
                    continue
                found = text.find(stripped, cursor)
                if found < 0:
                    continue
                raw_start, raw_end = found, found + len(stripped)

            start, end = self._strip_span(text, raw_start, raw_end)
            if start < end:
                spans.append((start, end))
                cursor = end
        return spans

    def _group_spans_with_overlap(
        self,
        text: str,
        spans: List[Tuple[int, int]],
        metadata_fn: Any,
    ) -> List[Chunk]:
        """
        Group contiguous (start, end) spans up to chunk_size with overlap.

        The overlap is trimmed so that it fits in chunk_size together with the
        incoming span. Only a single span longer than chunk_size can exceed it.
        """
        chunks: List[Chunk] = []
        group_start: Optional[int] = None
        group_end = 0

        def emit_chunk(raw_start: int, raw_end: int) -> Tuple[int, int]:
            start, end = self._strip_span(text, raw_start, raw_end)
            if start < end:
                chunk_text = text[start:end]
                chunks.append(
                    Chunk(
                        text=chunk_text,
                        start_index=start,
                        end_index=end,
                        metadata=metadata_fn(chunk_text),
                    )
                )
            return start, end

        for span_start, span_end in spans:
            if group_start is None:
                group_start = span_start
                group_end = span_end
            elif span_end - group_start <= self.chunk_size:
                group_end = span_end
            else:
                emitted_start, emitted_end = emit_chunk(group_start, group_end)
                if self.chunk_overlap > 0 and emitted_start < emitted_end:
                    # The incoming span did not fit after emitted_start, so
                    # span_end - chunk_size is always past it: the overlap can
                    # never repeat the whole previous chunk.
                    overlap_start = max(
                        emitted_end - self.chunk_overlap,
                        span_end - self.chunk_size,
                    )
                    overlap_start, _ = self._strip_span(
                        text, overlap_start, emitted_end
                    )
                    group_start = (
                        overlap_start
                        if overlap_start < emitted_end
                        else span_start
                    )
                else:
                    group_start = span_start
                group_end = span_end

        if group_start is not None:
            emit_chunk(group_start, group_end)

        return chunks

    def _chunk_with_spacy(self, text: str, **options) -> List[Chunk]:
        """Chunk text using spaCy."""
        doc = self.nlp(text)
        sentence_spans = self._spacy_sentence_spans(text, doc)

        return self._group_spans_with_overlap(
            text,
            sentence_spans,
            lambda chunk_text: {
                "sentence_count": len(re.split(r"[.!?]+", chunk_text)),
                "token_count": len(self.nlp(chunk_text)),
            },
        )

    def _chunk_fallback(self, text: str, **options) -> List[Chunk]:
        """Fallback chunking without spaCy."""
        para_spans = self._split_spans(text, r"\n\n")

        return self._group_spans_with_overlap(
            text,
            para_spans,
            lambda chunk_text: {
                "paragraph_count": chunk_text.count("\n\n") + 1,
            },
        )

    def chunk_by_sentences(self, text: str, max_sentences: int = 5) -> List[Chunk]:
        """
        Chunk text by sentence boundaries.

        Args:
            text: Input text
            max_sentences: Maximum sentences per chunk

        Returns:
            list: List of chunks
        """
        if not text:
            return []

        sentence_spans = self._split_spans(text, r"(?<=[.!?])\s+")

        chunks: List[Chunk] = []
        current_spans: List[Tuple[int, int]] = []

        def append_sentence_chunk(spans: List[Tuple[int, int]]) -> None:
            chunk_start = spans[0][0]
            chunk_end = spans[-1][1]
            chunks.append(
                Chunk(
                    text=text[chunk_start:chunk_end],
                    start_index=chunk_start,
                    end_index=chunk_end,
                    metadata={"sentence_count": len(spans)},
                )
            )

        for span in sentence_spans:
            current_spans.append(span)

            if len(current_spans) >= max_sentences:
                append_sentence_chunk(current_spans)
                current_spans = []

        if current_spans:
            append_sentence_chunk(current_spans)

        return chunks
