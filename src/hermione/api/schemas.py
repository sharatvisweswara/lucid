"""Pydantic request and response models for the HTTP API.

Every response model mirrors the fields of the service dataclass it wraps.
UUIDs serialize as strings and enums as their ``.value`` (the service layer
already converts enums to strings, so model fields are plain ``str``).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# Allow building response models directly from service dataclasses by attribute.
_from_attrs = ConfigDict(from_attributes=True)


class Capabilities(BaseModel):
    """Feature flags the web UI uses to decide which surfaces to render."""

    triage: bool
    handled_state: bool
    dev_streams: bool
    graph_viz: bool


# --- search & answer ---------------------------------------------------------


class SearchRequest(BaseModel):
    """Request body for ``POST /api/search``."""

    query: str
    limit: int = 10
    source_type: str | None = None


class SearchResultModel(BaseModel):
    """A document-level search result."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    score: float
    best_chunk: str
    summary: str = ""
    source_meta: dict = Field(default_factory=dict)


class AnswerRequest(BaseModel):
    """Request body for ``POST /api/answer``."""

    question: str
    limit: int = 10
    source_type: str | None = None


class Citation(BaseModel):
    """A source chunk backing a generated answer."""

    chunk_id: int
    document_id: uuid.UUID
    title: str
    snippet: str
    section_path: str | None = None
    page: int | None = None


class AnswerResponse(BaseModel):
    """An answer with its supporting citations."""

    answer: str
    citations: list[Citation]


# --- entities & graph --------------------------------------------------------


class EntityModel(BaseModel):
    """An entity with its document count."""

    model_config = _from_attrs

    entity_id: int
    name: str
    entity_type: str
    description: str | None = None
    document_count: int


class EntityDocumentModel(BaseModel):
    """A document associated with an entity."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    mention_count: int
    source_meta: dict = Field(default_factory=dict)


class ConnectedEntityModel(BaseModel):
    """An entity co-occurring with another in shared documents."""

    model_config = _from_attrs

    entity_id: int
    name: str
    entity_type: str
    co_occurrence_count: int


class EntityDetailResponse(BaseModel):
    """An entity with its documents and connected entities."""

    entity: EntityModel
    documents: list[EntityDocumentModel]
    connected_entities: list[ConnectedEntityModel]


class DocumentLinkModel(BaseModel):
    """A typed relationship between two documents."""

    model_config = _from_attrs

    link_id: int
    other_document_id: uuid.UUID
    other_title: str
    link_type: str
    direction: str
    score: float | None = None
    evidence: str | None = None


# --- documents ---------------------------------------------------------------


class LibraryRowModel(BaseModel):
    """A document row in the library list."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    status: str
    content_type: str
    source_kind: str
    external_id: str | None = None
    created_at: datetime
    updated_at: datetime
    source_meta: dict = Field(default_factory=dict)


class DocumentDetailModel(BaseModel):
    """Full document record for the detail view."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    status: str
    content_type: str
    summary: str | None = None
    normalized_content: str | None = None
    error_message: str | None = None
    source_kind: str
    external_id: str | None = None
    created_at: datetime
    updated_at: datetime
    source_meta: dict = Field(default_factory=dict)


# --- inbox / triage ----------------------------------------------------------


class FeedItemModel(BaseModel):
    """A unified inbox feed row (indexed document or quarantined ledger entry)."""

    model_config = _from_attrs

    ledger_id: int | None = None
    document_id: uuid.UUID | None = None
    title: str
    status: str | None = None
    disposition: str | None = None
    scores: dict | None = None
    labels: list[str] = Field(default_factory=list)
    external_id: str | None = None
    origin: str | None = None
    stream_id: uuid.UUID | None = None
    stream_title: str | None = None
    created_at: datetime | None = None


class RejectRequest(BaseModel):
    """Request body for ``POST /api/inbox/:id/reject``."""

    reason: str


# --- streams -----------------------------------------------------------------


class StreamModel(BaseModel):
    """A stream subscription with its status fields."""

    id: uuid.UUID
    kind: str
    url: str
    title: str | None = None
    enabled: bool
    poll_interval_seconds: int
    last_polled_at: datetime | None = None
    consecutive_failures: int
    last_error: str | None = None


class StreamCreateRequest(BaseModel):
    """Request body for ``POST /api/streams``. Passwords are never accepted here."""

    kind: str
    url: str
    title: str | None = None
    config: dict | None = None
    poll_interval_seconds: int | None = None


class StreamUpdateRequest(BaseModel):
    """Request body for ``PATCH /api/streams/:id``."""

    enabled: bool | None = None
    poll_interval_seconds: int | None = None


# --- ingest ------------------------------------------------------------------


class IngestUrlRequest(BaseModel):
    """Request body for ``POST /api/ingest/url``."""

    url: str


class IngestNoteRequest(BaseModel):
    """Request body for ``POST /api/ingest/note``."""

    text: str
    title: str | None = None


class IngestResultModel(BaseModel):
    """Result of a manual ingestion."""

    document_id: uuid.UUID
    status: str
