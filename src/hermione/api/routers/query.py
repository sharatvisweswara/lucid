"""Search and answer endpoints — wrap hermione.query.service."""

from fastapi import APIRouter

from hermione.api.schemas import (
    AnswerRequest,
    AnswerResponse,
    Citation,
    SearchRequest,
    SearchResultModel,
)
from hermione.intelligence.service import first_sentence, record_session
from hermione.query.service import answer as _answer
from hermione.query.service import search as _search

router = APIRouter()


@router.post("/search", response_model=list[SearchResultModel])
async def search(body: SearchRequest) -> list[SearchResultModel]:
    """Run hybrid search and return one result per matching document.

    Records a search session synchronously (before responding) so the history
    rail is up to date the moment the client refetches it.
    """
    results = await _search(body.query, limit=body.limit, source_type=body.source_type)
    count = len(results)
    preview = f"{count} result{'s' if count != 1 else ''} found"
    await record_session("search", body.query, preview)
    return [SearchResultModel.model_validate(r) for r in results]


@router.post("/answer", response_model=AnswerResponse)
async def answer(body: AnswerRequest) -> AnswerResponse:
    """Answer a question with retrieval-augmented generation and cite sources.

    Records an ask session synchronously (before responding) so the history
    rail is up to date the moment the client refetches it.
    """
    result = await _answer(body.question, limit=body.limit, source_type=body.source_type)
    citations = [
        Citation(
            document_id=s.document_id,
            title=s.title,
            summary=s.summary,
        )
        for s in result.sources
    ]
    preview = first_sentence(result.text) or result.text[:120]
    await record_session("ask", body.question, preview)
    return AnswerResponse(answer=result.text, citations=citations)
