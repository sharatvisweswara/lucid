"""RSS feed acquire adapter."""

import asyncio
import hashlib
import logging
import os
import socket
from ipaddress import ip_address

import feedparser

from hermione.ingest.acquire import AcquiredContent, acquire_url

log = logging.getLogger(__name__)

_USER_AGENT = "Hermione/0.1 (personal knowledge engine; RSS reader)"

# RFC1918, loopback, link-local
_BLOCKED_NETWORKS = [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "::1/128",
    "169.254.0.0/16",
    "fc00::/7",
    "fe80::/10",
]


def _is_private_ip(host: str) -> bool:
    """Return True if any resolved address for host is non-public."""
    from ipaddress import IPv4Network, IPv6Network, ip_network

    try:
        addrs = socket.getaddrinfo(host, None)
    except OSError:
        return True  # can't resolve → block

    for *_, sockaddr in addrs:
        addr_str = sockaddr[0]
        try:
            ip = ip_address(addr_str)
        except ValueError:
            return True

        for net_str in _BLOCKED_NETWORKS:
            try:
                net: IPv4Network | IPv6Network = ip_network(net_str, strict=False)
            except ValueError:
                continue
            if ip in net:
                return True

    return False


def _assert_public(url: str) -> None:
    """Raise ValueError if url's host resolves to a private/loopback address."""
    from urllib.parse import urlparse

    # The deterministic e2e harness serves its RSS fixture from loopback. Keep
    # the production SSRF guard intact and make this opt-in escape hatch
    # available only to that isolated test process.
    if os.environ.get("HERMIONE_E2E_ALLOW_PRIVATE_URLS") == "1":
        return

    host = urlparse(url).hostname or ""
    if not host:
        raise ValueError(f"Cannot determine host from URL: {url!r}")
    if _is_private_ip(host):
        raise ValueError(f"URL {url!r} resolves to a non-public address — blocked (SSRF guard)")


async def _parse_feed(url: str, *, etag: str | None, last_modified: str | None, timeout: float):
    """Run feedparser.parse in a thread (it does I/O synchronously)."""
    request_headers: dict[str, str] = {}
    if etag:
        request_headers["If-None-Match"] = etag
    if last_modified:
        request_headers["If-Modified-Since"] = last_modified

    def _parse():
        return feedparser.parse(
            url,
            agent=_USER_AGENT,
            etag=etag,
            modified=last_modified,
            request_headers=request_headers or None,
        )

    return await asyncio.get_event_loop().run_in_executor(None, _parse)


async def fetch_feed(
    url: str,
    etag: str | None = None,
    last_modified: str | None = None,
    timeout: float = 30.0,
) -> tuple[list, str | None, str | None, bool]:
    """Fetch a feed URL and return (entries, etag, last_modified, not_modified).

    Raises ValueError if the URL resolves to a private/loopback address.
    """
    _assert_public(url)

    result = await _parse_feed(url, etag=etag, last_modified=last_modified, timeout=timeout)

    if getattr(result, "status", 200) == 304:
        return [], None, None, True

    if result.bozo:
        log.debug("bozo feed %s: %s", url, getattr(result, "bozo_exception", "unknown"))

    headers = getattr(result, "headers", {}) or {}
    new_etag = headers.get("etag") or None
    new_last_modified = headers.get("last-modified") or None

    return result.entries, new_etag, new_last_modified, False


async def resolve_feed_title(url: str, fallback: str | None = None) -> str:
    """Return the feed title for an RSS URL, or a fallback when unavailable."""
    try:
        result = await _parse_feed(url, etag=None, last_modified=None, timeout=30.0)
        title = (getattr(result.feed, "title", "") or "").strip()
        if title:
            return title
    except Exception:
        pass

    return (fallback or url).strip() or url


