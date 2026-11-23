"""Acquire raw content from URLs and local files."""

import mimetypes
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from hermione.understanding.evidence import TextPart

_SUPPORTED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
}


@dataclass
class AcquiredContent:
    """Raw content fetched from a source."""

    raw_bytes: bytes
    content_type: str
    title: str
    meta: dict
    structured: dict = field(default_factory=dict)
    text_parts: tuple[TextPart, ...] | None = None
    declared_classes: tuple[str, ...] = ()
    assertions: dict = field(default_factory=dict)
    coverage: dict = field(default_factory=dict)


_USER_AGENT = "Hermione/0.1 (personal knowledge engine)"


async def acquire_url(url: str) -> AcquiredContent:
    """Fetch content from a URL."""
    headers = {"User-Agent": _USER_AGENT}
    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0, headers=headers) as client:
        resp = await client.get(url)
        resp.raise_for_status()

    content_type = resp.headers.get("content-type", "text/html").split(";")[0].strip()
    title = url.rsplit("/", 1)[-1] or url

    return AcquiredContent(
        raw_bytes=resp.content,
        content_type=content_type,
        title=title,
        meta={"url": url},
        structured={"url": url},
        coverage={"body": "acquired"},
    )


def acquire_file(path: str) -> AcquiredContent:
    """Read content from a local file."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")

    ext = p.suffix.lower()
    content_type = _SUPPORTED_EXTENSIONS.get(ext)
    if content_type is None:
        content_type = mimetypes.guess_type(str(p))[0] or "application/octet-stream"

    return AcquiredContent(
        raw_bytes=p.read_bytes(),
        content_type=content_type,
        title=p.stem,
        meta={"filename": p.name, "path": str(p)},
        structured={"filename": p.name},
        coverage={"file": "acquired"},
    )


def acquire_note(text: str, title: str | None = None) -> AcquiredContent:
    """Wrap a short note as acquired content."""
    return AcquiredContent(
        raw_bytes=text.encode("utf-8"),
        content_type="text/x-note",
        title=title or text[:80].strip(),
        meta={},
        text_parts=(TextPart(id="body", text=text, pointer="/body"),),
        coverage={"body": "acquired"},
    )
