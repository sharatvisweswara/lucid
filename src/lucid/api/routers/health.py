"""Liveness is dependency-free; readiness is an operator report, never a gate."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    report = await request.app.state.health_reporter.report()
    return JSONResponse(
        report, status_code=200 if report["ready"] else 503, headers={"Cache-Control": "no-store"}
    )
