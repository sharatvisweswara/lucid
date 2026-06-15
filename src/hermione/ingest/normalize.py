"""Normalize raw content to a canonical form with optional structured JSON."""

import logging
import os
import re
from dataclasses import dataclass
from html import unescape
from tempfile import NamedTemporaryFile

import trafilatura

log = logging.getLogger(__name__)


@dataclass
class NormalizedDocument:
    markdown: str
    canonical_json: dict | None
    extracted_title: str | None = None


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


def _extract_h1(md: str) -> str | None:
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip() or None
    return None


def _extract_html_title(raw: bytes) -> str | None:
    try:
        from lxml import etree

        tree = etree.fromstring(raw, parser=etree.HTMLParser())
        titles = tree.xpath("//title/text()")
        if titles and titles[0].strip():
            return titles[0].strip()
        h1s = tree.xpath("//h1/text()")
        if h1s and h1s[0].strip():
            return h1s[0].strip()
    except Exception:
        pass
    return None


def _normalize_html(raw: bytes) -> NormalizedDocument:
    text = trafilatura.extract(raw, output_format="markdown", include_links=True)
    if not text:
        text = trafilatura.extract(raw, output_format="markdown")
    md = _clean_text(text or "")
    return NormalizedDocument(
        markdown=md, canonical_json=None, extracted_title=_extract_html_title(raw)
    )


def normalize_email_html(raw: bytes) -> NormalizedDocument:
    """Convert an email HTML body to simple Markdown without article extraction.

    Web extractors often treat email as boilerplate. This path keeps the body
    structure first; the later LLM pass handles semantic cleanup.
    """
    try:
        from lxml import html as lxml_html

        root = lxml_html.fromstring(raw)
        for node in root.xpath("//script|//style|//head|//meta|//title"):
            parent = node.getparent()
            if parent is not None:
                parent.remove(node)
        bodies = root.xpath("//body")
        body = bodies[0] if bodies else root
        markdown = _render_email_node(body)
    except Exception:
        log.warning("email html normalization failed, falling back to trafilatura", exc_info=True)
        return _normalize_html(raw)

    md = _clean_markdown(_clean_text(markdown))
    return NormalizedDocument(
        markdown=md,
        canonical_json=None,
        extracted_title=_extract_h1(md) or _extract_html_title(raw),
    )


def _render_email_children(node) -> str:
    parts = [unescape(node.text or "")]
    for child in node:
        parts.append(_render_email_node(child))
        parts.append(unescape(child.tail or ""))
    return "".join(parts)


def _render_email_node(node) -> str:
    tag = str(getattr(node, "tag", "")).lower()
    content = _render_email_children(node).strip()
    if not content and tag != "br":
        return ""

    if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(tag[1])
        return f"\n\n{'#' * level} {content}\n\n"
    if tag in {"p", "div", "section", "article", "header", "footer", "table", "tr"}:
        return f"\n\n{content}\n\n"
    if tag == "br":
        return "\n"
    if tag == "li":
        return f"\n- {content}"
    if tag in {"ul", "ol"}:
        return f"\n{content}\n"
    if tag in {"strong", "b"}:
        return f"**{content}**"
    if tag in {"em", "i"}:
        return f"_{content}_"
    if tag == "a":
        href = (node.get("href") or "").strip()
        if href and content and href != content:
            return f"[{content}]({href})"
        return content or href
    return content


def _make_converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        AcceleratorDevice,
        AcceleratorOptions,
        PdfPipelineOptions,
    )
    from docling.document_converter import DocumentConverter, PdfFormatOption

    _disable_model_progress_bars()

    # MPS doesn't support float64 used by the layout model; force CPU for PDF.
    pdf_options = PdfPipelineOptions()
    pdf_options.accelerator_options = AcceleratorOptions(device=AcceleratorDevice.CPU)
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)}
    )


def _disable_model_progress_bars() -> None:
    """Disable ML progress bars that can crash when stderr is a closed pipe."""
    os.environ.setdefault("TQDM_DISABLE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    try:
        from transformers.utils import logging as transformers_logging

        transformers_logging.disable_progress_bar()
    except Exception:
        log.debug("could not disable transformers progress bars", exc_info=True)


def _normalize_text(raw: bytes, content_type: str) -> NormalizedDocument:
    text = raw.decode("utf-8", errors="replace").strip()
    ext = ".md" if content_type == "text/markdown" else ".txt"
    try:
        with NamedTemporaryFile(suffix=ext, delete=True) as tmp:
            tmp.write(raw)
            tmp.flush()
            result = _make_converter().convert(tmp.name)
        doc = result.document
        md = _clean_text(doc.export_to_markdown())
        return NormalizedDocument(
            markdown=md,
            canonical_json=doc.export_to_dict(),
            extracted_title=_extract_h1(md),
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
    md = _clean_text(doc.export_to_markdown())
    return NormalizedDocument(
        markdown=md,
        canonical_json=doc.export_to_dict(),
        extracted_title=_extract_h1(md),
    )


_CITATION_NOISE = re.compile(
    r"\[{1,2}\d+\]{1,2}\([^)]*\)"  # [[1]](#cite_note-1), [2](link)
    r"|\[{1,2}\d+\]{1,2}"  # [1], [[2]], [22]
    r"|\[edit\]"  # [edit] links from Wikipedia
)
_EXCESS_WHITESPACE = re.compile(r"[ \t]+")
_EXCESS_NEWLINES = re.compile(r"\n{3,}")
_SPACE_AROUND_NEWLINES = re.compile(r" *\n *")


def _clean_text(text: str) -> str:
    """Remove citation markers and other extraction noise."""
    text = _CITATION_NOISE.sub("", text)
    text = _EXCESS_WHITESPACE.sub(" ", text)
    text = _EXCESS_NEWLINES.sub("\n\n", text)
    return text.strip()


def _clean_markdown(text: str) -> str:
    text = _SPACE_AROUND_NEWLINES.sub("\n", text)
    text = _EXCESS_NEWLINES.sub("\n\n", text)
    return text.strip()


_CONTENT_TYPE_TO_EXT = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/plain": ".txt",
    "text/markdown": ".md",
}
