"""API routers, grouped by domain and mounted under ``/api``."""

from hermione.api.routers import (
    capabilities,
    documents,
    entities,
    inbox,
    ingest,
    intelligence,
    library,
    quarantine,
    query,
    streams,
)

__all__ = [
    "capabilities",
    "documents",
    "entities",
    "inbox",
    "ingest",
    "intelligence",
    "library",
    "quarantine",
    "query",
    "streams",
]
