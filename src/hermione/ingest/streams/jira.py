"""Jira stream adapter — polls issues via REST API, produces AcquiredContent."""

import logging
from datetime import datetime

import httpx
from sqlalchemy import select

from hermione.activity.recording import observe, outcome, sync
from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.service import compute_content_hash, update_document_source_meta
from hermione.models.knowledge import Stream, StreamTriageLedger, TriageDisposition
from hermione.streams.service import (
    disable_stream_immediately,
    record_stream_failure,
    record_stream_success,
    resolve_stream_secret,
    update_stream_cursor,
    upsert_stream_item,
)
from hermione.triage.service import write_ledger_entry
from hermione.understanding.evidence import TextPart

log = logging.getLogger(__name__)


async def _resolve_auth(stream: Stream) -> tuple[str | None, str | None]:
    """Resolve Jira auth from stream config and secret storage."""
    config = stream.config or {}
    email = config.get("email")
    if not email:
        return None, None
    token = await resolve_stream_secret(stream, legacy_account="token")
    if not token:
        return None, None
    return email, token


def issue_external_id(issue: dict) -> str:
    """Stable external id for a Jira issue: issue key."""
    return issue.get("key", "")


def _jira_to_iso(updated_at: str) -> datetime:
    """Parse Jira timestamp into a timezone-aware datetime."""
    return datetime.strptime(updated_at, "%Y-%m-%dT%H:%M:%S.%f%z")


def _extract_description(description: object) -> str:
    """Extract plain text from Jira description payload."""
    if description is None:
        return ""
    if isinstance(description, str):
        return description
    if not isinstance(description, dict):
        return str(description)

    # ADF tables, lists and quoted text can be nested more deeply than paragraphs.
    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("text"), str):
                yield node["text"]
            elif node.get("type") in {"mention", "emoji", "inlineCard"}:
                attributes = node.get("attrs") or {}
                visible = (
                    attributes.get("text") or attributes.get("shortName") or attributes.get("url")
                )
                if isinstance(visible, str):
                    yield visible
            for child in node.get("content", []):
                yield from walk(child)

    return "\n".join(walk(description))


def _extract_comments(issue: dict) -> str:
    """Extract plain text from Jira comments payload."""
    comments = issue.get("fields", {}).get("comment", {}).get("comments", [])
    lines: list[str] = []
    for comment in comments:
        author = (comment.get("author") or {}).get("displayName", "")
        body = _extract_description(comment.get("body"))
        if body.strip():
            prefix = f"{author}: " if author else ""
            lines.append(f"- {prefix}{body}")
    return "\n".join(lines)


def compute_issue_content_hash(issue: dict) -> str:
    """Hash over issue fields that should trigger reprocessing."""
    fields = issue.get("fields", {})
    return compute_content_hash(
        title=fields.get("summary", ""),
        body=(_extract_description(fields.get("description")) + "\n" + _extract_comments(issue)),
        state=(fields.get("status") or {}).get("name", ""),
    )


def _issue_to_acquired_content(site_url: str, issue: dict) -> AcquiredContent:
    """Fold a Jira issue into an AcquiredContent document."""
    fields = issue.get("fields", {})
    key = issue.get("key", "")
    summary = fields.get("summary", "")
    description = _extract_description(fields.get("description"))
    status = (fields.get("status") or {}).get("name", "")
    issue_type = (fields.get("issuetype") or {}).get("name", "")
    comments = _extract_comments(issue)
    issue_url = f"{site_url.rstrip('/')}/browse/{key}" if key else site_url

    folded = (
        f"# {key}: {summary}\n\n"
        f"Type: {issue_type}\n"
        f"Status: {status}\n"
        f"URL: {issue_url}\n\n"
        f"## Description\n\n{description}\n\n"
        f"## Comments\n\n{comments}"
    )

    meta = {
        "project": key.split("-", 1)[0] if "-" in key else None,
        "key": key,
        "issue_type": issue_type,
        "status": status,
        "priority": (fields.get("priority") or {}).get("name"),
        "assignee": (fields.get("assignee") or {}).get("displayName"),
        "reporter": (fields.get("reporter") or {}).get("displayName"),
        "labels": fields.get("labels") or [],
        "components": [c.get("name") for c in (fields.get("components") or [])],
        "created_at": fields.get("created"),
        "updated_at": fields.get("updated"),
        "url": issue_url,
    }

    return AcquiredContent(
        raw_bytes=folded.encode("utf-8"),
        content_type="text/markdown",
        title=f"{key}: {summary}" if key else summary,
        meta=meta,
        structured={**meta, "summary": summary},
        text_parts=(
            TextPart(id="description", text=description, pointer="/fields/description"),
            *(
                TextPart(
                    id=f"comment:{comment.get('id', index)}",
                    text=_extract_description(comment.get("body")),
                    pointer=f"/fields/comment/comments/{index}/body",
                    author=(comment.get("author") or {}).get("displayName"),
                    timestamp=comment.get("created"),
                )
                for index, comment in enumerate((fields.get("comment") or {}).get("comments", []))
            ),
        ),
        coverage={
            "description": "acquired",
            "comments": "acquired_page",
            "comments_total": (fields.get("comment") or {}).get("total"),
            "comments_acquired": len((fields.get("comment") or {}).get("comments", [])),
        },
    )


async def _get_issues_page(
    site_url: str,
    email: str,
    token: str,
    jql: str,
    start_at: int = 0,
    max_results: int = 50,
) -> tuple[dict, bool]:
    """Fetch one page of Jira issues. Returns (payload, has_more)."""
    url = f"{site_url.rstrip('/')}/rest/api/3/search"
    params = {
        "jql": jql,
        "startAt": start_at,
        "maxResults": max_results,
        "fields": (
            "summary,description,status,issuetype,priority,assignee,reporter,"
            "labels,components,created,updated,comment"
        ),
    }
    headers = {
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url, params=params, headers=headers, auth=(email, token))
        resp.raise_for_status()
        payload = resp.json()

    total = payload.get("total", 0)
    has_more = (start_at + max_results) < total
    return payload, has_more


