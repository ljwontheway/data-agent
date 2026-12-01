"""Document text chunking utilities.

Splits document content into overlapping chunks suitable for
embedding and vector search. Supports Markdown-aware splitting
(by headings) with fallback to character-based splitting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class TextChunk:
    index: int
    content: str
    char_count: int


DEFAULT_CHUNK_SIZE = 512
DEFAULT_CHUNK_OVERLAP = 64


def chunk_markdown(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[TextChunk]:
    """Split Markdown text by headings first, then by size.

    Strategy:
      1. Split by level-1/2/3 headings to get semantic sections.
      2. If a section exceeds *chunk_size*, split it further by paragraphs.
      3. Merge tiny consecutive sections until they approach *chunk_size*.
    """
    if not text or not text.strip():
        return []

    sections = _split_by_headings(text)
    raw_chunks: list[str] = []
    for section in sections:
        if len(section) <= chunk_size:
            raw_chunks.append(section)
        else:
            raw_chunks.extend(_split_by_size(section, chunk_size, chunk_overlap))

    merged = _merge_small_chunks(raw_chunks, chunk_size)
    return [
        TextChunk(index=i, content=c.strip(), char_count=len(c.strip()))
        for i, c in enumerate(merged)
        if c.strip()
    ]


def chunk_plain_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[TextChunk]:
    """Split plain text into overlapping chunks by size."""
    if not text or not text.strip():
        return []

    parts = _split_by_size(text, chunk_size, chunk_overlap)
    return [
        TextChunk(index=i, content=c.strip(), char_count=len(c.strip()))
        for i, c in enumerate(parts)
        if c.strip()
    ]


def _split_by_headings(text: str) -> list[str]:
    """Split text at Markdown heading boundaries (# / ## / ###)."""
    pattern = re.compile(r"(?=^#{1,3}\s)", re.MULTILINE)
    parts = pattern.split(text)
    return [p for p in parts if p.strip()]


def _split_by_size(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Character-level sliding window split, preferring paragraph boundaries."""
    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        candidate = (current + "\n\n" + para).strip() if current else para.strip()
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            if current:
                chunks.append(current)
            if len(para) > chunk_size:
                sub_chunks = _hard_split(para, chunk_size, overlap)
                chunks.extend(sub_chunks)
                current = ""
            else:
                current = para.strip()

    if current:
        chunks.append(current)
    return chunks


def _hard_split(text: str, size: int, overlap: int) -> list[str]:
    """Hard character split with overlap for text exceeding chunk_size."""
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + size
        chunks.append(text[start:end])
        start = end - overlap
    return chunks


def _merge_small_chunks(chunks: list[str], max_size: int) -> list[str]:
    """Merge consecutive small chunks to reduce fragmentation."""
    if not chunks:
        return []
    merged: list[str] = []
    current = chunks[0]
    for chunk in chunks[1:]:
        candidate = current + "\n\n" + chunk
        if len(candidate) <= max_size:
            current = candidate
        else:
            merged.append(current)
            current = chunk
    merged.append(current)
    return merged
