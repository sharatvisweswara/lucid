"""Capabilities endpoint — feature flags for the web UI."""

from fastapi import APIRouter

from hermione.api.schemas import Capabilities

router = APIRouter()


@router.get("/capabilities", response_model=Capabilities)
async def get_capabilities() -> Capabilities:
    """Return which optional features are available in this deployment."""
    return Capabilities(
        triage=True,
        handled_state=True,
        dev_streams=False,
        graph_viz=False,
    )
