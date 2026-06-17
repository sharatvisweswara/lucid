"""Capabilities endpoint — feature flags for the web UI."""

from fastapi import APIRouter

from hermione.api.schemas import BootstrapModel, Capabilities
from hermione.config import settings

router = APIRouter()


def _capabilities() -> Capabilities:
    return Capabilities(
        triage=True,
        handled_state=True,
        dev_streams=False,
        graph_viz=False,
    )


@router.get("/capabilities", response_model=Capabilities)
async def get_capabilities() -> Capabilities:
    """Return which optional features are available in this deployment."""
    return _capabilities()


@router.get("/bootstrap", response_model=BootstrapModel)
async def get_bootstrap() -> BootstrapModel:
    """Return connection metadata for frontends selecting a backend endpoint."""
    from hermione import __version__

    return BootstrapModel(
        product_name="Hermione",
        backend_version=__version__,
        api_version="2026-06-16",
        deployment_mode=settings.deployment_mode,
        capabilities=_capabilities(),
        supported_stream_kinds=["rss"],
    )
