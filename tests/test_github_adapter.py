"""Tests for the GitHub stream adapter (Stage 3)."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.streams.github import (
    _DEFAULT_LOOKBACK_DAYS,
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


def _utc_now_iso() -> str:
    """Return the current UTC time in the same format GitHub uses."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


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
    now_iso = _utc_now_iso()
    fake_page = [_make_pr(number=1, updated_at=now_iso), _make_pr(number=2, updated_at=now_iso)]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ) as mock_page:
        prs = await fetch_prs("owner/repo", token="fake", cursor=None)

    assert len(prs) == 2
    # Descending fetch reversed back to ascending => order is flipped.
    assert prs[0]["number"] == 2
    assert prs[1]["number"] == 1
    # When cursor is None, direction should be "desc" for 7-day look-back.
    assert mock_page.call_args.kwargs["direction"] == "desc"


@pytest.mark.asyncio
async def test_fetch_prs_respects_cursor():
    """PRs with updated_at older than the cursor must be skipped."""
    now = datetime.now(UTC)
    old = (now - timedelta(days=2)).isoformat().replace("+00:00", "Z")
    new = (now - timedelta(hours=12)).isoformat().replace("+00:00", "Z")
    cursor = (now - timedelta(days=1)).isoformat().replace("+00:00", "Z")

    fake_page = [
        _make_pr(number=1, updated_at=old),
        _make_pr(number=2, updated_at=new),
    ]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ) as mock_page:
        prs = await fetch_prs(
            "owner/repo",
            token="fake",
            cursor=cursor,
        )

    assert len(prs) == 1
    assert prs[0]["number"] == 2
    # We always fetch descending and bound with effective_since.
    assert mock_page.call_args.kwargs["direction"] == "desc"


@pytest.mark.asyncio
async def test_fetch_prs_limits_to_7_days_without_cursor():
    """Without a cursor, PRs older than the default look-back are dropped."""
    now = datetime.now(UTC)
    recent = now.isoformat().replace("+00:00", "Z")
    old = (now - timedelta(days=_DEFAULT_LOOKBACK_DAYS + 1)).isoformat().replace("+00:00", "Z")

    fake_page = [
        _make_pr(number=1, updated_at=recent),
        _make_pr(number=2, updated_at=old),
    ]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ):
        prs = await fetch_prs("owner/repo", token="fake", cursor=None)

    assert len(prs) == 1
    assert prs[0]["number"] == 1


@pytest.mark.asyncio
async def test_fetch_prs_stops_pagination_on_old_prs():
    """Pagination stops early when a page contains PRs older than the look-back."""
    now = datetime.now(UTC)
    recent = now.isoformat().replace("+00:00", "Z")
    old = (now - timedelta(days=_DEFAULT_LOOKBACK_DAYS + 1)).isoformat().replace("+00:00", "Z")

    page1 = [_make_pr(number=1, updated_at=recent)]
    page2 = [_make_pr(number=2, updated_at=old)]

    class FakePage:
        def __init__(self):
            self.call_count = 0

        def __call__(self, *args, **kwargs):
            self.call_count += 1
            if self.call_count == 1:
                return (page1, "https://api.github.com/next?page=2")
            return (page2, None)

    fake = FakePage()

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(side_effect=fake),
    ):
        prs = await fetch_prs("owner/repo", token="fake", cursor=None)

    assert len(prs) == 1
    assert prs[0]["number"] == 1


@pytest.mark.asyncio
async def test_fetch_prs_cursor_older_than_window_is_clamped_to_window():
    """Long pauses should not backfill beyond the bounded look-back window."""
    now = datetime.now(UTC)
    # Newer than look-back window -> included.
    recent = (now - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    # Older than look-back window -> excluded, even if cursor is very old.
    very_old = (
        now - timedelta(days=_DEFAULT_LOOKBACK_DAYS + 30)
    ).isoformat().replace("+00:00", "Z")

    fake_page = [
        _make_pr(number=1, updated_at=recent),
        _make_pr(number=2, updated_at=very_old),
    ]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ):
        prs = await fetch_prs(
            "owner/repo",
            token="fake",
            cursor="2020-01-01T00:00:00Z",
        )

    assert len(prs) == 1
    assert prs[0]["number"] == 1


@pytest.mark.asyncio
async def test_fetch_prs_cursor_newer_than_window_uses_cursor_bound():
    """When cursor is more recent than look-back start, cursor should be the bound."""
    now = datetime.now(UTC)
    newer_than_cursor = (now - timedelta(minutes=30)).isoformat().replace("+00:00", "Z")
    older_than_cursor = (now - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    cursor = (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z")

    fake_page = [
        _make_pr(number=1, updated_at=newer_than_cursor),
        _make_pr(number=2, updated_at=older_than_cursor),
    ]

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(return_value=(fake_page, None)),
    ):
        prs = await fetch_prs(
            "owner/repo",
            token="fake",
            cursor=cursor,
        )

    assert len(prs) == 1
    assert prs[0]["number"] == 1


@pytest.mark.asyncio
async def test_fetch_prs_follows_pagination():
    """If a Link header with 'next' is present, follow it."""
    now_iso = _utc_now_iso()
    page1 = [_make_pr(number=1, updated_at=now_iso)]
    page2 = [_make_pr(number=2, updated_at=now_iso)]

    async def _fake_page(repo, token, cursor, page, direction):  # noqa: ARG001
        if page == 1:
            return (page1, "https://api.github.com/next?page=2")
        return (page2, None)

    with patch(
        "hermione.ingest.streams.github._get_prs_page",
        new=AsyncMock(side_effect=_fake_page),
    ):
        prs = await fetch_prs("owner/repo", token="fake", cursor=None)

    assert len(prs) == 2
    assert prs[0]["number"] == 2
    assert prs[1]["number"] == 1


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
        patch(
            "hermione.ingest.streams.github._get_token",
            new=AsyncMock(return_value="fake-token"),
        ),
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
        patch("hermione.ingest.streams.github._get_token", new=AsyncMock(return_value=None)),
        patch(
            "hermione.ingest.streams.github.disable_stream_immediately",
            new=AsyncMock(),
        ) as mock_disable,
    ):
        await poll_github_stream(stream)

    mock_disable.assert_called_once_with(stream.id, "No stored GitHub token found")


@pytest.mark.asyncio
async def test_poll_github_stream_rate_limit_warning():
    """A 403 rate-limit response should be treated as transient, not disable."""
    stream = await create_stream(
        kind=StreamKind.github,
        url="https://api.github.com/repos/owner/repo",
        config={"repos": ["owner/repo"]},
    )

    with (
        patch("hermione.ingest.streams.github._get_token", new=AsyncMock(return_value="fake")),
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
