"""Intelligence endpoints — history rail and chat mode."""

import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException

from hermione.api.schemas import (
    ChatMessageResponseModel,
    ChatRequest,
    ChatResponseModel,
    Citation,
    RecentIntelligenceItemModel,
)
from hermione.intelligence.service import first_sentence, list_recent, record_session
from hermione.query.service import answer

router = APIRouter()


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
            updated_at=s.updated_at,
        )
        for s in sessions
    ]


@router.post("/intelligence/chat", response_model=ChatResponseModel)
async def chat(body: ChatRequest, background_tasks: BackgroundTasks) -> ChatResponseModel:
    """Single-turn RAG chat — wraps the answer endpoint and records a session.

    Extracts the last user message from *body.messages*.  Returns 422 if the
    messages list is empty or contains no user-role entries.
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

    preview = first_sentence(result.text) or result.text[:120]
    background_tasks.add_task(record_session, "chat", last_user_msg, preview)

    return ChatResponseModel(message=message)
