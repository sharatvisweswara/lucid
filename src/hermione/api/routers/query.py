"""Search and answer endpoints — thin synchronous wrappers over hermione.query.service.

These back programmatic/MCP-style callers. The web UI goes through the async
intelligence sessions API instead, but both paths funnel through the same
``hermione.query.service`` functions.
"""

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
            document_id=s.document_id,
            title=s.title,
            summary=s.summary,
            chunk_id=s.chunk_id,
            section_path=s.section_path,
            page=s.page,
            order=s.order,
            text=s.text,
        )
        for s in result.sources
    ]
    return AnswerResponse(answer=result.text, citations=citations)
