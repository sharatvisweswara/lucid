"""Normalize raw content to a canonical form with optional structured JSON."""

import logging
import os
import re
from dataclasses import dataclass
from html import unescape
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

import trafilatura

from lucid.title_text import decode_title_entities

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
            return decode_title_entities(line[2:].strip()) or None
    return None


def _extract_html_title(raw: bytes) -> str | None:
    try:
        from lxml import etree

        tree = etree.fromstring(raw, parser=etree.HTMLParser())
        # Publisher shells can provide a generic document title (for example,
        # Medium renders an initial ``<title>Medium</title>`` before the
        # article title). Prefer metadata intended to identify the shared page
        # before falling back to the document title.
        for xpath in (
            "//meta[translate(@property, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            "'abcdefghijklmnopqrstuvwxyz')='og:title']/@content",
            "//meta[translate(@name, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            "'abcdefghijklmnopqrstuvwxyz')='twitter:title']/@content",
            "(//h1)[1]//text()",
            "//title/text()",
        ):
            values = tree.xpath(xpath)
            text = " ".join(str(value).strip() for value in values if str(value).strip())
            if text:
                return decode_title_entities(text)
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
        from lxml import etree
        from lxml import html as lxml_html

        root = lxml_html.fromstring(raw)
        for node in root.xpath("//comment()"):
            parent = node.getparent()
            if parent is not None:
                parent.remove(node)
        for node in root.xpath("//script|//style|//head|//meta|//title"):
            parent = node.getparent()
            if parent is not None:
                parent.remove(node)
        for node in list(root.iter()):
            if not isinstance(node.tag, str) or node.tag is etree.Comment:
                continue
            style = (node.get("style") or "").lower()
            has_hidden_attr = node.get("hidden") is not None
            aria_hidden = (node.get("aria-hidden") or "").lower() == "true"
            if has_hidden_attr or aria_hidden or _EMAIL_HIDDEN_STYLE_RE.search(style):
                parent = node.getparent()
                if parent is not None:
                    parent.remove(node)
        bodies = root.xpath("//body")
        body = bodies[0] if bodies else root
        markdown = _render_email_node(body)
    except Exception:
        log.warning("email html normalization failed, falling back to trafilatura", exc_info=True)
        return _normalize_html(raw)

    md = _clean_email_markdown_noise(_clean_markdown(_clean_text(markdown)))
    return NormalizedDocument(
        markdown=md,
        canonical_json=None,
        extracted_title=_extract_h1(md) or _extract_html_title(raw),
    )


def _render_email_children(node) -> str:
    parts = [_clean_email_fragment(unescape(node.text or ""))]
    for child in node:
        parts.append(_render_email_node(child))
        parts.append(_clean_email_fragment(unescape(child.tail or "")))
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
            return _format_email_link(content, href)
        return content or href
    return content


