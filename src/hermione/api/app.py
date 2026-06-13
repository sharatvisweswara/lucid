"""FastAPI application factory — mounts all routers under ``/api``."""

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from hermione.api.errors import register_error_handlers
from hermione.api.routers import (
    capabilities,
    documents,
    entities,
    inbox,
    ingest,
    intelligence,
    library,
    processing,
    quarantine,
    query,
    streams,
)
from hermione.logging import setup_logging

# Path to the built web UI assets, relative to the project root.
_WEB_DIST = Path(__file__).resolve().parent.parent.parent.parent / "web" / "dist"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Open the procrastinate app on startup so tasks can be deferred."""
    from hermione.workers import app as worker_app

    async with worker_app.open_async():
        yield


def create_app() -> FastAPI:
    """Build and configure the Hermione HTTP API application.

    In dev mode (``web/dist/`` absent) the app adds CORS middleware so the
    Vite dev server can reach the API.  Allowed origins are read from
    ``settings.cors_origins`` (env var ``CORS_ORIGINS``, comma-separated),
    defaulting to the standard Vite ports on 127.0.0.1/localhost.

    In packaged mode (``web/dist/`` present) static files are mounted at ``/``
    and CORS middleware is omitted — the UI is same-origin with the API.
    """
    from hermione.config import settings

    setup_logging()
    app = FastAPI(title="Hermione API", version="0.1.0", lifespan=_lifespan)

    web_dist_exists = _WEB_DIST.is_dir()

    if not web_dist_exists:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_error_handlers(app)

    for module in (
        capabilities,
        inbox,
        quarantine,
        library,
        documents,
        query,
        intelligence,
        entities,
        streams,
        ingest,
        processing,
    ):
        app.include_router(module.router, prefix="/api")

    if web_dist_exists:
        app.mount("/", StaticFiles(directory=str(_WEB_DIST), html=True), name="static")

    return app


app = create_app()


def main() -> None:
    """Run the API server with uvicorn (entry point: ``hermione-api``)."""
    import uvicorn

    from hermione.logging import setup_logging

    setup_logging()
    port = int(os.environ.get("HERMIONE_API_PORT", "8000"))
    uvicorn.run("hermione.api.app:app", host="127.0.0.1", port=port, reload=False)


if __name__ == "__main__":
    main()
