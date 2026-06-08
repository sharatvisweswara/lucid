"""Tests for MCP feed management tools."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from hermione.mcp.server import mcp
from hermione.models.knowledge import StreamKind
from hermione.streams.service import create_stream, get_streams


def _get_tool(name: str):
    """Return the registered MCP tool function by name."""
    for tool in mcp._tool_manager._tools.values():
        if tool.name == name:
            return tool.fn
    raise KeyError(f"MCP tool {name!r} not found")


# ---------------------------------------------------------------------------
# add_feed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_feed_creates_stream():
    with (
        patch("hermione.ingest.streams.rss._is_private_ip", return_value=False),
        patch(
            "hermione.ingest.streams.rss._parse_feed",
            new=AsyncMock(return_value=_fake_parsed_feed("My Feed")),
        ),
        patch("feedparser.parse", return_value=_fake_parsed_feed("My Feed")),
    ):
        result = await _get_tool("add_feed")(url="https://mcp-add.example.com/feed")

    assert "mcp-add" in result or "My Feed" in result


@pytest.mark.asyncio
async def test_add_feed_ssrf_blocked():
    with patch("hermione.ingest.streams.rss._is_private_ip", return_value=True):
        result = await _get_tool("add_feed")(url="https://192.168.1.1/feed")

    assert "public" in result.lower() or "block" in result.lower() or "private" in result.lower()


@pytest.mark.asyncio
async def test_add_feed_title_strips_markdown_metacharacters():
    """Feed titles must be sanitized before appearing in MCP responses (prompt injection guard)."""
    with (
        patch("hermione.ingest.streams.rss._is_private_ip", return_value=False),
        patch(
            "hermione.ingest.streams.rss._parse_feed",
            new=AsyncMock(return_value=_fake_parsed_feed("[Injected](evil://x)")),
        ),
        patch("feedparser.parse", return_value=_fake_parsed_feed("[Injected](evil://x)")),
    ):
        result = await _get_tool("add_feed")(url="https://mcp-safe.example.com/feed")

    assert "evil://" not in result
    assert "[Injected]" not in result


# ---------------------------------------------------------------------------
# list_feeds
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_feeds_returns_feeds():
    await create_stream(
        kind=StreamKind.rss, url="https://mcp-list.example.com/feed", title="MCP List"
    )
    result = await _get_tool("list_feeds")()
    assert "MCP List" in result or "mcp-list" in result


@pytest.mark.asyncio
async def test_list_feeds_empty():
    result = await _get_tool("list_feeds")()
    # Either returns "no feeds" message or a list; must not crash
    assert isinstance(result, str)


@pytest.mark.asyncio
async def test_list_feeds_strips_markdown_metacharacters():
    """Feed titles with Markdown metacharacters must be sanitized in list output."""
    await create_stream(
        kind=StreamKind.rss,
        url="https://mcp-inject.example.com/feed",
        title="](evil://x) [injected",
    )
    result = await _get_tool("list_feeds")()
    assert "evil://" not in result


# ---------------------------------------------------------------------------
# remove_feed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_remove_feed_removes_stream():
    stream = await create_stream(
        kind=StreamKind.rss, url="https://mcp-remove.example.com/feed", title="MCP Remove"
    )
    result = await _get_tool("remove_feed")(stream_id=str(stream.id))
    assert "removed" in result.lower() or str(stream.id)[:8] in result

    streams = await get_streams()
    assert not any(s.id == stream.id for s in streams)


@pytest.mark.asyncio
async def test_remove_feed_not_found():
    result = await _get_tool("remove_feed")(stream_id=str(uuid.uuid4()))
    assert "not found" in result.lower() or "no feed" in result.lower()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _fake_parsed_feed(title: str):
    """Build a minimal feedparser-like result object."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    feed_meta = SimpleNamespace(title=title, link="https://example.com")
    fake = MagicMock()
    fake.bozo = False
    fake.entries = []
    fake.feed = feed_meta
    fake.status = 200
    fake.headers = {}
    return fake
