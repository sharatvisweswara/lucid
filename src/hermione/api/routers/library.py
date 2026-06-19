"""Library endpoint — filtered document list, newest-first."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_status, parse_stream_kind, parse_uuid
from hermione.api.schemas import DocumentSummary, LibraryDocumentModel, LibraryResponseModel
from hermione.docs.service import query_library

router = APIRouter()


def _parse_dt(value: str | None, field: str) -> datetime | None:
    """Parse an ISO-8601 datetime query value or raise a 400 APIError."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise APIError(
            "invalid_datetime", f"{field} is not an ISO-8601 datetime: {value!r}", 400
        ) from None


@router.get("/library", response_model=LibraryResponseModel)
async def get_library(
    source_type: str | None = None,
    status: str | None = None,
    entity: int | None = None,
    stream_id: str | None = None,
    stream_kind: str | None = None,
    origin: str | None = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> LibraryResponseModel:
    """Return documents newest-first, filtered by source, status, entity, and date range.

    ``cursor`` is the ISO-8601 ``created_at`` of the last row from the previous
    page; only documents created before it are returned.
    """
    if origin not in (None, "", "manual", "stream"):
        raise APIError(
            "invalid_origin",
            f"unknown origin {origin!r}; valid: manual, stream",
            400,
        )

    rows = await query_library(
        source_type=source_type or None,
        status=parse_status(status),
        entity=entity,
        stream_id=parse_uuid(stream_id, "stream_id") if stream_id else None,
        stream_kind=parse_stream_kind(stream_kind) if stream_kind else None,
        origin=origin or None,
        created_from=_parse_dt(from_, "from"),
        created_to=_parse_dt(to, "to"),
        before=_parse_dt(cursor, "cursor"),
        limit=limit,
    )
    return LibraryResponseModel(
        items=[
            LibraryDocumentModel(
                id=r.document_id,
                title=r.title,
                status=r.status,
                content_type=r.content_type,
                source_name=r.source_kind,
                source_meta=r.source_meta,
                url=r.url,
                stream_id=r.stream_id,
                stream_kind=r.stream_kind,
                external_id=r.external_id,
                created_at=r.created_at,
                updated_at=r.updated_at,
                summary=DocumentSummary(abstract=r.abstract, summary=r.summary)
                if r.abstract is not None or r.summary is not None
                else None,
                error_message=r.error_message,
            )
            for r in rows
        ],
        cursor=None,
    )
