"""FastAPI application factory — mounts all routers under ``/api``."""

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hermione.api.errors import register_error_handlers
from hermione.api.routers import (
    activity,
    associations,
    capabilities,
    documents,
    entities,
    health,
    inbox,
    ingest,
    intelligence,
    library,
    processing,
    quarantine,
    query,
    streams,
    teller,
)
from hermione.logging import setup_logging


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Open the procrastinate app on startup so tasks can be deferred."""
    from hermione.workers import app as worker_app

    async with worker_app.open_async():
        yield


def create_app() -> FastAPI:
    """Build and configure the Hermione HTTP API application.

    Hermione's default split deployment is a JSON API. Browser clients reach it
    via explicit CORS configuration; the backend does not infer a same-origin
    packaged-web mode from the presence of frontend build artifacts.
    """
    from hermione.config import settings
    from hermione.health import HealthReporter

    setup_logging()
    app = FastAPI(title="Hermione API", version="0.1.0", lifespan=_lifespan)
    app.state.health_reporter = HealthReporter(settings)

    if settings.cors_origins or settings.cors_origin_regex:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_origin_regex=settings.cors_origin_regex or None,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_error_handlers(app)

    for module in (
        activity,
        associations,
        capabilities,
        health,
        inbox,
        quarantine,
        library,
        documents,
        query,
        intelligence,
        entities,
        streams,
        teller,
        ingest,
        processing,
    ):
        app.include_router(module.router, prefix="/api")

    return app


app = create_app()


def main() -> None:
    """Run the API server with uvicorn (entry point: ``hermione-api``)."""
    import uvicorn

    from hermione.logging import setup_logging

    setup_logging()
    host = os.environ.get("HERMIONE_API_HOST", "127.0.0.1")
    port = int(os.environ.get("HERMIONE_API_PORT", "8000"))
    uvicorn.run("hermione.api.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
