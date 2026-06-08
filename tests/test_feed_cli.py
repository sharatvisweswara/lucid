"""Tests for hermione feed CLI commands."""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from typer.testing import CliRunner

from hermione.cli.app import app
from hermione.models.knowledge import StreamKind
from hermione.streams.service import create_stream, get_streams

runner = CliRunner()


def _make_stream_sync(url="https://test.example.com/feed", title="Test Feed") -> str:
    stream = asyncio.run(create_stream(kind=StreamKind.rss, url=url, title=title))
    return str(stream.id)


def _fake_feed(title="My Feed", entries=None):
    feed_meta = SimpleNamespace(title=title, link="https://example.com")
    fake = MagicMock()
    fake.bozo = False
    fake.entries = entries or []
    fake.feed = feed_meta
    fake.status = 200
    fake.headers = {}
    return fake


# ---------------------------------------------------------------------------
# feed list
# ---------------------------------------------------------------------------


def test_feed_list_shows_stream():
    _make_stream_sync("https://listed.example.com/feed", "Listed Feed")
    result = runner.invoke(app, ["feed", "list"])
    assert result.exit_code == 0
    assert "Listed Feed" in result.output


def test_feed_list_empty():
    result = runner.invoke(app, ["feed", "list"])
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# feed add
# ---------------------------------------------------------------------------


def test_feed_add_creates_stream():
    with (
        patch(
            "hermione.ingest.streams.rss._parse_feed",
            new=AsyncMock(return_value=_fake_feed(title="New Feed")),
        ),
        patch("hermione.ingest.streams.rss._is_private_ip", return_value=False),
        patch("feedparser.parse", return_value=_fake_feed(title="New Feed")),
    ):
        result = runner.invoke(app, ["feed", "add", "https://new.example.com/feed"])

    assert result.exit_code == 0, result.output
    assert "new.example.com" in result.output or "New Feed" in result.output


def test_feed_add_duplicate_informs_user():
    _make_stream_sync("https://dup-cli.example.com/feed", "Dup")
    with (
        patch(
            "hermione.ingest.streams.rss._parse_feed",
            new=AsyncMock(return_value=_fake_feed(title="Dup")),
        ),
        patch("hermione.ingest.streams.rss._is_private_ip", return_value=False),
        patch("feedparser.parse", return_value=_fake_feed(title="Dup")),
    ):
        result = runner.invoke(app, ["feed", "add", "https://dup-cli.example.com/feed"])

    assert result.exit_code == 0
    assert "already" in result.output.lower() or "exists" in result.output.lower()


def test_feed_add_ssrf_blocked():
    with patch("hermione.ingest.streams.rss._is_private_ip", return_value=True):
        result = runner.invoke(app, ["feed", "add", "https://192.168.1.1/feed"])

    output = result.output.lower()
    assert result.exit_code != 0 or "block" in output or "private" in output


# ---------------------------------------------------------------------------
# feed remove
# ---------------------------------------------------------------------------


def test_feed_remove_deletes_stream():
    stream_id = _make_stream_sync("https://to-remove.example.com/feed")
    result = runner.invoke(app, ["feed", "remove", stream_id])
    assert result.exit_code == 0

    streams = asyncio.run(get_streams())
    assert not any(str(s.id) == stream_id for s in streams)


def test_feed_remove_not_found():
    fake_id = str(uuid.uuid4())
    result = runner.invoke(app, ["feed", "remove", fake_id])
    assert result.exit_code == 0
    assert "not found" in result.output.lower() or "no stream" in result.output.lower()


# ---------------------------------------------------------------------------
# feed reset-cursor
# ---------------------------------------------------------------------------


def test_feed_reset_cursor():
    stream_id = _make_stream_sync("https://cursor-cli.example.com/feed")
    result = runner.invoke(app, ["feed", "reset-cursor", stream_id])
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# feed poll
# ---------------------------------------------------------------------------


def test_feed_poll_by_id():
    stream_id = _make_stream_sync("https://poll-cli.example.com/feed")
    with (
        patch(
            "hermione.ingest.streams.rss._parse_feed",
            new=AsyncMock(return_value=_fake_feed()),
        ),
        patch("hermione.ingest.streams.rss._is_private_ip", return_value=False),
    ):
        result = runner.invoke(app, ["feed", "poll", stream_id])

    assert result.exit_code == 0
