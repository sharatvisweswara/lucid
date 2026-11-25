"""Background worker for intelligence (ask/search) sessions.

Each session is created ``pending`` by the API; this task computes the result
and flips the session to ``ready`` (or ``failed``). It funnels through the same
``hermione.query.service`` functions the HTTP routes and MCP server use, so the
stored payload matches what those endpoints return.
"""

import logging
import uuid

from hermione.api.schemas import Citation, QueryScopeModel, SearchResponseModel
from hermione.intelligence.service import (
    complete_session,
    fail_session,
    first_sentence,
    get_session,
    mark_processing,
)
from hermione.query.service import answer as _answer
from hermione.query.service import search_page as _search_page
from hermione.workers import app

log = logging.getLogger(__name__)


async def _run_ask(query: str, scope: QueryScopeModel | None = None) -> tuple[dict, str]:
    """Generate an answer and shape it into a stored result + preview."""
    result = await _answer(query, scope=scope.to_query_scope() if scope else None)
    citations = [
        Citation(
            document_id=s.document_id,
            title=s.title,
            summary=s.summary,
            chunk_id=s.chunk_id,
            section_path=s.section_path,
            page=s.page,
            order=s.order,
            text=s.text,
        ).model_dump(mode="json")
        for s in result.sources
    ]
    payload = {"answer": result.text, "citations": citations}
    if result.connection_context:
        payload["connection_context"] = result.connection_context
    preview = first_sentence(result.text) or result.text[:120]
    return payload, preview


async def _run_search(query: str, scope: QueryScopeModel | None = None) -> tuple[dict, str]:
    """Run hybrid search and shape it into a stored result + preview."""
    page = await _search_page(query, scope=scope.to_query_scope() if scope else None)
    payload = SearchResponseModel.model_validate(page).model_dump(mode="json")
    count = payload["total_count"]
    preview = f"{count} result{'s' if count != 1 else ''} found"
    return payload, preview


@app.task(name="run_intelligence_session", queue="intelligence")
async def run_intelligence_session(session_id: str) -> None:
    """Compute a pending intelligence session and store its result.

    Loads the session, marks it ``processing``, dispatches on mode, and writes
    the result. Any failure is recorded on the session as ``failed`` with the
    error text rather than left to the queue's retry machinery — the user
    re-runs explicitly via Redo.
    """
    sid = uuid.UUID(session_id)
    session = await get_session(sid)
    if session is None:
        log.warning("run_intelligence_session: session %s not found", session_id)
        return

    await mark_processing(sid)
    try:
        scope = QueryScopeModel.model_validate(session.scope) if session.scope else None
        if session.mode == "ask":
            payload, preview = await _run_ask(session.query, scope)
        else:
            payload, preview = await _run_search(session.query, scope)
        await complete_session(sid, payload, preview)
    except Exception as e:  # noqa: BLE001 — record any failure on the session
        log.exception("intelligence session %s failed", session_id)
        await fail_session(sid, str(e))
