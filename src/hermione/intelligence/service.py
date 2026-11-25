"""Intelligence session service — create, run, and list async sessions.

An intelligence session is an async job: ``create_session`` writes a ``pending``
row and the caller defers a worker that calls ``mark_processing`` then
``complete_session`` (or ``fail_session``). Submitting an existing query reuses
its row rather than re-running — only the worker recomputes, and only when a row
is newly created or explicitly redone.
"""

import logging
import uuid

from sqlalchemy import func, select, update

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


async def create_session(
    mode: str, query: str, scope: dict | None = None
) -> tuple[IntelligenceSession, bool]:
    """Find-or-create the session for *(mode, query)*, deduped case-insensitively.

    Stores the original-case *query* (stripped + truncated to 500 chars) for
    display while deduping on ``lower(query)``.

    Returns ``(session, should_run)``. ``should_run`` is True only when a worker
    must (re)compute the result:

    - new query → insert ``pending``, run
    - existing ``failed`` → reset to ``pending`` (clear result/error), run
    - existing ``ready`` / ``pending`` / ``processing`` → reuse as-is, do not run

    Every call bumps ``updated_at`` so the session floats to the top of the
    recent rail (recency of use). Concurrent inserts of the same new query are
    resolved by the unique ``lower(query)`` index: the loser re-reads and reuses.
    """
    cleaned = query.strip()[:_QUERY_MAX_LEN]
    cleaned_scope = scope or {}
    async with async_session() as session:
        existing = await _find_by_query(session, mode, cleaned, cleaned_scope)
        if existing is not None:
            if existing.status == "ready" and (existing.result or {}).get("connection_context"):
                from hermione.associations.cache import current

                if not await current(session, existing.result["connection_context"]):
                    existing.status = "failed"
            should_run = existing.status == "failed"
            if should_run:
                existing.status = "pending"
                existing.result = None
                existing.error = None
            existing.query = cleaned
            existing.updated_at = func.now()
            await session.commit()
            await session.refresh(existing)
            return existing, should_run

        row = IntelligenceSession(
            mode=mode, query=cleaned, scope=cleaned_scope, preview="", status="pending"
        )
        session.add(row)
        try:
            await session.commit()
        except Exception:
            # Lost a race to insert the same query — reuse the winner's row.
            await session.rollback()
            existing = await _find_by_query(session, mode, cleaned, cleaned_scope)
            if existing is None:
                raise
            return existing, False
        await session.refresh(row)
        return row, True


async def _find_by_query(
    session, mode: str, cleaned: str, scope: dict
) -> IntelligenceSession | None:
    """Look up a session by mode and case-insensitive query."""
    result = await session.execute(
        select(IntelligenceSession).where(
            IntelligenceSession.mode == mode,
            func.lower(IntelligenceSession.query) == cleaned.lower(),
            IntelligenceSession.scope == scope,
        )
    )
    return result.scalar_one_or_none()


async def get_session(session_id: uuid.UUID) -> IntelligenceSession | None:
    """Return a single session by id, or ``None`` if it doesn't exist."""
    async with async_session() as session:
        row = await session.get(IntelligenceSession, session_id)
        if row and row.status == "ready" and (row.result or {}).get("connection_context"):
            from hermione.associations.cache import CHANGED, current

            if not await current(session, row.result["connection_context"]):
                row.status, row.result, row.error, row.preview = (
                    "failed",
                    None,
                    CHANGED,
                    "Connections changed — ask again",
                )
                await session.commit()
        return row


async def mark_processing(session_id: uuid.UUID) -> None:
    """Flip a session to ``processing`` as the worker starts."""
    await _set_fields(session_id, status="processing")


async def complete_session(session_id: uuid.UUID, result: dict, preview: str) -> None:
    """Mark a session ``ready`` with its computed *result* and *preview*."""
    async with async_session() as session:
        if result.get("connection_context"):
            from hermione.associations.cache import CHANGED, current

            if not await current(session, result["connection_context"], lock=True):
                await session.execute(
                    update(IntelligenceSession)
                    .where(IntelligenceSession.id == session_id)
                    .values(
                        status="failed",
                        result=None,
                        preview="Connections changed — ask again",
                        error=CHANGED,
                    )
                )
                await session.commit()
                return
        await session.execute(
            update(IntelligenceSession)
            .where(IntelligenceSession.id == session_id)
            .values(
                status="ready", result=result, preview=preview, error=None, updated_at=func.now()
            )
        )
        await session.commit()


async def fail_session(session_id: uuid.UUID, error: str) -> None:
    """Mark a session ``failed`` with an *error* message."""
    await _set_fields(session_id, status="failed", error=error)


async def redo_session(session_id: uuid.UUID) -> IntelligenceSession | None:
    """Reset a session to ``pending`` for re-running; returns it (or ``None``)."""
    async with async_session() as session:
        row = await session.get(IntelligenceSession, session_id)
        if row is None:
            return None
        row.status = "pending"
        row.result = None
        row.error = None
        row.updated_at = func.now()
        await session.commit()
        await session.refresh(row)
        return row


async def _set_fields(session_id: uuid.UUID, **fields) -> None:
    """Update *fields* (plus ``updated_at``) on a session by id."""
    async with async_session() as session:
        await session.execute(
            update(IntelligenceSession)
            .where(IntelligenceSession.id == session_id)
            .values(updated_at=func.now(), **fields)
        )
        await session.commit()


async def list_recent(limit: int = 20) -> list[IntelligenceSession]:
    """Return the *limit* most-recent intelligence sessions ordered by ``updated_at DESC``."""
    async with async_session() as session:
        result = await session.execute(
            select(IntelligenceSession)
            .order_by(IntelligenceSession.updated_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
