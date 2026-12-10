"""Regression tests for SemanticChunker source offset tracking."""

import re
from types import SimpleNamespace

import pytest

from semantica.split.semantic_chunker import SemanticChunker


def _assert_chunks_match_source(text: str, chunks) -> None:
    """Assert every chunk's offsets slice back to chunk.text in text."""
    assert chunks
    for chunk in chunks:
        assert 0 <= chunk.start_index < chunk.end_index <= len(text)
        assert chunk.text == text[chunk.start_index : chunk.end_index]


def _make_mock_nlp(with_char_offsets: bool = True):
    """Build a lightweight spaCy-like callable without requiring spaCy models."""

    class Doc(list):
        def __init__(self, value: str, sents):
            super().__init__(value.split())
            self.sents = sents

    def nlp(value: str):
        sents = []
        cursor = 0
        for match in re.finditer(r"(?<=[.!?])\s+", value):
            seg = value[cursor : match.start()]
            if seg.strip():
                if with_char_offsets:
                    sents.append(
                        SimpleNamespace(
                            text=seg, start_char=cursor, end_char=match.start()
                        )
                    )
                else:
                    sents.append(SimpleNamespace(text=seg))
            cursor = match.end()
        tail = value[cursor:]
        if tail.strip():
            if with_char_offsets:
                sents.append(
                    SimpleNamespace(
                        text=tail, start_char=cursor, end_char=len(value)
                    )
                )
            else:
                sents.append(SimpleNamespace(text=tail))
        return Doc(value, sents)

    return nlp


@pytest.mark.parametrize(
    "separator",
    ["\n\n", "\n", "\t", "  ", " "],
    ids=["double-newline", "newline", "tab", "double-space", "single-space"],
)
def test_chunk_by_sentences_offsets_match_source_whitespace(separator):
    sentences = [
        "First sentence.",
        "Second sentence.",
        "Third sentence.",
        "Fourth sentence.",
        "Fifth sentence.",
        "Sixth sentence.",
    ]
    text = separator.join(sentences)
    chunker = SemanticChunker()

    chunks = chunker.chunk_by_sentences(text, max_sentences=3)

    assert len(chunks) == 2
    _assert_chunks_match_source(text, chunks)
    assert [c.metadata["sentence_count"] for c in chunks] == [3, 3]
    assert chunks[0].start_index == 0
    assert chunks[1].end_index == len(text)


def test_chunk_by_sentences_repeated_sentences_and_outer_whitespace():
    text = (
        "  Repeat sentence.\n\nRepeat sentence.\n\n"
        "Repeat sentence.\n\nRepeat sentence.  "
    )
    chunker = SemanticChunker()

    chunks = chunker.chunk_by_sentences(text, max_sentences=2)

    assert len(chunks) == 2
    _assert_chunks_match_source(text, chunks)
    assert chunks[0].start_index == 2
    assert chunks[1].start_index > chunks[0].end_index
    assert chunks[1].end_index == len(text) - 2


def test_chunk_by_sentences_empty_and_no_punctuation():
    chunker = SemanticChunker()

    assert chunker.chunk_by_sentences("") == []
    assert chunker.chunk_by_sentences("   \n\n\t ") == []

    plain = "  text without terminal punctuation  "
    chunks = chunker.chunk_by_sentences(plain, max_sentences=2)
    assert len(chunks) == 1
    assert chunks[0].text == "text without terminal punctuation"
    assert chunks[0].start_index == 2
    assert chunks[0].end_index == len(plain) - 2
    assert chunks[0].metadata["sentence_count"] == 1


@pytest.mark.parametrize("overlap", [0, 12], ids=["no-overlap", "with-overlap"])
def test_fallback_chunking_offsets_match_source_with_repeated_paragraphs(overlap):
    text = (
        "Alpha paragraph.\n\n"
        "Alpha paragraph.\n\n\n\n"
        "Bravo paragraph.\n\n"
        "Charlie paragraph."
    )
    chunker = SemanticChunker(chunk_size=36, chunk_overlap=overlap)
    chunker.nlp = None

    chunks = chunker.chunk(text)

    assert len(chunks) >= 2
    _assert_chunks_match_source(text, chunks)
    for prev, curr in zip(chunks, chunks[1:]):
        assert curr.start_index > prev.start_index
        assert curr.end_index > prev.end_index


@pytest.mark.parametrize(
    "with_char_offsets", [True, False], ids=["spacy-span", "text-only-sent"]
)
@pytest.mark.parametrize("overlap", [0, 10], ids=["no-overlap", "with-overlap"])
def test_spacy_chunking_offsets_match_source_with_newlines(with_char_offsets, overlap):
    text = (
        "First sentence.\n\n"
        "Second sentence.\n\n"
        "First sentence.\n\n"
        "Third sentence."
    )
    chunker = SemanticChunker(chunk_size=35, chunk_overlap=overlap)
    chunker.nlp = _make_mock_nlp(with_char_offsets=with_char_offsets)

    chunks = chunker.chunk(text)

    assert len(chunks) >= 2
    _assert_chunks_match_source(text, chunks)
    for prev, curr in zip(chunks, chunks[1:]):
        assert curr.start_index > prev.start_index
        assert curr.end_index > prev.end_index
