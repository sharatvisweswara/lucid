"""Split normalized text into overlapping chunks for embedding."""

import re


def chunk_text(text: str, size: int = 1500, overlap: int = 200) -> list[str]:
    """Split text into chunks of approximately `size` characters with `overlap`.

    Tries to break on paragraph boundaries, then sentence boundaries,
    then word boundaries.
    """
    if not text.strip():
        return []
    if len(text) <= size:
        return [text.strip()]

    paragraphs = re.split(r"\n\s*\n", text)
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        if len(current) + len(para) + 2 <= size:
            current = f"{current}\n\n{para}" if current else para
            continue

        if current:
            chunks.append(current.strip())

        if len(para) <= size:
            tail = _tail(current, overlap) if current else ""
            current = f"{tail}\n\n{para}" if tail else para
        else:
            for sub in _split_long(para, size, overlap):
                chunks.append(sub)
            current = ""

    if current.strip():
        chunks.append(current.strip())

    return chunks


def _tail(text: str, length: int) -> str:
    """Return the last `length` characters of text, breaking at a word boundary."""
    if length <= 0 or not text:
        return ""
    if len(text) <= length:
        return text
    segment = text[-length:]
    space = segment.find(" ")
    if space != -1:
        segment = segment[space + 1 :]
    return segment


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    """Split a single long block that exceeds `size` into sentence-aligned pieces."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    current = ""

    for sent in sentences:
        if len(current) + len(sent) + 1 <= size:
            current = f"{current} {sent}" if current else sent
        else:
            if current:
                chunks.append(current.strip())
                tail = _tail(current, overlap)
                current = f"{tail} {sent}" if tail else sent
            else:
                # single sentence longer than size — force split on words
                chunks.extend(_split_by_words(sent, size, overlap))
                current = ""

    if current.strip():
        chunks.append(current.strip())

    return chunks


def _split_by_words(text: str, size: int, overlap: int) -> list[str]:
    """Last resort: split on word boundaries."""
    words = text.split()
    chunks: list[str] = []
    current = ""

    for word in words:
        if len(current) + len(word) + 1 <= size:
            current = f"{current} {word}" if current else word
        else:
            if current:
                chunks.append(current.strip())
            current = word

    if current.strip():
        chunks.append(current.strip())

    return chunks
