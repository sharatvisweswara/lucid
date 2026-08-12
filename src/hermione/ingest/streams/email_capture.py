"""Provider-neutral selective email capture configuration and flag evaluation."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from hermione.config import settings


class EmailCaptureStrategy(StrEnum):
    """The remote-message admission policies supported by the first release."""

    starred = "starred"
    all = "all"


class EmailCaptureConfig(BaseModel):
    """Validated, non-secret selective-capture configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True)

    strategy: EmailCaptureStrategy = EmailCaptureStrategy.starred
    initial_backfill_count: int = Field(
        default_factory=lambda: settings.stream_backfill_count,
        ge=0,
        le=500,
        strict=True,
    )


def parse_email_capture_config(
    stream_config: Mapping[str, Any] | None,
    *,
    default_initial_backfill_count: int | None = None,
) -> EmailCaptureConfig:
    """Return the capture policy, defaulting legacy streams to Starred / Flagged.

    ``email_capture`` remains a nested, provider-neutral stream-config section.
    Its own schema is strict so a typo cannot silently change a privacy-sensitive
    admission policy. Full stream configuration is intentionally not validated
    here; connector credentials and transport settings have separate ownership.
    """
    default = (
        settings.stream_backfill_count
        if default_initial_backfill_count is None
        else default_initial_backfill_count
    )
    if stream_config is None or "email_capture" not in stream_config:
        return EmailCaptureConfig(initial_backfill_count=default)

    raw_capture = stream_config["email_capture"]
    if isinstance(raw_capture, Mapping):
        raw_capture = {"initial_backfill_count": default, **raw_capture}
    return EmailCaptureConfig.model_validate(raw_capture)


def canonicalize_mailbox(mailbox: str) -> str:
    """Return the validated logical identity shared by IMAP state and storage."""
    if not isinstance(mailbox, str) or not mailbox:
        raise ValueError("mailbox values must be non-empty strings")

    normalized = unicodedata.normalize("NFC", mailbox)
    if any(character in normalized for character in ("\r", "\n", "\x00")):
        raise ValueError("mailbox values cannot contain control characters")
    if len(normalized.encode("utf-8")) > 255:
        raise ValueError("mailbox values cannot exceed 255 UTF-8 bytes")
    return "INBOX" if normalized.casefold() == "inbox" else normalized


def validate_watched_mailboxes(mailboxes: Sequence[str]) -> list[str]:
    """Validate logical mailbox names before an IMAP adapter can use them."""
    if not isinstance(mailboxes, Sequence) or isinstance(mailboxes, str) or not mailboxes:
        raise ValueError("at least one watched mailbox is required")

    validated: list[str] = []
    for mailbox in mailboxes:
        validated.append(canonicalize_mailbox(mailbox))
    return validated


def flag_signal_snapshot(flags: Sequence[str] | None) -> dict[str, bool | str]:
    """Capture the only v1 signal: the standard IMAP ``\\Flagged`` system flag."""
    matched = any(
        isinstance(flag, str) and flag.casefold() == "\\flagged" for flag in (flags or ())
    )
    return {"matched": matched, "flag": "\\Flagged"}
