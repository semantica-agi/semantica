"""Regression tests for SemanticChunker source offsets, sizes and overlap."""

import re
from types import SimpleNamespace

import pytest

from semantica.split.semantic_chunker import SemanticChunker
from semantica.utils.exceptions import ValidationError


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


def _chunk_with(text, nlp=None, **config):
    chunker = SemanticChunker(**config)
    chunker.nlp = nlp
    return chunker.chunk(text)


@pytest.mark.parametrize(
    "paragraph_length, chunk_size, overlap, expected",
    [
        # Overlap trimmed from 50 to the 38 characters that still fit.
        (60, 100, 50, [(0, 60), (22, 122), (84, 184)]),
        # Overlap longer than each paragraph must not repeat the whole chunk.
        (10, 20, 19, [(0, 10), (2, 22), (14, 34)]),
        # Overlap that already fits is left alone.
        (60, 100, 20, [(0, 60), (40, 122), (102, 184)]),
        # No room for any overlap: start at the paragraph itself.
        (20, 21, 5, [(0, 20), (22, 42), (44, 64)]),
        # Oversized paragraphs are still emitted whole, without overlap.
        (30, 20, 5, [(0, 30), (32, 62), (64, 94)]),
    ],
    ids=["trimmed", "no-full-repeat", "fits", "no-room", "oversized"],
)
def test_overlap_respects_chunk_size(paragraph_length, chunk_size, overlap, expected):
    text = "\n\n".join(letter * paragraph_length for letter in "ABC")

    chunks = _chunk_with(text, chunk_size=chunk_size, chunk_overlap=overlap)

    _assert_chunks_match_source(text, chunks)
    assert [(c.start_index, c.end_index) for c in chunks] == expected


def test_overlap_resumes_after_oversized_paragraph():
    text = "\n\n".join(["A" * 10, "B" * 50, "C" * 10])

    chunks = _chunk_with(text, chunk_size=20, chunk_overlap=5)

    assert [c.text for c in chunks] == ["A" * 10, "B" * 50, "BBBBB\n\n" + "C" * 10]


def test_spacy_overlap_respects_chunk_size():
    text = " ".join(letter * 59 + "." for letter in "ABC")

    chunks = _chunk_with(
        text, nlp=_make_mock_nlp(), chunk_size=100, chunk_overlap=50
    )

    _assert_chunks_match_source(text, chunks)
    assert [(c.start_index, c.end_index) for c in chunks] == [
        (0, 60),
        (21, 121),
        (82, 182),
    ]


@pytest.mark.parametrize(
    "config, message",
    [
        ({"chunk_size": 20, "chunk_overlap": 20}, "less than chunk_size"),
        ({"chunk_size": 20, "chunk_overlap": 21}, "less than chunk_size"),
        ({"chunk_overlap": 1000}, "less than chunk_size"),
        ({"chunk_overlap": -1}, "non-negative"),
        ({"chunk_size": 0}, "must be positive"),
        ({"chunk_size": -5, "chunk_overlap": 0}, "must be positive"),
    ],
)
def test_invalid_size_or_overlap_rejected(config, message):
    with pytest.raises(ValidationError, match=message):
        SemanticChunker(**config)


@pytest.mark.parametrize(
    "config, expected",
    [
        ({}, 200),
        ({"chunk_size": 201}, 200),
        ({"chunk_size": 200}, 40),
        ({"chunk_size": 100}, 20),
        ({"chunk_size": 1}, 0),
        ({"chunk_size": 100, "chunk_overlap": None}, 20),
        ({"chunk_size": 100, "chunk_overlap": 0}, 0),
    ],
)
def test_default_overlap_is_valid_for_chunk_size(config, expected):
    assert SemanticChunker(**config).chunk_overlap == expected
