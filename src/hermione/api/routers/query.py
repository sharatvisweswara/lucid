"""Search and answer endpoints — wrap hermione.query.service."""

from fastapi import APIRouter

from hermione.api.schemas import (
    AnswerRequest,
    AnswerResponse,
    Citation,
    SearchRequest,
    SearchResultModel,
)
from hermione.query.service import answer as _answer
from hermione.query.service import search as _search

router = APIRouter()


@router.post("/search", response_model=list[SearchResultModel])
async def search(body: SearchRequest) -> list[SearchResultModel]:
    """Run hybrid search and return one result per matching document."""
    results = await _search(body.query, limit=body.limit, source_type=body.source_type)
    return [SearchResultModel.model_validate(r) for r in results]


@router.post("/answer", response_model=AnswerResponse)
async def answer(body: AnswerRequest) -> AnswerResponse:
    """Answer a question with retrieval-augmented generation and cite sources."""
    result = await _answer(body.question, limit=body.limit, source_type=body.source_type)
    citations = [
        Citation(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            title=c.title,
            snippet=c.content,
            section_path=c.section_path,
            page=c.page,
        )
        for c in result.sources
    ]
    return AnswerResponse(answer=result.text, citations=citations)
