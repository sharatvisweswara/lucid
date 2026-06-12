"""Intelligence endpoints — async ask/search sessions, history, chat placeholder."""

import uuid

from fastapi import APIRouter, HTTPException, Response

from hermione.api.schemas import (
    ChatMessageResponseModel,
    ChatRequest,
    ChatResponseModel,
    Citation,
    CreateSessionRequest,
    IntelligenceSessionModel,
    RecentIntelligenceItemModel,
)
from hermione.intelligence.service import (
    create_session,
    get_session,
    list_recent,
    redo_session,
)
from hermione.query.service import answer
from hermione.workers.intelligence import run_intelligence_session

router = APIRouter()

_VALID_MODES = {"ask", "search"}


def _to_model(s) -> IntelligenceSessionModel:
    """Map an ORM session row to its API model."""
    return IntelligenceSessionModel(
        id=s.id,
        mode=s.mode,
        query=s.query,
        preview=s.preview,
        status=s.status,
        result=s.result,
        error=s.error,
        updated_at=s.updated_at,
    )


@router.get("/intelligence/recent", response_model=list[RecentIntelligenceItemModel])
async def get_recent() -> list[RecentIntelligenceItemModel]:
    """Return the 20 most-recent intelligence sessions ordered by ``updated_at DESC``."""
    sessions = await list_recent(limit=20)
    return [
        RecentIntelligenceItemModel(
            id=s.id,
            mode=s.mode,
            query=s.query,
            preview=s.preview,
            status=s.status,
            updated_at=s.updated_at,
        )
        for s in sessions
    ]


@router.post(
    "/intelligence/sessions",
    response_model=IntelligenceSessionModel,
    status_code=202,
)
async def create(body: CreateSessionRequest, response: Response) -> IntelligenceSessionModel:
    """Find-or-create an ask/search session and kick off the worker when needed.

    Reuses an existing session for the same query rather than re-running; only a
    new query (or a previously failed one) defers a worker job. Returns 200 for a
    reused session and 202 when a job was started.
    """
    if body.mode not in _VALID_MODES:
        raise HTTPException(status_code=422, detail=f"mode must be one of {sorted(_VALID_MODES)}")
    if not body.query.strip():
        raise HTTPException(status_code=422, detail="query must not be empty")

    session, should_run = await create_session(body.mode, body.query)
    if should_run:
        await run_intelligence_session.defer_async(session_id=str(session.id))
    else:
        response.status_code = 200
    return _to_model(session)


@router.get("/intelligence/sessions/{session_id}", response_model=IntelligenceSessionModel)
async def get(session_id: uuid.UUID) -> IntelligenceSessionModel:
    """Return a session by id — the poll target while it computes."""
    session = await get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")
    return _to_model(session)


@router.post(
    "/intelligence/sessions/{session_id}/redo",
    response_model=IntelligenceSessionModel,
    status_code=202,
)
async def redo(session_id: uuid.UUID) -> IntelligenceSessionModel:
    """Re-run an existing session: reset to pending and defer the worker again."""
    session = await redo_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")
    await run_intelligence_session.defer_async(session_id=str(session.id))
    return _to_model(session)


@router.post("/intelligence/chat", response_model=ChatResponseModel)
async def chat(body: ChatRequest) -> ChatResponseModel:
    """Single-turn RAG chat placeholder — not part of the history layer.

    Chat will get its own agent loop, tools, and history; for now this just
    answers the last user message and returns it without persisting anything.
    Returns 422 if the messages list has no user-role entry.
    """
    user_messages = [m for m in body.messages if m.role == "user"]
    if not user_messages:
        raise HTTPException(status_code=422, detail="No user message found in messages list.")

    last_user_msg = user_messages[-1].content
    result = await answer(last_user_msg, source_type=body.source_type)

    citations = [
        Citation(document_id=s.document_id, title=s.title, summary=s.summary)
        for s in result.sources
    ]
    message = ChatMessageResponseModel(
        id=str(uuid.uuid4()),
        role="assistant",
        content=result.text,
        citations=citations,
    )
    return ChatResponseModel(message=message)
