"""Tests for the GitHub stream adapter (Stage 3)."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.streams.github import (
    _pr_to_acquired_content,
    compute_pr_content_hash,
    fetch_prs,
    poll_github_stream,
    pr_external_id,
)
from hermione.models.knowledge import StreamKind
from hermione.streams.service import create_stream

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_pr(
    number: int = 42,
    title: str = "Fix bug",
    body: str = "Description here",
    state: str = "open",
    updated_at: str = "2024-06-01T12:00:00Z",
    user_login: str = "alice",
    html_url: str = "https://github.com/owner/repo/pull/42",
    labels: list | None = None,
) -> dict:
    return {
        "number": number,
        "title": title,
        "body": body,
        "state": state,
        "updated_at": updated_at,
        "user": {"login": user_login},
        "html_url": html_url,
        "labels": labels or [],
        "assignees": [],
        "milestone": None,
        "created_at": "2024-06-01T10:00:00Z",
    }


# ---------------------------------------------------------------------------
# pr_external_id
# ---------------------------------------------------------------------------


def test_pr_external_id_format():
    assert pr_external_id("owner/repo", 42) == "owner/repo#42"
    assert pr_external_id("my-org/my-project", 1) == "my-org/my-project#1"


# ---------------------------------------------------------------------------
# compute_pr_content_hash
# ---------------------------------------------------------------------------


def test_compute_pr_content_hash_basic():
    pr = _make_pr(title="Fix bug", body="Desc", state="open")
    h = compute_pr_content_hash(pr)
    assert len(h) == 64


def test_compute_pr_content_hash_sensitive():
    pr1 = _make_pr(title="Fix bug", body="Desc", state="open")
    pr2 = _make_pr(title="Fix bug 2", body="Desc", state="open")
    assert compute_pr_content_hash(pr1) != compute_pr_content_hash(pr2)


# ---------------------------------------------------------------------------
# _pr_to_acquired_content
# ---------------------------------------------------------------------------


def test_pr_to_acquired_content_structure():
    pr = _make_pr(number=99, title="Add feature", body="Long description\nwith lines")
    acquired = _pr_to_acquired_content("alice/bob", pr)

    assert isinstance(acquired, AcquiredContent)
    assert acquired.content_type == "text/markdown"
    assert b"# Add feature" in acquired.raw_bytes
    assert b"Long description" in acquired.raw_bytes
    assert b"Author: alice" in acquired.raw_bytes
    assert acquired.meta["repo"] == "alice/bob"
    assert acquired.meta["number"] == 99
    assert acquired.meta["state"] == "open"


# ---------------------------------------------------------------------------
# fetch_prs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_prs_returns_prs():
    fake_page = [_make_pr(number=1), _make_pr(number=2)]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ) as mock_page:
        prs = await fetch_prs("owner/repo", token="fake", cursor=None)

    assert len(prs) == 2
    assert prs[0]["number"] == 1
    mock_page.assert_called_once()


@pytest.mark.asyncio
async def test_fetch_prs_respects_cursor():
    """PRs with updated_at older than the cursor must be skipped."""
    fake_page = [
        _make_pr(number=1, updated_at="2024-06-01T10:00:00Z"),  # old
        _make_pr(number=2, updated_at="2024-06-02T10:00:00Z"),  # new
    ]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ):
        prs = await fetch_prs(
            "owner/repo",
            token="fake",
            cursor="2024-06-01T12:00:00Z",
        )

    assert len(prs) == 1
    assert prs[0]["number"] == 2


@pytest.mark.asyncio
async def test_fetch_prs_follows_pagination():
    """If a Link header with 'next' is present, follow it."""
    page1 = [_make_pr(number=1)]
    page2 = [_make_pr(number=2)]

    async def _fake_page(repo, token, cursor, page):
        if page == 1:
            return (page1, "https://api.github.com/next?page=2")
        return (page2, None)

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(side_effect=_fake_page),
    ):
        prs = await fetch_prs("owner/repo", token="fake", cursor=None)

    assert len(prs) == 2
    assert prs[0]["number"] == 1
    assert prs[1]["number"] == 2


# ---------------------------------------------------------------------------
# poll_github_stream
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_poll_github_stream_ingests_new_prs():
    """End-to-end: stream poll discovers PRs and creates documents."""
    stream = await create_stream(
        kind=StreamKind.github,
        url="https://api.github.com/repos/owner/repo",
        config={"repos": ["owner/repo"]},
    )

    fake_prs = [_make_pr(number=5)]

    with (
        patch("hermione.ingest.streams.github._get_token", return_value="fake-token"),
        patch(
            "hermione.ingest.streams.github.fetch_prs",
            new=AsyncMock(return_value=fake_prs),
        ),
        patch(
            "hermione.ingest.streams.github.upsert_stream_item",
            new=AsyncMock(return_value=uuid.uuid4()),
        ) as mock_upsert,
        patch(
            "hermione.ingest.streams.github.write_ledger_entry",
            new=AsyncMock(return_value=1),
        ),
    ):
        await poll_github_stream(stream)

    mock_upsert.assert_called_once()
    call_args = mock_upsert.call_args
    assert call_args.kwargs["source_name"] == "github"
    assert call_args.kwargs["stream_id"] == stream.id
    assert call_args.kwargs["external_id"] == "owner/repo#5"


@pytest.mark.asyncio
async def test_poll_github_stream_no_token_disables():
    """Missing token should disable the stream immediately."""
    stream = await create_stream(
        kind=StreamKind.github,
        url="https://api.github.com/repos/owner/repo",
        config={"repos": ["owner/repo"]},
    )

    with (
        patch("hermione.ingest.streams.github._get_token", return_value=None),
        patch(
            "hermione.ingest.streams.github.disable_stream_immediately",
            new=AsyncMock(),
        ) as mock_disable,
    ):
        await poll_github_stream(stream)

    mock_disable.assert_called_once_with(stream.id, "No GitHub token found in keyring")


@pytest.mark.asyncio
async def test_poll_github_stream_rate_limit_warning():
    """A 403 rate-limit response should be treated as transient, not disable."""
    stream = await create_stream(
        kind=StreamKind.github,
        url="https://api.github.com/repos/owner/repo",
        config={"repos": ["owner/repo"]},
    )

    with (
        patch("hermione.ingest.streams.github._get_token", return_value="fake"),
        patch(
            "hermione.ingest.streams.github.fetch_prs",
            new=AsyncMock(side_effect=Exception("rate limited")),
        ),
        patch(
            "hermione.ingest.streams.github.record_stream_failure",
            new=AsyncMock(),
        ) as mock_fail,
    ):
        await poll_github_stream(stream)

    mock_fail.assert_called_once()