_EMAIL_NAV_LABELS = frozenset({"your orders", "your account", "buy again"})
_EMAIL_STANDALONE_NOISE_LINES = frozenset(
    {
        "track package",
        "tracking information",
        "delivery feedback",
        "feedback",
        "how was your delivery?",
        "it was great",
        "not so great",
    }
)
_EMAIL_INVISIBLE_CHARS = re.compile(
    r"[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)
_EMAIL_HIDDEN_STYLE_RE = re.compile(
    r"(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0|"
    r"mso-hide\s*:\s*all)"
)
_EMAIL_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_EMAIL_LABEL_CURRENCY_RE = re.compile(
    r"\b(Total|Subtotal|Tax|Shipping|Grand total)\s*:?(?=\$)",
    flags=re.IGNORECASE,
)
_EMAIL_INLINE_QUANTITY_CURRENCY_RE = re.compile(r"\b(Quantity:\s*\d+)\s*\$(\d{1,4})(\d{2})\b")
_EMAIL_WHOLE_LINE_CURRENCY_RE = re.compile(r"(?m)^\$(\d{2,})(\d{2})$")
_EMAIL_FOOTER_RE = re.compile(
    r"(?ims)\n+\s*(?:##\s+Buy it again\b|"
    r"Keep Shopping\b|"
    r"Related Products\b|"
    r"Additional Items\b|"
    r"Items from Your List\b|"
    r"(?:©|\(c\))\s*\d{4}\b|"
    r"The payment for your invoice\b|"
    r"By placing your order\b|"
    r"Unless otherwise noted\b|"
    r"Confidentiality notice\b|"
    r"This e-?mail(?: and any attachments)?\b|"
    r"Unsubscribe\b).*$"
)
_EMAIL_INLINE_TRAILING_NOISE_RE = re.compile(
    r"(?is)\s+(?:Items from Your List|Related Products|Additional Items|Keep Shopping)\b.*$"
)
_EMAIL_JOINED_STATUS_REPLACEMENTS = (
    ("OrderedShipped", "Ordered\n\nShipped"),
    ("ShippedOut for delivery", "Shipped\n\nOut for delivery"),
    ("deliveryDelivered", "delivery\n\nDelivered"),
)
_TRACKING_QUERY_PREFIXES = ("utm_",)
_TRACKING_QUERY_NAMES = {
    "ascsubtag",
    "h",
    "k",
    "m",
    "qid",
    "r",
    "ref",
    "ref_",
    "tag",
    "t",
}


def _clean_email_fragment(text: str) -> str:
    return _EMAIL_INVISIBLE_CHARS.sub("", text)


def _is_email_noise_label(label: str) -> bool:
    normalized = label.strip().lower().lstrip("#-*• ").strip()
    return any(normalized.startswith(noise) for noise in _EMAIL_STANDALONE_NOISE_LINES)


def _format_email_link(label: str, href: str) -> str:
    href = href.replace("=3D", "=").replace("&amp;", "&")
    clean_href = _clean_email_url(href)
    if not clean_href:
        return label
    return f"[{label}]({clean_href})"


def _clean_email_url(href: str) -> str:
    parsed = urlparse(href)
    if not parsed.scheme or not parsed.netloc:
        return href

    query = parse_qs(parsed.query, keep_blank_values=True)
    target = query.get("U", [None])[0]
    if target:
        target = unquote(target)
        if target.startswith("/"):
            target = f"{parsed.scheme}://{parsed.netloc}{target}"
        return _clean_email_url(target)

    filtered = {
        key: values
        for key, values in query.items()
        if key.lower() not in _TRACKING_QUERY_NAMES
        and not key.lower().startswith(_TRACKING_QUERY_PREFIXES)
    }
    return urlunparse(parsed._replace(query=urlencode(filtered, doseq=True), fragment=""))


def _clean_email_markdown_noise(text: str) -> str:
    text = _clean_email_fragment(text)
    text = _EMAIL_MARKDOWN_LINK_RE.sub(
        lambda match: _format_email_link(match.group(1), match.group(2)),
        text,
    )
    lines = []
    for line in text.splitlines():
        labels = [label.strip().lower() for label in re.findall(r"\[([^\]]+)\]\(", line)]
        if labels and all(
            label in _EMAIL_NAV_LABELS or _is_email_noise_label(label) for label in labels
        ):
            continue
        normalized_line = line.strip().lower().lstrip("#-*• ").strip()
        if _is_email_noise_label(normalized_line):
            continue
        lines.append(line)
    text = "\n".join(lines)
    text = _EMAIL_FOOTER_RE.sub("", text)
    text = _EMAIL_INLINE_TRAILING_NOISE_RE.sub("", text)
    for old, new in _EMAIL_JOINED_STATUS_REPLACEMENTS:
        text = text.replace(old, new)
    text = _clean_email_money(text)
    return _clean_markdown(_clean_text(text))


def clean_email_markdown_noise(text: str) -> str:
    """Apply deterministic email markdown cleanup to LLM-cleaned output."""
    return _clean_email_markdown_noise(text)


def _clean_email_money(text: str) -> str:
    text = _EMAIL_LABEL_CURRENCY_RE.sub(r"\1: ", text)
    text = _EMAIL_INLINE_QUANTITY_CURRENCY_RE.sub(r"\1 $\2.\3", text)
    return _EMAIL_WHOLE_LINE_CURRENCY_RE.sub(r"$\1.\2", text)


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
