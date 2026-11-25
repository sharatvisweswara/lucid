"""Shared helpers for API routers."""

import uuid

from hermione.api.errors import APIError
from hermione.models.knowledge import DocumentStatus, StreamKind


def parse_uuid(value: str, field: str = "id") -> uuid.UUID:
    """Parse a UUID path/query value or raise a 400 APIError."""
    try:
        return uuid.UUID(value)
    except ValueError:
        raise APIError("invalid_uuid", f"{field} is not a valid UUID: {value!r}", 400) from None


def parse_status(value: str | None) -> DocumentStatus | None:
    """Parse a document status filter or raise a 400 APIError; None passes through."""
    if not value:
        return None
    try:
        return DocumentStatus[value]
    except KeyError:
        raise APIError(
            "invalid_status",
            f"unknown status {value!r}; valid: pending, processing, ready, failed",
            400,
        ) from None


def parse_stream_kind(value: str) -> StreamKind:
    """Parse a stream kind or raise a 400 APIError."""
    try:
        return StreamKind[value]
    except KeyError:
        raise APIError(
            "invalid_kind",
            f"unknown stream kind {value!r}; valid: "
            "rss, email, calendar, github, jira, slack, privacy, teller",
            400,
        ) from None