async def fetch_issues(
    site_url: str,
    email: str,
    token: str,
    jql: str,
    cursor: str | None = None,
) -> list[dict]:
    """Fetch Jira issues, following pagination and filtering by cursor."""
    all_issues: list[dict] = []
    start_at = 0
    max_results = 50

    while True:
        payload, has_more = await _get_issues_page(
            site_url,
            email,
            token,
            jql,
            start_at=start_at,
            max_results=max_results,
        )
        all_issues.extend(payload.get("issues", []))
        if not has_more:
            break
        start_at += max_results
        if start_at > 500:
            log.warning("jira fetch_issues pagination exceeded 500 results for %s", site_url)
            break

    if cursor:
        cursor_dt = _jira_to_iso(cursor)
        all_issues = [
            issue
            for issue in all_issues
            if _jira_to_iso(
                (issue.get("fields", {}) or {}).get("updated", "1970-01-01T00:00:00.000+0000")
            )
            > cursor_dt
        ]

    log.info("jira fetch_issues: %d issues for %s since %s", len(all_issues), site_url, cursor)
    return all_issues


@sync
async def poll_jira_stream(stream: Stream) -> None:
    """Poll a Jira stream: discover issues, classify changes, ingest or update."""
    from hermione.streams.service import stream_poll_lock

    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            log.info("jira stream %s: poll already in progress, skipping", stream.id)
            return
        await _poll_jira_stream(stream)


async def _poll_jira_stream(stream: Stream) -> None:
    email, token = await _resolve_auth(stream)
    if not email or not token:
        await disable_stream_immediately(stream.id, "No stored Jira credentials found")
        return

    config = stream.config or {}
    site_url = config.get("site_url") or stream.url
    project = config.get("project")
    jql = config.get("jql")
    if not jql and project:
        jql = f"project = {project}"
    if not jql:
        log.error("jira stream %s has no project/jql in config", stream.id)
        await record_stream_failure(stream.id, "No project or jql configured", threshold=5)
        return

    cursor = stream.cursor or {}
    since = cursor.get("updated")
    highest_cursor: str | None = None

    try:
        issues = await fetch_issues(site_url, email, token, jql, cursor=since)

        observe("discovered", len(issues))
        for issue in issues:
            external_id = issue_external_id(issue)
            fields = issue.get("fields", {})
            new_version = fields.get("updated", "")
            new_hash = compute_issue_content_hash(issue)

            async with async_session() as session:
                result = await session.execute(
                    select(StreamTriageLedger).where(
                        StreamTriageLedger.stream_id == stream.id,
                        StreamTriageLedger.external_id == external_id,
                    )
                )
                ledger_row = result.scalar_one_or_none()

            if ledger_row is None:
                acquired = _issue_to_acquired_content(site_url, issue)
                doc_id = await upsert_stream_item(
                    acquired=acquired,
                    source_name="jira",
                    stream_id=stream.id,
                    external_id=external_id,
                )
                await write_ledger_entry(
                    stream_id=stream.id,
                    external_id=external_id,
                    disposition=TriageDisposition.indexed,
                    decided_by_rule="jira_new",
                    policy_version="1.0",
                    source_version=new_version,
                    content_hash=new_hash,
                    document_id=doc_id,
                )
            elif ledger_row.source_version == new_version:
                observe("unchanged")
                log.debug(
                    "jira stream %s: %s unchanged (version %s)",
                    stream.id,
                    external_id,
                    new_version,
                )
            elif ledger_row.content_hash == new_hash:
                await update_document_source_meta(
                    ledger_row.document_id,
                    _issue_to_acquired_content(site_url, issue).meta,
                    acquired=_issue_to_acquired_content(site_url, issue),
                )
                await write_ledger_entry(
                    stream_id=stream.id,
                    external_id=external_id,
                    disposition=TriageDisposition.indexed,
                    decided_by_rule="jira_meta_update",
                    policy_version="1.0",
                    source_version=new_version,
                    content_hash=new_hash,
                    document_id=ledger_row.document_id,
                )
            else:
                acquired = _issue_to_acquired_content(site_url, issue)
                doc_id = await upsert_stream_item(
                    acquired=acquired,
                    source_name="jira",
                    stream_id=stream.id,
                    external_id=external_id,
                )
                await write_ledger_entry(
                    stream_id=stream.id,
                    external_id=external_id,
                    disposition=TriageDisposition.indexed,
                    decided_by_rule="jira_content_update",
                    policy_version="1.0",
                    source_version=new_version,
                    content_hash=new_hash,
                    document_id=doc_id,
                )

            if new_version and (
                highest_cursor is None or _jira_to_iso(new_version) > _jira_to_iso(highest_cursor)
            ):
                highest_cursor = new_version

        if highest_cursor:
            await update_stream_cursor(stream.id, {"updated": highest_cursor})

        await record_stream_success(stream.id)

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            await disable_stream_immediately(stream.id, "Jira auth failed (401)")
        elif exc.response.status_code in {403, 429}:
            msg = f"Jira rate limit or forbidden ({exc.response.status_code})"
            log.warning("jira stream %s: %s", stream.id, msg)
            await record_stream_failure(stream.id, msg, threshold=10)
        else:
            await record_stream_failure(stream.id, str(exc), threshold=5)
    except Exception as exc:
        log.exception("jira stream %s: poll failed", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)
