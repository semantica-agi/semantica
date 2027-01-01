"""Unit tests for PaperPilotIngestor."""

import builtins
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from semantica.ingest import PaperPilotData, PaperPilotIngestor
from semantica.utils.exceptions import ProcessingError, ValidationError


def _make_minimal_pdf(path: Path, text: str = "Hello PaperPilot") -> Path:
    """Create a minimal valid single-page PDF file for testing."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    header = b"%PDF-1.4\n"
    offsets = []
    body = bytearray()
    pos = len(header)
    for obj in objects:
        offsets.append(pos)
        body.extend(obj)
        pos += len(obj)

    xref_pos = pos
    xref = [f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")]
    for off in offsets:
        xref.append(f"{off:010d} 00000 n \n".encode("latin-1"))
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode("latin-1")

    path.write_bytes(header + bytes(body) + b"".join(xref) + trailer)
    return path


class TestPaperPilotIngestorUnit:
    """Mocked and validation tests for PaperPilotIngestor."""

    def test_missing_dependency_raises_clear_import_error(self, tmp_path, monkeypatch):
        pdf = tmp_path / "sample.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")

        ingestor = PaperPilotIngestor()
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "paperpilot":
                raise ImportError("No module named 'paperpilot'")
            return real_import(name, *args, **kwargs)

        monkeypatch.delitem(sys.modules, "paperpilot", raising=False)
        monkeypatch.setattr(builtins, "__import__", fake_import)

        with pytest.raises(ImportError, match="pip install usepaperpilot"):
            ingestor.ingest_file(pdf, mode="markdown")

    def test_invalid_mode_raises_validation_error(self, tmp_path):
        pdf = tmp_path / "sample.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")
        ingestor = PaperPilotIngestor()

        with pytest.raises(ValidationError, match="Unsupported mode"):
            ingestor.ingest_file(pdf, mode="invalid")

    def test_missing_file_raises_validation_error(self, tmp_path):
        ingestor = PaperPilotIngestor()
        with pytest.raises(ValidationError, match="File not found"):
            ingestor.ingest_file(tmp_path / "does_not_exist.pdf")

    def test_missing_directory_raises_validation_error(self, tmp_path):
        ingestor = PaperPilotIngestor()
        with pytest.raises(ValidationError, match="Directory not found"):
            ingestor.ingest_directory(tmp_path / "missing_dir")

    def test_ingest_file_markdown_mocked(self, tmp_path, monkeypatch):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(b"fake-pdf-bytes")

        mock_pp = SimpleNamespace(
            document_to_markdown=MagicMock(return_value="# Title\n\nBody"),
            chunk_rag=MagicMock(),
        )
        monkeypatch.setitem(sys.modules, "paperpilot", mock_pp)

        ingestor = PaperPilotIngestor()
        result = ingestor.ingest_file(pdf, mode="markdown")

        assert isinstance(result, PaperPilotData)
        assert result.mode == "markdown"
        assert result.content == "# Title\n\nBody"
        assert result.chunks is None
        assert result.metadata["format"] == "pdf"
        mock_pp.document_to_markdown.assert_called_once_with(
            b"fake-pdf-bytes", format="pdf", page_chunks=False
        )

    def test_ingest_file_chunks_mocked(self, tmp_path, monkeypatch):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(b"fake-pdf-bytes")

        mock_chunks = [{"text": "chunk 1"}, {"text": "chunk 2"}]
        mock_pp = SimpleNamespace(
            document_to_markdown=MagicMock(),
            chunk_rag=MagicMock(return_value=mock_chunks),
        )
        monkeypatch.setitem(sys.modules, "paperpilot", mock_pp)

        ingestor = PaperPilotIngestor()
        result = ingestor.ingest_file(pdf, mode="chunks", max_tokens=256, overlap=32)

        assert isinstance(result, PaperPilotData)
        assert result.mode == "chunks"
        assert result.content is None
        assert result.chunks == mock_chunks
        mock_pp.chunk_rag.assert_called_once_with(
            b"fake-pdf-bytes", max_tokens=256, overlap=32, format="pdf"
        )

    def test_ingest_directory_filters_extensions(self, tmp_path, monkeypatch):
        (tmp_path / "a.pdf").write_bytes(b"pdf-a")
        (tmp_path / "b.txt").write_text("ignore me")
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "c.pdf").write_bytes(b"pdf-c")

        mock_pp = SimpleNamespace(
            document_to_markdown=MagicMock(return_value="# Doc"),
            chunk_rag=MagicMock(),
        )
        monkeypatch.setitem(sys.modules, "paperpilot", mock_pp)

        ingestor = PaperPilotIngestor()
        results = ingestor.ingest_directory(
            tmp_path, mode="markdown", recursive=True, extensions=[".pdf"]
        )

        assert len(results) == 2
        assert [Path(r.source).name for r in results] == ["a.pdf", "c.pdf"]

    def test_processing_error_wraps_unexpected_exception(self, tmp_path, monkeypatch):
        pdf = tmp_path / "broken.pdf"
        pdf.write_bytes(b"bad-bytes")

        mock_pp = SimpleNamespace(
            document_to_markdown=MagicMock(side_effect=RuntimeError("corrupt")),
        )
        monkeypatch.setitem(sys.modules, "paperpilot", mock_pp)

        ingestor = PaperPilotIngestor()
        with pytest.raises(ProcessingError, match="Failed to ingest file"):
            ingestor.ingest_file(pdf, mode="markdown")


class TestPaperPilotIngestorReal:
    """Integration tests against real usepaperpilot if installed."""

    def test_real_pdf_markdown_and_chunks(self, tmp_path):
        pytest.importorskip("paperpilot")
        pdf = _make_minimal_pdf(tmp_path / "real.pdf", "Hello PaperPilot")

        ingestor = PaperPilotIngestor()

        md_result = ingestor.ingest_file(pdf, mode="markdown")
        assert isinstance(md_result, PaperPilotData)
        assert md_result.mode == "markdown"
        assert md_result.content is not None
        assert "Hello PaperPilot" in md_result.content

        chunk_result = ingestor.ingest_file(
            pdf, mode="chunks", max_tokens=128, overlap=16
        )
        assert isinstance(chunk_result, PaperPilotData)
        assert chunk_result.mode == "chunks"
        assert isinstance(chunk_result.chunks, list)
        assert len(chunk_result.chunks) >= 1
