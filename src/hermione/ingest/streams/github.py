"""GitHub stream adapter — polls PRs via REST API, produces AcquiredContent."""

import logging
from datetime import UTC, datetime, timedelta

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

_GITHUB_API_BASE = "https://api.github.com"
_DEFAULT_LOOKBACK_DAYS = 14


async def _get_token(stream: Stream) -> str | None:
    """Resolve the GitHub personal access token from secret storage."""
    return await resolve_stream_secret(stream, legacy_account="token")


def pr_external_id(repo: str, number: int) -> str:
    """Stable external id for a PR: owner/repo#number."""
    return f"{repo}#{number}"


def compute_pr_content_hash(pr: dict) -> str:
    """Hash over the meaningful PR fields that should trigger reprocessing."""
    return compute_content_hash(
        title=pr.get("title", ""),
        body=pr.get("body") or "",
        state=pr.get("state", ""),
    )


def _unescape_github_markdown(text: str) -> str:
    """Strip backslash-escaping that GitHub adds to markdown special characters."""
    import re  # noqa: PLC0415

    return re.sub(r"\\([_*`\[\]()#+\-.!])", r"\1", text)


def _pr_to_acquired_content(repo: str, pr: dict) -> AcquiredContent:
    """Fold a GitHub PR into an AcquiredContent document."""
    title = _unescape_github_markdown(pr.get("title", ""))
    body = pr.get("body") or ""
    state = pr.get("state", "")
    author = pr.get("user", {}).get("login", "")
    url = pr.get("html_url", "")

    folded = f"# {title}\n\nAuthor: {author}\nState: {state}\nURL: {url}\n\n{body}"

    meta = {
        "repo": repo,
        "number": pr.get("number"),
        "author": author,
        "state": state,
        "labels": [label.get("name") for label in pr.get("labels", [])],
        "assignees": [a.get("login") for a in pr.get("assignees", [])],
        "milestone": pr.get("milestone", {}).get("title") if pr.get("milestone") else None,
        "created_at": pr.get("created_at"),
        "updated_at": pr.get("updated_at"),
        "url": url,
    }

    return AcquiredContent(
        raw_bytes=folded.encode("utf-8"),
        content_type="text/markdown",
        title=title,
        meta=meta,
        structured={**meta, "title": pr.get("title", "")},
        text_parts=(TextPart(id="body", text=body, pointer="/body", author=author),),
        coverage={"body": "acquired", "comments": "not_fetched"},
    )


async def _get_prs_page(
    repo: str,
    token: str,
    cursor: str | None,
    page: int = 1,
    direction: str = "asc",
) -> tuple[list[dict], str | None]:
    """Fetch one page of PRs from the GitHub REST API.

    Returns (prs, next_url).  next_url is None when there are no more pages.
    """
    url = f"{_GITHUB_API_BASE}/repos/{repo}/pulls"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    params: dict[str, str | int] = {
        "state": "all",
        "sort": "updated",
        "direction": direction,
        "per_page": 100,
        "page": page,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url, headers=headers, params=params)
        resp.raise_for_status()
        prs = resp.json()

    # Parse Link header for pagination
    next_url = None
    link_header = resp.headers.get("link", "")
    for part in link_header.split(","):
        if 'rel="next"' in part:
            next_url = part[part.index("<") + 1 : part.index(">")]
            break

    return prs, next_url


async def fetch_prs(
    repo: str,
    token: str,
    cursor: str | None = None,
) -> list[dict]:
    """Fetch PRs with bounded catch-up window, following pagination.

    We always sort by ``updated`` in descending order and stop once we hit
    PRs older than the effective lower bound:

    ``effective_since = max(cursor, now - _DEFAULT_LOOKBACK_DAYS)``

    This prevents very old backfills after long pauses while still catching
    recently updated older PRs.
    """
    all_prs: list[dict] = []
    page = 1
    next_url: str | None = None

    lookback_start = datetime.now(UTC) - timedelta(days=_DEFAULT_LOOKBACK_DAYS)
    cursor_dt = datetime.fromisoformat(cursor.replace("Z", "+00:00")) if cursor else None
    effective_since = max(cursor_dt, lookback_start) if cursor_dt else lookback_start
    direction = "desc"

    while True:
        prs, next_url = await _get_prs_page(repo, token, cursor, page=page, direction=direction)
        if not prs:
            break

        # Descending order: newest first. Filter and stop once we hit PRs
        # older than the effective lower bound.
        filtered = [
            pr
            for pr in prs
            if datetime.fromisoformat(pr["updated_at"].replace("Z", "+00:00")) > effective_since
        ]
        all_prs.extend(filtered)
        if len(filtered) < len(prs):
            log.info(
                "github fetch_prs: hit PRs older than effective_since=%s "
                "on page %d for %s, stopping pagination",
                effective_since.isoformat(),
                page,
                repo,
            )
            break

        if not next_url:
            break
        page += 1
        # Safety valve
        if page > 10:
            log.warning("github fetch_prs pagination exceeded 10 pages for %s", repo)
            break

    # Return oldest->newest for stable downstream processing.
    all_prs.reverse()

    log.info("github fetch_prs: %d PRs for %s since %s", len(all_prs), repo, cursor)
    return all_prs


