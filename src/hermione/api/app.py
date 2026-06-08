"""FastAPI application factory — mounts all routers under ``/api``."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hermione.api.errors import register_error_handlers
from hermione.api.routers import (
    capabilities,
    documents,
    entities,
    inbox,
    ingest,
    library,
    quarantine,
    query,
    streams,
)

# Vite dev server origins for local development.
_DEV_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def create_app() -> FastAPI:
    """Build and configure the Hermione HTTP API application."""
    app = FastAPI(title="Hermione API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_DEV_ORIGINS,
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
        entities,
        streams,
        ingest,
    ):
        app.include_router(module.router, prefix="/api")

    return app


app = create_app()


def main() -> None:
    """Run the API server with uvicorn (entry point: ``hermione-api``)."""
    import uvicorn

    from hermione.logging import setup_logging

    setup_logging()
    uvicorn.run("hermione.api.app:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
