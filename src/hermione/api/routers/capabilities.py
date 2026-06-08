"""Capabilities endpoint — feature flags for the web UI."""

from fastapi import APIRouter

from hermione.api.schemas import Capabilities

router = APIRouter()


@router.get("/capabilities", response_model=Capabilities)
async def get_capabilities() -> Capabilities:
    """Return which optional features are available in this deployment."""
    # handled_state is false: the archive/read/unread column does not exist yet
    # (see TODO(handled_state) in the inbox router). dev_streams and graph_viz
    # are not built for phase 2.
    return Capabilities(
        triage=True,
        handled_state=False,
        dev_streams=False,
        graph_viz=False,
    )
