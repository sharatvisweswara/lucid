"""Tests for RSS acquire adapter."""

import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.streams.rss import (
    acquire_rss_entry,
    fetch_feed,
    resolve_feed_title,
    rss_entry_external_id,
)


def _entry(**kwargs) -> SimpleNamespace:
    """Build a fake feedparser entry."""
    defaults = {
        "id": "",
        "link": "",
        "title": "",
        "published": "",
        "content": [],
        "summary": "",
        "author": "",
        "updated": "",
        "tags": [],
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _feed_meta(**kwargs) -> SimpleNamespace:
    defaults = {"title": "Test Feed", "link": "https://example.com"}
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


# ---------------------------------------------------------------------------
# rss_entry_external_id
# ---------------------------------------------------------------------------


def test_external_id_prefers_entry_id():
    entry = _entry(id="tag:example.com,2024:1")
    assert rss_entry_external_id(entry) == "tag:example.com,2024:1"


def test_external_id_falls_back_to_link():
    entry = _entry(id="", link="https://example.com/post/1")
    assert rss_entry_external_id(entry) == "https://example.com/post/1"


def test_external_id_sha256_fallback():
    entry = _entry(
        id="",
        link="",
        title="Hello world",
        published="2024-01-01",
        summary="Some content here",
    )
    eid = rss_entry_external_id(entry)
    raw = "Hello world" + "2024-01-01" + "Some content here"[:256]
    expected = "sha256:" + hashlib.sha256(raw.encode()).hexdigest()
    assert eid == expected


def test_external_id_returns_none_when_nothing_usable():
    entry = _entry(id="", link="", title="", published="", summary="", content=[])
    assert rss_entry_external_id(entry) is None


def test_external_id_truncated_to_512():
    long_id = "x" * 600
    entry = _entry(id=long_id)
    eid = rss_entry_external_id(entry)
    assert eid is not None
    assert len(eid) <= 512


def test_external_id_strips_null_bytes():
    entry = _entry(id="abc\x00def")
    eid = rss_entry_external_id(entry)
    assert eid is not None
    assert "\x00" not in eid


# ---------------------------------------------------------------------------
# fetch_feed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_feed_returns_entries():
    fake_feed = MagicMock()
    fake_feed.bozo = False
    fake_feed.entries = [_entry(id="1", title="First"), _entry(id="2", title="Second")]
    fake_feed.feed = _feed_meta()
    fake_feed.headers = {}
    fake_feed.status = 200

    with patch("hermione.ingest.streams.rss._parse_feed", new=AsyncMock(return_value=fake_feed)):
        entries, etag, last_modified, not_modified = await fetch_feed(
            "https://example.com/feed.xml"
        )

    assert len(entries) == 2
    assert not_modified is False
    assert etag is None
    assert last_modified is None


@pytest.mark.asyncio
async def test_fetch_feed_304_not_modified():
    fake_feed = MagicMock()
    fake_feed.status = 304
    fake_feed.entries = []

    with patch("hermione.ingest.streams.rss._parse_feed", new=AsyncMock(return_value=fake_feed)):
        entries, etag, last_modified, not_modified = await fetch_feed(
            "https://example.com/feed.xml",
            etag="W/abc123",
        )

    assert not_modified is True
    assert entries == []


@pytest.mark.asyncio
async def test_fetch_feed_returns_etag_and_last_modified():
    fake_feed = MagicMock()
    fake_feed.bozo = False
    fake_feed.entries = []
    fake_feed.feed = _feed_meta()
    fake_feed.status = 200
    fake_feed.headers = {
        "etag": 'W/"newetag"',
        "last-modified": "Mon, 01 Jan 2024 00:00:00 GMT",
    }

    with patch("hermione.ingest.streams.rss._parse_feed", new=AsyncMock(return_value=fake_feed)):
        _, etag, last_modified, _ = await fetch_feed("https://example.com/feed.xml")

    assert etag == 'W/"newetag"'
    assert last_modified == "Mon, 01 Jan 2024 00:00:00 GMT"


@pytest.mark.asyncio
async def test_fetch_feed_bozo_flag_logged_not_raised():
    fake_feed = MagicMock()
    fake_feed.bozo = True
    fake_feed.bozo_exception = Exception("bad xml")
    fake_feed.entries = [_entry(id="1", title="Still works")]
    fake_feed.feed = _feed_meta()
    fake_feed.status = 200
    fake_feed.headers = {}

    with patch("hermione.ingest.streams.rss._parse_feed", new=AsyncMock(return_value=fake_feed)):
        entries, _, _, not_modified = await fetch_feed("https://example.com/feed.xml")

    assert not_modified is False
    assert len(entries) == 1


@pytest.mark.asyncio
async def test_resolve_feed_title_uses_feed_title_and_falls_back():
    fake_feed = MagicMock()
    fake_feed.feed = _feed_meta(title="Netflix TechBlog - Medium")

    with patch("hermione.ingest.streams.rss._parse_feed", new=AsyncMock(return_value=fake_feed)):
        title = await resolve_feed_title("https://netflixtechblog.com/feed")

    assert title == "Netflix TechBlog - Medium"

    fake_missing = MagicMock()
    fake_missing.feed = _feed_meta(title="")

    with patch(
        "hermione.ingest.streams.rss._parse_feed", new=AsyncMock(return_value=fake_missing)
    ):
        title = await resolve_feed_title(
            "https://netflixtechblog.com/feed", fallback="https://netflixtechblog.com/feed"
        )

    assert title == "https://netflixtechblog.com/feed"


# ---------------------------------------------------------------------------
# acquire_rss_entry
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acquire_rss_entry_fetches_article():
    entry = _entry(id="1", link="https://example.com/article", title="My Article")
    feed_meta = _feed_meta()

    fake_acquired = AcquiredContent(
        raw_bytes=b"<html>article body</html>",
        content_type="text/html",
        title="Medium",
        meta={},
    )

    with patch(
        "hermione.ingest.streams.rss.acquire_url", new=AsyncMock(return_value=fake_acquired)
    ):
        result = await acquire_rss_entry(entry, feed_meta)

    assert isinstance(result, AcquiredContent)
    assert result.raw_bytes == b"<html>article body</html>"
    assert result.title == "My Article"
    assert result.meta["original_link"] == "https://example.com/article"
    assert result.meta["feed_title"] == "Test Feed"
    assert result.meta["rss_entry_title"] == "My Article"


@pytest.mark.asyncio
async def test_acquire_rss_entry_fallback_to_inline_on_fetch_error():
    entry = _entry(
        id="1",
        link="https://example.com/article",
        title="My Article",
        summary="Inline summary text",
    )
    feed_meta = _feed_meta()

    with patch(
        "hermione.ingest.streams.rss.acquire_url",
        new=AsyncMock(side_effect=Exception("fetch failed")),
    ):
        result = await acquire_rss_entry(entry, feed_meta)

    assert b"Inline summary text" in result.raw_bytes
    assert result.content_type == "text/plain"


@pytest.mark.asyncio
async def test_acquire_rss_entry_no_link_uses_inline():
    entry = _entry(id="1", link="", title="Title Only", summary="Summary content")
    feed_meta = _feed_meta()

    result = await acquire_rss_entry(entry, feed_meta)

    assert b"Summary content" in result.raw_bytes
    assert result.content_type == "text/plain"


@pytest.mark.asyncio
async def test_acquire_rss_entry_no_content_returns_empty():
    entry = _entry(id="1", link="", title="Empty Entry", summary="", content=[])
    feed_meta = _feed_meta()

    result = await acquire_rss_entry(entry, feed_meta)

    assert result.raw_bytes == b""
    assert result.content_type == "text/plain"
