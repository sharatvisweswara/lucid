"""Thin adapters for supervised suggestions and explicitly confirmed relationships."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_uuid
from hermione.associations.indexing import enabled
from hermione.associations.reads import get, list_connections
from hermione.associations.service import (
    ReviewError,
    document_connections,
    request_refresh,
    review,
)
from hermione.db import async_session

router = APIRouter()


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "reject", "defer", "revoke", "restore"]
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    review_version: int = Field(strict=True, ge=0)
    idempotency_key: uuid.UUID
    defer_until: datetime | None = None


def error(exc):
    code = str(exc)
    messages = {
        "review_conflict": "This connection changed. Reload it before reviewing.",
        "inputs_changed": "The source or saved details changed. Review the latest suggestion.",
        "idempotency_conflict": "That save was used for another decision. Reload and try again.",
        "outside_cohort": "This document is outside the approved related-document pilot.",
        "analysis_needed": "Analyze this document before checking for connections.",
        "disabled": "Related-document suggestions are not enabled.",
        "invalid_review_date": "Choose a future review date with a timezone.",
        "not_confirmed": "This connection is no longer confirmed. Reload it.",
    }
    return APIError(
        code, messages.get(code, "This decision could not be saved. Check it and try again."), 409
    )


@router.get("/documents/{document_id}/associations")
async def connections(
    document_id: str, cursor: str | None = None, limit: int = Query(default=50, ge=1, le=50)
):
    result = await document_connections(
        parse_uuid(document_id), after=parse_uuid(cursor) if cursor else None, limit=limit
    )
    if result is None:
        raise APIError("not_found", "Document not found", 404)
    return result


@router.post("/documents/{document_id}/associations/refresh", status_code=202)
async def refresh(document_id: str):
    try:
        result = await request_refresh(parse_uuid(document_id))
    except ReviewError as exc:
        raise error(exc) from None
    if result is None:
        raise APIError("not_found", "Document not found", 404)
    if not result["queued"]:
        raise APIError(
            "queue_unavailable",
            "The check could not be queued. Saved edits are intact; try again.",
            503,
        )
    return result


@router.get("/associations")
async def suggestions(
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=50),
    state: Literal["open", "rejected", "deferred", "confirmed", "all"] = "open",
):
    async with async_session() as session:
        return await list_connections(
            session, after=parse_uuid(cursor) if cursor else None, limit=limit, state=state
        )


@router.get("/associations/{proposal_id}")
async def suggestion(proposal_id: str):
    if not enabled():
        raise error(ReviewError("disabled"))
    async with async_session() as session:
        result = await get(session, parse_uuid(proposal_id))
    if result is None:
        raise APIError("not_found", "Connection not found", 404)
    return result


@router.post("/associations/{proposal_id}/review")
async def decide(proposal_id: str, request: ReviewRequest):
    try:
        result = await review(
            parse_uuid(proposal_id), request.model_dump(mode="json", exclude_none=True)
        )
    except ReviewError as exc:
        raise error(exc) from None
    if result is None:
        raise APIError("not_found", "Connection not found", 404)
    return result


@router.get("/confirmed-associations")
async def confirmed(
    document_id: str | None = None,
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=50),
):
    async with async_session() as session:
        return await list_connections(
            session,
            document_id=parse_uuid(document_id) if document_id else None,
            confirmed_only=True,
            after=parse_uuid(cursor) if cursor else None,
            limit=limit,
        )
