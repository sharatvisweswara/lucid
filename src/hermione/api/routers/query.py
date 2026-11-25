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
    SearchResponseModel,
)
from hermione.query.service import answer as _answer
from hermione.query.service import search_page as _search_page

router = APIRouter()


@router.post("/search", response_model=SearchResponseModel)
async def search(body: SearchRequest) -> SearchResponseModel:
    """Run hybrid search and return one result per matching document."""
    page = await _search_page(
        body.query,
        limit=body.limit,
        offset=body.offset,
        source_type=body.source_type,
        scope=body.scope.to_query_scope() if body.scope else None,
    )
    return SearchResponseModel.model_validate(page)


@router.post("/answer", response_model=AnswerResponse)
async def answer(body: AnswerRequest) -> AnswerResponse:
    """Answer a question with retrieval-augmented generation and cite sources."""
    from hermione.associations.cache import ConnectionContextChanged

    try:
        result = await _answer(
            body.question,
            limit=body.limit,
            source_type=body.source_type,
            scope=body.scope.to_query_scope() if body.scope else None,
        )
    except ConnectionContextChanged as exc:
        from hermione.api.errors import APIError

        raise APIError("connections_changed", str(exc), 409) from None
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
