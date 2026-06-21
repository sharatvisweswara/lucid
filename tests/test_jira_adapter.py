"""Tests for the Jira stream adapter (Stage 4)."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.streams.jira import (
    _issue_to_acquired_content,
    compute_issue_content_hash,
    fetch_issues,
    issue_external_id,
    poll_jira_stream,
)
from hermione.models.knowledge import StreamKind
from hermione.streams.service import create_stream


def _make_issue(
    key: str = "ABC-123",
    summary: str = "Fix bug",
    description: str = "Details",
    status: str = "To Do",
    updated: str = "2024-06-01T12:00:00.000+0000",
) -> dict:
    return {
        "id": "10001",
        "key": key,
        "self": f"https://example.atlassian.net/rest/api/3/issue/{key}",
        "fields": {
            "summary": summary,
            "description": description,
            "status": {"name": status},
            "issuetype": {"name": "Task"},
            "priority": {"name": "Medium"},
            "assignee": {"displayName": "Alice"},
            "reporter": {"displayName": "Bob"},
            "labels": ["backend"],
            "components": [{"name": "API"}],
            "created": "2024-06-01T10:00:00.000+0000",
            "updated": updated,
            "comment": {"comments": []},
        },
    }


def test_issue_external_id_uses_key():
    assert issue_external_id(_make_issue("XYZ-9")) == "XYZ-9"


def test_compute_issue_content_hash_changes_on_content_change():
    i1 = _make_issue(summary="A", description="B", status="To Do")
    i2 = _make_issue(summary="A2", description="B", status="To Do")
    assert compute_issue_content_hash(i1) != compute_issue_content_hash(i2)


def test_issue_to_acquired_content_structure():
    issue = _make_issue(key="ABC-99", summary="Add endpoint", description="Long text")
    acquired = _issue_to_acquired_content("https://example.atlassian.net", issue)

    assert isinstance(acquired, AcquiredContent)
    assert acquired.content_type == "text/markdown"
    assert b"# ABC-99: Add endpoint" in acquired.raw_bytes
    assert b"Long text" in acquired.raw_bytes
    assert acquired.meta["key"] == "ABC-99"
    assert acquired.meta["status"] == "To Do"


@pytest.mark.asyncio
async def test_fetch_issues_returns_issues():
    payload = {
        "issues": [_make_issue("ABC-1"), _make_issue("ABC-2")],
        "startAt": 0,
        "maxResults": 50,
    }

    with patch(
        "hermione.ingest.streams.jira._get_issues_page",
        new=AsyncMock(return_value=(payload, False)),
    ) as mock_page:
        issues = await fetch_issues(
            site_url="https://example.atlassian.net",
            email="user@example.com",
            token="fake",
            jql="project = ABC",
            cursor=None,
        )

    assert len(issues) == 2
    assert issues[0]["key"] == "ABC-1"
    mock_page.assert_called_once()


@pytest.mark.asyncio
async def test_fetch_issues_respects_cursor():
    payload = {
        "issues": [
            _make_issue("ABC-1", updated="2024-06-01T10:00:00.000+0000"),
            _make_issue("ABC-2", updated="2024-06-02T10:00:00.000+0000"),
        ],
        "startAt": 0,
        "maxResults": 50,
    }

    with patch(
        "hermione.ingest.streams.jira._get_issues_page",
        new=AsyncMock(return_value=(payload, False)),
    ):
        issues = await fetch_issues(
            site_url="https://example.atlassian.net",
            email="user@example.com",
            token="fake",
            jql="project = ABC",
            cursor="2024-06-01T12:00:00.000+0000",
        )

    assert len(issues) == 1
    assert issues[0]["key"] == "ABC-2"


@pytest.mark.asyncio
async def test_poll_jira_stream_ingests_new_issues():
    stream = await create_stream(
        kind=StreamKind.jira,
        url="https://example.atlassian.net",
        config={
            "site_url": "https://example.atlassian.net",
            "project": "ABC",
            "email": "user@example.com",
            "secret_ref": "jira/test",
        },
    )

    with (
        patch(
            "hermione.ingest.streams.jira._resolve_auth",
            new=AsyncMock(return_value=("user@example.com", "fake-token")),
        ),
        patch(
            "hermione.ingest.streams.jira.fetch_issues",
            new=AsyncMock(return_value=[_make_issue("ABC-5")]),
        ),
        patch(
            "hermione.ingest.streams.jira.upsert_stream_item",
            new=AsyncMock(return_value=uuid.uuid4()),
        ) as mock_upsert,
        patch(
            "hermione.ingest.streams.jira.write_ledger_entry",
            new=AsyncMock(return_value=1),
        ),
    ):
        await poll_jira_stream(stream)

    mock_upsert.assert_called_once()
    assert mock_upsert.call_args.kwargs["source_name"] == "jira"
    assert mock_upsert.call_args.kwargs["external_id"] == "ABC-5"


@pytest.mark.asyncio
async def test_poll_jira_stream_missing_auth_disables():
    stream = await create_stream(
        kind=StreamKind.jira,
        url="https://example.atlassian.net",
        config={"site_url": "https://example.atlassian.net", "project": "ABC"},
    )

    with (
        patch(
            "hermione.ingest.streams.jira._resolve_auth",
            new=AsyncMock(return_value=(None, None)),
        ),
        patch(
            "hermione.ingest.streams.jira.disable_stream_immediately",
            new=AsyncMock(),
        ) as mock_disable,
    ):
        await poll_jira_stream(stream)

    mock_disable.assert_called_once()
