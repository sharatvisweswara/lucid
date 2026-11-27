"""Capabilities endpoint — feature flags for the web UI."""

from fastapi import APIRouter

from lucid.api.schemas import BootstrapModel, Capabilities

router = APIRouter()


def _capabilities() -> Capabilities:
    from lucid.associations.indexing import enabled

    return Capabilities(
        triage=True,
        handled_state=True,
        dev_streams=True,
        graph_viz=False,
        associations=enabled(),
    )


@router.get("/capabilities", response_model=Capabilities)
async def get_capabilities() -> Capabilities:
    """Return which optional features are available in this deployment."""
    return _capabilities()


@router.get("/bootstrap", response_model=BootstrapModel)
async def get_bootstrap() -> BootstrapModel:
    """Return connection metadata for frontends selecting a backend endpoint."""
    from lucid import __version__

    return BootstrapModel(
        product_name="Lucid",
        backend_version=__version__,
        api_version="2026-06-16",
        capabilities=_capabilities(),
        supported_stream_kinds=["rss", "email", "github", "jira", "slack", "privacy", "teller"],
    )
