"""Unit tests for the Slack summary-only adapter.

These tests deliberately exercise only pure or mocked boundaries: no Slack
workspace, OAuth exchange, or language model is required in CI.
"""

from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import pytest

from hermione.config import settings
from hermione.ingest.streams import slack


def _message(ts: str, text: str, **extra: object) -> dict:
    return {"ts": ts, "text": text, "user": "U123", **extra}


def test_slack_external_id_preserves_opaque_timestamp():
    assert (
        slack.slack_external_id("T123", "C123", "1724087700.000100")
        == "slack:v1:T123:C123:1724087700.000100"
    )


def test_thread_hash_detects_reply_and_edit_changes():
    original = [_message("1724087700.000100", "original")]
    changed = [_message("1724087700.000100", "edited")]
    with_reply = original + [_message("1724087710.000200", "reply")]

    assert slack._thread_hash(original) != slack._thread_hash(changed)
    assert slack._thread_hash(original) != slack._thread_hash(with_reply)


def test_persisted_markdown_contains_summary_not_message_projection():
    source_text = "Sensitive source sentence that must not be retained"
    rendered = slack._summary_markdown(
        slack.SlackSummary(text="A decision was recorded.", labels=["decision"]),
        title="#project conversation 1724087700.000100",
        message_count=2,
        updated_at="1724087710.000200",
    )

    assert "A decision was recorded." in rendered
    assert source_text not in rendered
    assert "2 messages" in rendered


def test_oauth_state_is_signed_and_short_lived(monkeypatch):
    monkeypatch.setattr(settings, "slack_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "slack_oauth_client_secret", "client-secret")
    monkeypatch.setattr(settings, "slack_oauth_redirect_uri", "http://localhost/callback")

    query = parse_qs(urlparse(slack.slack_oauth_authorize_url()).query)
    state = query["state"][0]
    assert slack._oauth_verifier(state)
    with pytest.raises(ValueError, match="invalid Slack OAuth state"):
        slack._oauth_verifier(state + "tampered")


@pytest.mark.asyncio
async def test_fetch_thread_rejects_partial_over_limit_thread(monkeypatch):
    monkeypatch.setattr(settings, "slack_max_messages_per_thread", 3)
    fake_get = AsyncMock(
        side_effect=[
            {
                "messages": [_message("1", "one"), _message("2", "two")],
                "response_metadata": {"next_cursor": "page-2"},
            },
            {
                "messages": [_message("3", "three"), _message("4", "four")],
                "response_metadata": {"next_cursor": ""},
            },
        ]
    )
    monkeypatch.setattr(slack, "_slack_get", fake_get)

    with pytest.raises(slack.SlackAPIError, match="thread_over_limit"):
        await slack._fetch_thread("token", "C123", "1")

    assert fake_get.call_count == 2