def rss_entry_external_id(entry) -> str | None:
    """Derive a stable external_id for a feedparser entry.

    Preference order: entry.id → entry.link → sha256(title+published+content[:256]).
    Returns None if no stable key can be derived.
    """
    eid = (getattr(entry, "id", "") or "").strip().replace("\x00", "")
    if eid:
        return eid[:512]

    link = (getattr(entry, "link", "") or "").strip().replace("\x00", "")
    if link:
        return link[:512]

    title = (getattr(entry, "title", "") or "").strip()
    published = (getattr(entry, "published", "") or "").strip()
    content_items = getattr(entry, "content", []) or []
    raw_content = ""
    if content_items:
        raw_content = getattr(content_items[0], "value", "") or ""
    if not raw_content:
        raw_content = getattr(entry, "summary", "") or ""

    if not title and not published and not raw_content:
        return None

    raw = title + published + raw_content[:256]
    digest = hashlib.sha256(raw.encode()).hexdigest()
    return f"sha256:{digest}"


async def acquire_rss_entry(entry, feed_meta) -> AcquiredContent:
    """Acquire an RSS entry as AcquiredContent.

    Tries to fetch the full article via acquire_url when a link is present.
    Falls back to inline content (summary or first content item) on any fetch error.
    Returns AcquiredContent with empty bytes if no content is available at all.
    """
    link = (getattr(entry, "link", "") or "").strip()
    entry_title = (getattr(entry, "title", "") or "").strip()
    title = (entry_title or entry.id or link or "Untitled").strip()
    author = (getattr(entry, "author", "") or "").strip()
    published = (getattr(entry, "published", "") or "").strip()
    updated = (getattr(entry, "updated", "") or "").strip()
    categories = [t.get("term", "") for t in (getattr(entry, "tags", []) or [])]

    feed_title = (getattr(feed_meta, "title", "") or "").strip()

    meta: dict = {
        "feed_title": feed_title,
        "rss_entry_title": entry_title,
        "author": author,
        "published": published,
        "updated": updated,
        "original_link": link,
        "url": link,
        "categories": categories,
    }

    # Prefer full article fetch
    if link:
        try:
            acquired = await acquire_url(link)
            acquired.meta.update(meta)
            acquired.structured.update(meta)
            acquired.coverage = {"body": "fetched_article"}
            acquired.meta["original_link"] = link
            # The feed entry identifies the article. A fetched page may expose
            # a generic publisher title (for example, "Medium"), which must
            # not replace it. Keep the feed label in metadata for display.
            if entry_title or not acquired.title or acquired.title == link.rsplit("/", 1)[-1]:
                acquired.title = title  # type: ignore[attr-defined]
            return acquired
        except Exception:
            log.debug("acquire_rss_entry: article fetch failed for %s, using inline", link)

    # Fallback: inline content
    inline, inline_type = _inline_content(entry)
    if inline_type == "text/html":
        raw_bytes = inline.encode()
        content_type = "text/html"
    else:
        # Wrap plain-text paragraphs so the detail pane renders them readably.
        paragraphs = [p.strip() for p in inline.split("\n\n") if p.strip()]
        raw_bytes = "\n\n".join(paragraphs).encode() if paragraphs else b""
        content_type = "text/plain"
    return AcquiredContent(
        raw_bytes=raw_bytes,
        content_type=content_type,
        title=title,
        meta=meta,
        structured=meta.copy(),
        coverage={"body": "feed_inline", "article": "not_fetched"},
    )


_HTML_CONTENT_TYPES = {"text/html", "html", "xhtml"}


def _inline_content(entry) -> tuple[str, str]:
    """Extract best inline text from a feedparser entry.

    Returns (value, content_type) where content_type is 'text/html' when the
    feed explicitly marks the content as HTML, and 'text/plain' otherwise.
    """
    content_items = getattr(entry, "content", []) or []
    if content_items:
        item = content_items[0]
        value = (getattr(item, "value", "") or "").strip()
        if value:
            item_type = (getattr(item, "type", "") or "").lower()
            if item_type in _HTML_CONTENT_TYPES:
                return value, "text/html"
            return value, "text/plain"

    summary = (getattr(entry, "summary", "") or "").strip()
    if summary:
        return summary, "text/plain"

    return "", "text/plain"
