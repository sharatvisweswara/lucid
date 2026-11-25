"""User-facing source setup: validate without a transaction, then commit + queue."""

import asyncio
import re
from urllib.parse import urljoin, urlsplit

import feedparser
import httpx

from hermione.db import async_session
from hermione.models.knowledge import StreamKind
from hermione.streams.queue import enqueue_stream_poll
from hermione.streams.service import create_stream

VALIDATION_TIMEOUT_SECONDS = 15
_MAX_RESPONSE_BYTES = 1024 * 1024


class SourceValidationError(Exception):
    """Only fixed, actionable messages cross the provider boundary."""


def _https_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise SourceValidationError("Use an HTTPS provider URL without embedded credentials.")


async def _get(client, url, *, public_redirects=0, **kwargs):
    # Stream and cap responses so a broken provider cannot exhaust setup memory.
    async with client.stream("GET", url, **kwargs) as response:
        if response.is_redirect and public_redirects:
            from hermione.ingest.streams.rss import _assert_public

            target = urljoin(url, response.headers.get("location", ""))
            parts = urlsplit(target)
            if parts.scheme not in ("http", "https") or parts.username or parts.password:
                raise SourceValidationError(
                    "Check the feed redirect URL; credentials are not allowed."
                )
            await asyncio.to_thread(_assert_public, target)
            return await _get(client, target, public_redirects=public_redirects - 1, **kwargs)
        if response.status_code in (401, 403):
            raise SourceValidationError(
                "Authentication or access denied. Check credentials and read permissions."
            )
        if response.status_code == 404:
            raise SourceValidationError(
                "Configured resource was not found. Check its name and account access."
            )
        if not 200 <= response.status_code < 300:
            raise SourceValidationError("Provider unavailable. Check the provider URL and retry.")
        chunks = bytearray()
        async for chunk in response.aiter_bytes():
            chunks.extend(chunk)
            if len(chunks) > _MAX_RESPONSE_BYTES:
                raise SourceValidationError("Provider response too large. Check the source URL.")
        return bytes(chunks)


async def validate_source(kind: StreamKind, url: str, config: dict, secret: str | None):
    """Bounded read-only validation, without downloading IMAP message bodies.

    Return an optional RSS title. Never propagate exception text, bodies or
    credentials from a provider; all HTTP clients close on cancellation too.
    """
    try:
        async with asyncio.timeout(VALIDATION_TIMEOUT_SECONDS):
            if kind == StreamKind.privacy:
                from hermione.ingest.policy import require_processing_policy
                from hermione.ingest.streams.privacy import PrivacyClient, PrivacyError

                try:
                    require_processing_policy({"processing_policy": "local_only"})
                    client = PrivacyClient(secret, config.get("environment"))
                    await client.page("cards")
                    await client.page("transactions", begin=config.get("history_start"))
                except ValueError:
                    raise SourceValidationError(
                        "Privacy requires local model endpoints. Update backend model settings."
                    ) from None
                except PrivacyError as exc:
                    message = (
                        "Privacy access denied. Check the API key and selected environment."
                        if exc.code == "authentication"
                        else "Could not validate Privacy access. Check the API key and network, "
                        "then retry."
                    )
                    raise SourceValidationError(message) from None
                return None
            if kind == StreamKind.email:
                from hermione.ingest.streams.imap import (
                    close_imap,
                    connect_imap,
                    imap_mailbox_wire_name,
                )

                conn = await connect_imap(config, secret or "")
                try:
                    for mailbox in config.get("mailboxes") or ["INBOX"]:
                        response = await conn.examine(imap_mailbox_wire_name(mailbox))
                        if response.result != "OK":
                            raise SourceValidationError(
                                "Mailbox access denied. Check watched mailbox names "
                                "and permissions."
                            )
                finally:
                    await close_imap(conn)
                return None

            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                if kind == StreamKind.rss:
                    from hermione.ingest.streams.rss import _assert_public

                    parts = urlsplit(url)
                    if parts.scheme not in ("https", "http") or parts.username or parts.password:
                        raise SourceValidationError(
                            "Use an HTTP or HTTPS feed URL without credentials."
                        )
                    await asyncio.to_thread(_assert_public, url)
                    data = await _get(
                        client, url, public_redirects=3, headers={"User-Agent": "Hermione/0.1"}
                    )
                    parsed = feedparser.parse(data)
                    if not parsed.version:
                        raise SourceValidationError(
                            "This URL is not an RSS or Atom feed. Check the feed URL."
                        )
                    return parsed.feed.get("title") or None
                if kind == StreamKind.github:
                    repos = config.get("repos") or []
                    if not repos or any(not re.fullmatch(r"[\w.-]+/[\w.-]+", r) for r in repos):
                        raise SourceValidationError("Enter a GitHub owner and repository name.")
                    headers = {
                        "Authorization": f"Bearer {secret or ''}",
                        "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                    }
                    await _get(client, "https://api.github.com/user", headers=headers)
                    for repo in repos:
                        await _get(
                            client,
                            f"https://api.github.com/repos/{repo}/pulls",
                            headers=headers,
                            params={"per_page": 1},
                        )
                    return None
                if kind == StreamKind.jira:
                    site = config.get("site_url", "").rstrip("/")
                    _https_url(site)
                    from hermione.ingest.streams.rss import _assert_public

                    await asyncio.to_thread(_assert_public, site)
                    project = config.get("project", "")
                    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", project):
                        raise SourceValidationError("Enter a valid Jira project key.")
                    options = {"auth": (config.get("email", ""), secret or "")}
                    await _get(client, f"{site}/rest/api/3/myself", **options)
                    await _get(client, f"{site}/rest/api/3/project/{project}", **options)
                    await _get(
                        client,
                        f"{site}/rest/api/3/search",
                        **options,
                        params={
                            "jql": config.get("jql") or f"project = {project}",
                            "maxResults": 0,
                            "fields": "id",
                        },
                    )
                    return None
                raise SourceValidationError("This source requires its dedicated setup flow.")
    except SourceValidationError:
        raise
    except PermissionError:
        raise SourceValidationError(
            "Authentication failed. Check username and password or provider app password."
        ) from None
    except (TimeoutError, httpx.TimeoutException):
        raise SourceValidationError(
            "Connection timed out. Check host, port, network access and retry."
        ) from None
    except Exception:
        raise SourceValidationError(
            "Could not validate the connection. Check host, port, TLS and provider settings."
        ) from None


async def connect_source(*, kind, url, config=None, title=None, secret_value=None, **kwargs):
    """Success means both encrypted persistence and durable initial poll committed."""
    validated_title = await validate_source(kind, url, config or {}, secret_value)
    async with async_session() as session:
        stream = await create_stream(
            kind=kind,
            url=url,
            config=config,
            title=title or validated_title or url,
            secret_value=secret_value,
            session=session,
            **kwargs,
        )
        await enqueue_stream_poll(stream, session=session)
        await session.commit()
        return stream
