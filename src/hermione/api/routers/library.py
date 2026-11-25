"""Library endpoint — filtered document list with stable keyset pagination."""

import base64
import binascii
import json
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_status, parse_stream_kind, parse_uuid
from hermione.api.schemas import DocumentSummary, LibraryDocumentModel, LibraryResponseModel
from hermione.docs.service import LibraryOrder, LibraryRow, LibrarySort, query_library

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


def _parse_sort(value: str | None) -> LibrarySort:
    if not value or value == "created_at":
        return "created_at"
    if value in {"updated_at", "source"}:
        return value
    raise APIError(
        "invalid_sort",
        f"unknown sort {value!r}; valid: created_at, updated_at, source",
        400,
    )


def _parse_order(value: str | None) -> LibraryOrder:
    if not value or value == "desc":
        return "desc"
    if value == "asc":
        return "asc"
    raise APIError("invalid_order", f"unknown order {value!r}; valid: asc, desc", 400)


def _encode_cursor(row: LibraryRow, sort: LibrarySort, order: LibraryOrder) -> str:
    key = getattr(row, sort if sort != "source" else "source_kind")
    if isinstance(key, datetime):
        key = key.isoformat()
    payload = json.dumps(
        {"v": 1, "sort": sort, "order": order, "key": key, "id": str(row.document_id)},
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(
    value: str | None, sort: LibrarySort, order: LibraryOrder
) -> tuple[datetime | str | None, uuid.UUID | None]:
    if not value:
        return None, None
    try:
        padded = value + "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
        if (
            payload["v"] != 1
            or payload["sort"] != sort
            or payload["order"] != order
            or not isinstance(payload["key"], str)
        ):
            raise ValueError
        key: datetime | str = payload["key"]
        if sort in {"created_at", "updated_at"}:
            key = datetime.fromisoformat(key)
        return key, uuid.UUID(payload["id"])
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, binascii.Error):
        raise APIError("invalid_cursor", "cursor is invalid for this sort order", 400) from None


@router.get("/library", response_model=LibraryResponseModel)
async def get_library(
    source_type: str | None = None,
    status: str | None = None,
    entity: int | None = None,
    category: str | None = None,
    stream_id: str | None = None,
    stream_kind: str | None = None,
    origin: str | None = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    cursor: str | None = None,
    sort: str | None = None,
    order: str | None = None,
    limit: int = 50,
) -> LibraryResponseModel:
    """Return a filtered, stably sorted page of library documents."""
    if origin not in (None, "", "manual", "stream"):
        raise APIError(
            "invalid_origin",
            f"unknown origin {origin!r}; valid: manual, stream",
            400,
        )

    from hermione.understanding.registry import definitions

    if category and category not in definitions():
        raise APIError("invalid_category", "Choose a registered category", 400)
    parsed_sort = _parse_sort(sort)
    parsed_order = _parse_order(order)
    cursor_key, cursor_id = _decode_cursor(cursor, parsed_sort, parsed_order)
    rows = await query_library(
        source_type=source_type or None,
        status=parse_status(status),
        entity=entity,
        category=category,
        stream_id=parse_uuid(stream_id, "stream_id") if stream_id else None,
        stream_kind=parse_stream_kind(stream_kind) if stream_kind else None,
        origin=origin or None,
        created_from=_parse_dt(from_, "from"),
        created_to=_parse_dt(to, "to"),
        sort=parsed_sort,
        order=parsed_order,
        cursor_key=cursor_key,
        cursor_id=cursor_id,
        limit=limit + 1,
    )
    page_rows = rows[:limit]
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
            for r in page_rows
        ],
        cursor=(
            _encode_cursor(page_rows[-1], parsed_sort, parsed_order)
            if len(rows) > limit and page_rows
            else None
        ),
    )
