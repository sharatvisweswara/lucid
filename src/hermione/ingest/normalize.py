"""Normalize raw content to canonical markdown."""

import logging
import re
from tempfile import NamedTemporaryFile

import trafilatura
from markitdown import MarkItDown

log = logging.getLogger(__name__)

_converter = MarkItDown()


def normalize_html(raw: bytes) -> str:
    """Extract main content from HTML using trafilatura."""
    text = trafilatura.extract(raw, output_format="txt", include_links=True)
    if not text:
        text = trafilatura.extract(raw, output_format="txt")
    return _clean_text(text or "")


def normalize_document(raw: bytes, content_type: str) -> str:
    """Convert a document (PDF, DOCX, etc.) to markdown using markitdown."""
    ext = _CONTENT_TYPE_TO_EXT.get(content_type, ".bin")
    with NamedTemporaryFile(suffix=ext, delete=True) as tmp:
        tmp.write(raw)
        tmp.flush()
        result = _converter.convert(tmp.name)
    return _clean_text(result.text_content) if result.text_content else ""


def normalize_text(raw: bytes) -> str:
    """Decode plain text or markdown bytes."""
    return raw.decode("utf-8", errors="replace").strip()


def normalize(raw: bytes, content_type: str, note_text: str | None = None) -> str:
    """Normalize raw content to markdown based on content type.

    For notes (content_type text/x-note), pass the original text as note_text
    since notes have no raw bytes.
    """
    if content_type == "text/x-note":
        return note_text or ""

    if content_type in ("text/html", "application/xhtml+xml"):
        return normalize_html(raw)

    if content_type in ("text/plain", "text/markdown"):
        return normalize_text(raw)

    if content_type in _CONTENT_TYPE_TO_EXT:
        return normalize_document(raw, content_type)

    log.warning("unsupported content type %s, attempting text decode", content_type)
    return normalize_text(raw)


_CITATION_NOISE = re.compile(
    r"\[{1,2}\d+\]{1,2}\([^)]*\)"  # [[1]](#cite_note-1), [2](link)
    r"|\[{1,2}\d+\]{1,2}"          # [1], [[2]], [22]
    r"|\[edit\]"                    # [edit] links from Wikipedia
)
_EXCESS_WHITESPACE = re.compile(r"[ \t]+")
_EXCESS_NEWLINES = re.compile(r"\n{3,}")


def _clean_text(text: str) -> str:
    """Remove citation markers and other extraction noise."""
    text = _CITATION_NOISE.sub("", text)
    text = _EXCESS_WHITESPACE.sub(" ", text)
    text = _EXCESS_NEWLINES.sub("\n\n", text)
    return text.strip()


_CONTENT_TYPE_TO_EXT = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/html": ".html",
    "text/plain": ".txt",
    "text/markdown": ".md",
}
