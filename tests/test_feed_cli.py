"""Tests for split-mode RSS feed CLI commands."""

import uuid
from unittest.mock import patch

from typer.testing import CliRunner

from hermione.cli.api_client import CLIAPIError
from hermione.cli.app import app

runner = CliRunner()


class _FakeClient:
    def __init__(
        self,
        *,
        add_stream=None,
        streams=None,
        delete_stream=None,
        poll_stream=None,
        reset_stream_cursor=None,
    ):
        self._add_stream = add_stream or (lambda url: {"id": str(uuid.uuid4()), "url": url})
        self._streams = streams or (lambda: [])
        self._delete_stream = delete_stream or (lambda _stream_id: None)
        self._poll_stream = poll_stream or (lambda stream_id: {"id": stream_id, "url": "https://x"})
        self._reset_stream_cursor = reset_stream_cursor or (lambda _stream_id: None)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        return None

    def add_rss_stream(self, url: str):
        return self._add_stream(url)

    def streams(self):
        return self._streams()

    def delete_stream(self, stream_id: str):
        return self._delete_stream(stream_id)

    def poll_stream(self, stream_id: str):
        return self._poll_stream(stream_id)

    def reset_stream_cursor(self, stream_id: str):
        return self._reset_stream_cursor(stream_id)


# ---------------------------------------------------------------------------
# feed list
# ---------------------------------------------------------------------------


def test_feed_list_shows_stream():
    fake_stream = {
        "id": str(uuid.uuid4()),
        "url": "https://listed.example.com/feed",
        "title": "Listed Feed",
        "enabled": True,
        "consecutive_failures": 0,
        "last_polled_at": None,
    }
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(streams=lambda: [fake_stream]),
    ):
        result = runner.invoke(app, ["feed", "list"])
    assert result.exit_code == 0
    assert "Listed Feed" in result.output


def test_feed_list_empty():
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(streams=lambda: []),
    ):
        result = runner.invoke(app, ["feed", "list"])
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# feed add
# ---------------------------------------------------------------------------


def test_feed_add_creates_stream():
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(
            add_stream=lambda url: {
                "id": str(uuid.uuid4()),
                "url": url,
                "title": "New Feed",
            }
        ),
    ):
        result = runner.invoke(app, ["feed", "add", "https://new.example.com/feed"])

    assert result.exit_code == 0, result.output
    assert "new.example.com" in result.output or "New Feed" in result.output


def test_feed_add_duplicate_informs_user():
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(
            add_stream=lambda _url: (_ for _ in ()).throw(
                CLIAPIError("stream_exists", "a rss stream for this URL already exists", 409)
            )
        ),
    ):
        result = runner.invoke(app, ["feed", "add", "https://dup-cli.example.com/feed"])

    assert result.exit_code == 1
    assert "already" in result.output.lower() or "exists" in result.output.lower()


def test_feed_add_ssrf_blocked():
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(
            add_stream=lambda _url: (_ for _ in ()).throw(
                CLIAPIError("ssrf_blocked", "blocked private feed URL", 400)
            )
        ),
    ):
        result = runner.invoke(app, ["feed", "add", "https://192.168.1.1/feed"])

    output = result.output.lower()
    assert result.exit_code == 1
    assert "block" in output or "private" in output


# ---------------------------------------------------------------------------
# feed remove
# ---------------------------------------------------------------------------


def test_feed_remove_deletes_stream():
    stream_id = str(uuid.uuid4())
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(delete_stream=lambda _stream_id: None),
    ):
        result = runner.invoke(app, ["feed", "remove", stream_id])
    assert result.exit_code == 0


def test_feed_remove_not_found():
    fake_id = str(uuid.uuid4())
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(
            delete_stream=lambda _stream_id: (_ for _ in ()).throw(
                CLIAPIError("not_found", "stream not found", 404)
            )
        ),
    ):
        result = runner.invoke(app, ["feed", "remove", fake_id])
    assert result.exit_code == 1
    assert "not found" in result.output.lower()


# ---------------------------------------------------------------------------
# feed reset-cursor
# ---------------------------------------------------------------------------


def test_feed_reset_cursor():
    stream_id = str(uuid.uuid4())
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(reset_stream_cursor=lambda _stream_id: None),
    ):
        result = runner.invoke(app, ["feed", "reset-cursor", stream_id])
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# feed poll
# ---------------------------------------------------------------------------


def test_feed_poll_by_id():
    stream_id = str(uuid.uuid4())
    with patch(
        "hermione.cli.app._require_api_client",
        return_value=_FakeClient(
            poll_stream=lambda stream_id: {
                "id": stream_id,
                "url": "https://poll-cli.example.com/feed",
                "title": "Poll Feed",
            }
        ),
    ):
        result = runner.invoke(app, ["feed", "poll", stream_id])

    assert result.exit_code == 0
