"""Normalize raw content to a canonical form with optional structured JSON."""

import logging
import re
from dataclasses import dataclass
from tempfile import NamedTemporaryFile

import trafilatura

log = logging.getLogger(__name__)


@dataclass
class NormalizedDocument:
    markdown: str
    canonical_json: dict | None


def normalize(raw: bytes, content_type: str, note_text: str | None = None) -> NormalizedDocument:
    """Normalize raw content based on content type.

    For notes (content_type text/x-note), pass the original text as note_text.
    Returns NormalizedDocument with markdown and optional canonical JSON from Docling.
    """
    if content_type == "text/x-note":
        return NormalizedDocument(markdown=note_text or "", canonical_json=None)

    if content_type in ("text/html", "application/xhtml+xml"):
        return _normalize_html(raw)

    if content_type in ("text/plain", "text/markdown"):
        return _normalize_text(raw, content_type)

    if content_type in _CONTENT_TYPE_TO_EXT:
        return _normalize_document(raw, content_type)

    log.warning("unsupported content type %s, attempting text decode", content_type)
    return _normalize_text(raw, "text/plain")


def _normalize_html(raw: bytes) -> NormalizedDocument:
    text = trafilatura.extract(raw, output_format="txt", include_links=True)
    if not text:
        text = trafilatura.extract(raw, output_format="txt")
    return NormalizedDocument(markdown=_clean_text(text or ""), canonical_json=None)


def _make_converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import AcceleratorDevice, AcceleratorOptions, PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    # MPS doesn't support float64 used by the layout model; force CPU for PDF.
    pdf_options = PdfPipelineOptions()
    pdf_options.accelerator_options = AcceleratorOptions(device=AcceleratorDevice.CPU)
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)}
    )


def _normalize_text(raw: bytes, content_type: str) -> NormalizedDocument:
    text = raw.decode("utf-8", errors="replace").strip()
    ext = ".md" if content_type == "text/markdown" else ".txt"
    try:
        with NamedTemporaryFile(suffix=ext, delete=True) as tmp:
            tmp.write(raw)
            tmp.flush()
            result = _make_converter().convert(tmp.name)
        doc = result.document
        return NormalizedDocument(
            markdown=_clean_text(doc.export_to_markdown()),
            canonical_json=doc.export_to_dict(),
        )
    except Exception:
        log.warning("docling failed for %s, falling back to raw text", content_type, exc_info=True)
        return NormalizedDocument(markdown=_clean_text(text), canonical_json=None)


def _normalize_document(raw: bytes, content_type: str) -> NormalizedDocument:
    ext = _CONTENT_TYPE_TO_EXT[content_type]
    with NamedTemporaryFile(suffix=ext, delete=True) as tmp:
        tmp.write(raw)
        tmp.flush()
        result = _make_converter().convert(tmp.name)
    doc = result.document
    return NormalizedDocument(
        markdown=_clean_text(doc.export_to_markdown()),
        canonical_json=doc.export_to_dict(),
    )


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
    "text/plain": ".txt",
    "text/markdown": ".md",
}
