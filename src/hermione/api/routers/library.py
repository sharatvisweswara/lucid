"""Library endpoint — filtered document list, newest-first."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_status
from hermione.api.schemas import LibraryRowModel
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


@router.get("/library", response_model=list[LibraryRowModel])
async def get_library(
    source_type: str | None = None,
    status: str | None = None,
    entity: str | None = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> list[LibraryRowModel]:
    """Return documents newest-first, filtered by source, status, entity, and date range.

    ``cursor`` is the ISO-8601 ``created_at`` of the last row from the previous
    page; only documents created before it are returned.
    """
    rows = await query_library(
        source_type=source_type,
        status=parse_status(status),
        entity=entity,
        created_from=_parse_dt(from_, "from"),
        created_to=_parse_dt(to, "to"),
        before=_parse_dt(cursor, "cursor"),
        limit=limit,
    )
    return [LibraryRowModel.model_validate(r) for r in rows]
