"""Intelligence session service — record and list recent sessions."""

import logging
import uuid

from sqlalchemy import func, select, text as _text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from hermione.db import async_session
from hermione.models.knowledge import IntelligenceSession

log = logging.getLogger(__name__)

# Maximum length for stored query strings — keeps the unique index safe.
_QUERY_MAX_LEN = 500


def first_sentence(text: str) -> str:
    """Extract the first sentence from *text*.

    Splits on the first period followed by a space or newline.  Falls back to
    the first 120 characters if no sentence boundary is found.  Always returns
    a stripped string; returns ``""`` for blank input.
    """
    stripped = text.strip()
    if not stripped:
        return ""
    for sep in (". ", ".\n"):
        idx = stripped.find(sep)
        # idx == 0 means the period is the very first character — not a real sentence end.
        if idx > 0:
            candidate = stripped[: idx + 1].strip()
            if candidate:
                return candidate
    # No sentence boundary — return first 120 chars.
    return stripped[:120].strip()


async def record_session(
    mode: str,
    query: str,
    preview: str,
    result: dict | None = None,
) -> None:
    """Upsert an intelligence session row.

    Stores the original-case *query* (stripped + truncated to 500 chars) for
    display, but dedupes case-insensitively on ``lower(query)`` so "pgvector"
    and "PGVECTOR" map to the same history entry — the most recent submission
    wins for the stored casing, preview, and *result*.  Uses a single atomic
    ``INSERT … ON CONFLICT DO UPDATE`` so concurrent double-submits are safe.

    *result* carries the full assistant exchange for chat sessions so the
    history rail can restore the thread without re-running the model; it is
    ``None`` for ask/search sessions.

    Exceptions are caught and logged at WARNING level — never propagate, since
    a failed history write must not break the user's query.
    """
    cleaned = query.strip()[:_QUERY_MAX_LEN]
    try:
        async with async_session() as session:
            stmt = (
                pg_insert(IntelligenceSession)
                .values(
                    id=uuid.uuid4(),
                    mode=mode,
                    query=cleaned,
                    preview=preview,
                    result=result,
                )
                .on_conflict_do_update(
                    index_elements=[IntelligenceSession.mode, func.lower(IntelligenceSession.query)],
                    set_={
                        "query": cleaned,
                        "preview": preview,
                        "result": result,
                        "updated_at": _text("now()"),
                    },
                )
            )
            await session.execute(stmt)
            await session.commit()
    except Exception as e:
        log.warning("record_session failed (mode=%s, query=%r): %s", mode, cleaned, e)


async def list_recent(limit: int = 20) -> list[IntelligenceSession]:
    """Return the *limit* most-recent intelligence sessions ordered by ``updated_at DESC``."""
    async with async_session() as session:
        result = await session.execute(
            select(IntelligenceSession)
            .order_by(IntelligenceSession.updated_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
