"""Split documents into overlapping chunks for embedding."""

import re
from dataclasses import dataclass


@dataclass
class ChunkWithMeta:
    text: str
    section_path: str | None
    chunk_type: str | None
    page: int | None
    meta: dict | None


_chunker = None


def _get_chunker():
    global _chunker
    if _chunker is None:
        from docling.chunking import HybridChunker

        _chunker = HybridChunker()
    return _chunker


def chunk_document(doc_dict: dict) -> list[ChunkWithMeta]:
    """Structure-aware chunking via Docling's HybridChunker."""
    from docling.datamodel.document import DoclingDocument

    doc = DoclingDocument.model_validate(doc_dict)
    chunker = _get_chunker()
    results: list[ChunkWithMeta] = []

    for chunk in chunker.chunk(dl_doc=doc):
        headings = chunk.meta.headings or []
        section_path = " > ".join(headings) if headings else None

        page = None
        chunk_type = None
        doc_items = chunk.meta.doc_items or []
        if doc_items:
            first = doc_items[0]
            label = getattr(first, "label", None)
            if label is not None:
                chunk_type = label.value if hasattr(label, "value") else str(label)
            prov = getattr(first, "prov", None)
            if prov:
                page = getattr(prov[0], "page_no", None)

        results.append(
            ChunkWithMeta(
                text=chunk.text,
                section_path=section_path,
                chunk_type=chunk_type,
                page=page,
                meta=None,
            )
        )

    return results


def chunk_text(text: str, size: int = 1500, overlap: int = 200) -> list[ChunkWithMeta]:
    """Fallback: fixed-size chunking for notes/plain text without a DoclingDocument."""
    return [
        ChunkWithMeta(text=t, section_path=None, chunk_type=None, page=None, meta=None)
        for t in _split_text(text, size, overlap)
    ]


def _split_text(text: str, size: int, overlap: int) -> list[str]:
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
                chunks.extend(_split_by_words(sent, size, overlap))
                current = ""

    if current.strip():
        chunks.append(current.strip())

    return chunks


def _split_by_words(text: str, size: int, overlap: int) -> list[str]:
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