@sync
async def poll_github_stream(stream: Stream) -> None:
    """Poll a GitHub stream: discover PRs, classify changes, ingest or update."""
    from hermione.streams.service import stream_poll_lock

    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            log.info("github stream %s: poll already in progress, skipping", stream.id)
            return
        await _poll_github_stream(stream)


async def _poll_github_stream(stream: Stream) -> None:
    token = await _get_token(stream)
    if not token:
        await disable_stream_immediately(stream.id, "No stored GitHub token found")
        return

    config = stream.config or {}
    repos = config.get("repos", [])
    if not repos:
        log.error("github stream %s has no repos in config", stream.id)
        await record_stream_failure(stream.id, "No repos configured", threshold=5)
        return

    cursor = stream.cursor or {}
    highest_cursor: str | None = None

    try:
        for repo in repos:
            repo_cursor = cursor.get(repo)
            prs = await fetch_prs(repo, token, cursor=repo_cursor)

            observe("discovered", len(prs))
            for pr in prs:
                external_id = pr_external_id(repo, pr["number"])
                new_hash = compute_pr_content_hash(pr)
                new_version = pr["updated_at"]

                # Check ledger for existing entry
                async with async_session() as session:
                    result = await session.execute(
                        select(StreamTriageLedger).where(
                            StreamTriageLedger.stream_id == stream.id,
                            StreamTriageLedger.external_id == external_id,
                        )
                    )
                    ledger_row = result.scalar_one_or_none()

                if ledger_row is None:
                    # New item
                    acquired = _pr_to_acquired_content(repo, pr)
                    doc_id = await upsert_stream_item(
                        acquired=acquired,
                        source_name="github",
                        stream_id=stream.id,
                        external_id=external_id,
                    )
                    await write_ledger_entry(
                        stream_id=stream.id,
                        external_id=external_id,
                        disposition=TriageDisposition.indexed,
                        decided_by_rule="github_new",
                        policy_version="1.0",
                        source_version=new_version,
                        content_hash=new_hash,
                        document_id=doc_id,
                    )
                elif ledger_row.source_version == new_version:
                    observe("unchanged")
                    # Unchanged — skip
                    log.debug(
                        "github stream %s: %s unchanged (version %s)",
                        stream.id,
                        external_id,
                        new_version,
                    )
                elif ledger_row.content_hash == new_hash:
                    # Cosmetic change only — metadata update
                    await update_document_source_meta(
                        ledger_row.document_id,
                        _pr_to_acquired_content(repo, pr).meta,
                        acquired=_pr_to_acquired_content(repo, pr),
                    )
                    await write_ledger_entry(
                        stream_id=stream.id,
                        external_id=external_id,
                        disposition=TriageDisposition.indexed,
                        decided_by_rule="github_meta_update",
                        policy_version="1.0",
                        source_version=new_version,
                        content_hash=new_hash,
                        document_id=ledger_row.document_id,
                    )
                else:
                    # Content-bearing change — reprocess
                    acquired = _pr_to_acquired_content(repo, pr)
                    doc_id = await upsert_stream_item(
                        acquired=acquired,
                        source_name="github",
                        stream_id=stream.id,
                        external_id=external_id,
                    )
                    await write_ledger_entry(
                        stream_id=stream.id,
                        external_id=external_id,
                        disposition=TriageDisposition.indexed,
                        decided_by_rule="github_content_update",
                        policy_version="1.0",
                        source_version=new_version,
                        content_hash=new_hash,
                        document_id=doc_id,
                    )

                # Track highest cursor
                if highest_cursor is None or new_version > highest_cursor:
                    highest_cursor = new_version

        # Advance cursor with highest seen updated_at per repo
        if highest_cursor:
            for repo in repos:
                cursor[repo] = highest_cursor
            await update_stream_cursor(stream.id, cursor)

        await record_stream_success(stream.id)

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            await disable_stream_immediately(stream.id, "GitHub auth failed (401)")
        elif exc.response.status_code == 403:
            # Rate limit or forbidden — treat as transient
            reset_header = exc.response.headers.get("x-ratelimit-reset")
            msg = f"GitHub rate limit or forbidden (403) reset={reset_header}"
            log.warning("github stream %s: %s", stream.id, msg)
            await record_stream_failure(stream.id, msg, threshold=10)
        else:
            await record_stream_failure(stream.id, str(exc), threshold=5)
    except Exception as exc:
        log.exception("github stream %s: poll failed", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)
