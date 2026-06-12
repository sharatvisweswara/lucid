"""Intelligence session service — record and list recent sessions."""

import logging
import uuid

from sqlalchemy import select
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


async def record_session(mode: str, query: str, preview: str) -> None:
    """Upsert an intelligence session row.

    Normalises *query* (strip + lower + truncate to 500 chars) before the upsert
    so that "pgvector" and "PGVECTOR" map to the same history entry.  Uses a
    single atomic ``INSERT … ON CONFLICT DO UPDATE`` so concurrent double-submits
    are safe.

    Exceptions are caught and logged at WARNING level — this function is called
    from FastAPI ``BackgroundTasks`` and must never propagate.
    """
    from sqlalchemy import text as _text

    normalised = query.strip().lower()[:_QUERY_MAX_LEN]
    try:
        async with async_session() as session:
            stmt = (
                pg_insert(IntelligenceSession)
                .values(
                    id=uuid.uuid4(),
                    mode=mode,
                    query=normalised,
                    preview=preview,
                )
                .on_conflict_do_update(
                    index_elements=["mode", "query"],
                    set_={
                        "preview": preview,
                        "updated_at": _text("now()"),
                    },
                )
            )
            await session.execute(stmt)
            await session.commit()
    except Exception as e:
        log.warning("record_session failed (mode=%s, query=%r): %s", mode, normalised, e)


async def list_recent(limit: int = 20) -> list[IntelligenceSession]:
    """Return the *limit* most-recent intelligence sessions ordered by ``updated_at DESC``."""
    async with async_session() as session:
        result = await session.execute(
            select(IntelligenceSession)
            .order_by(IntelligenceSession.updated_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
