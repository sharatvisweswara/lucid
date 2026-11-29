"""Thin HTTP adapter for the shared activity service."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from lucid.activity.service import list_activity

router = APIRouter()


@router.get("/activity")
async def get_activity(
    limit: int = Query(50, ge=1, le=100),
    before: str | None = None,
    run_id: str | None = Query(None, max_length=100),
    category: Literal["sync", "processing", "scheduled_ai"] | None = None,
    status: Literal[
        "queued", "running", "succeeded", "failed", "skipped", "interrupted", "cancelled"
    ]
    | None = None,
) -> dict:
    try:
        return await list_activity(
            limit=limit, before=before, category=category, status=status, run_id=run_id
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid activity filter or cursor") from None
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Activity is temporarily unavailable. Check backend database availability.",
        ) from None
