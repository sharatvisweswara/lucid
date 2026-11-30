"""Pydantic request and response models for the HTTP API.

Field names and shapes here are canonical — they match the TypeScript types in
``web/src/data/types.ts`` exactly so the frontend can deserialize API responses
without any transformation layer.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from lucid.ingest.streams.email_capture import (
    EmailCaptureConfig,
    EmailCaptureStrategy,
    validate_watched_mailboxes,
)
from lucid.models.knowledge import DocumentStatus, StreamKind
from lucid.query.service import QueryScope
from lucid.summary_text import clean_summary_text

# Allow building response models directly from service dataclasses by attribute.
_from_attrs = ConfigDict(from_attributes=True)


class Capabilities(BaseModel):
    """Feature flags the web UI uses to decide which surfaces to render."""

    triage: bool
    handled_state: bool
    dev_streams: bool
    graph_viz: bool
    associations: bool = False


class BootstrapModel(BaseModel):
    """Connection bootstrap metadata for runtime-selected frontend clients."""

    product_name: str
    backend_version: str
    api_version: str
    capabilities: Capabilities
    supported_stream_kinds: list[str]


# --- search & answer ---------------------------------------------------------


class QueryScopeModel(BaseModel):
    """LibraryFilters carried into retrieval for a scoped Ask or Search."""

    source_type: str | None = None
    status: DocumentStatus | None = None
    entity: int | None = None
    from_: datetime | None = Field(default=None, alias="from", serialization_alias="from")
    to: datetime | None = None
    stream_id: uuid.UUID | None = None
    stream_kind: StreamKind | None = None
    origin: str | None = None
    category: str | None = None

    @field_validator("category")
    @classmethod
    def registered_category(cls, value):
        from lucid.understanding.registry import definitions

        if value is not None and value not in definitions():
            raise ValueError("Unknown category")
        return value

    def to_query_scope(self) -> QueryScope:
        """Convert the API shape to the retrieval service's typed scope."""
        return QueryScope(
            source_type=self.source_type,
            status=self.status,
            entity=self.entity,
            created_from=self.from_,
            created_to=self.to,
            stream_id=self.stream_id,
            stream_kind=self.stream_kind,
            origin=self.origin,
            category=self.category,
        )


class SearchRequest(BaseModel):
    """Request body for ``POST /api/search``."""

    query: str
    limit: int = 10
    offset: int = 0
    source_type: str | None = None
    scope: QueryScopeModel | None = None


class SearchResultModel(BaseModel):
    """A document-level search result (matches TypeScript ``SearchResult``)."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    score: float
    best_chunk: str
    summary: str = ""
    confirmed_connection_ids: list[str] = Field(default_factory=list)
    source_name: str = ""
    content_type: str = ""
    source_meta: dict = Field(default_factory=dict)

    @field_validator("summary")
    @classmethod
    def clean_summary(cls, value: str) -> str:
        return clean_summary_text(value) or ""


class SearchResponseModel(BaseModel):
    """A paginated search response (matches TypeScript ``SearchResponse``)."""

    model_config = _from_attrs

    results: list[SearchResultModel]
    total_count: int
    limit: int
    offset: int
    search_latency_ms: int


class AnswerRequest(BaseModel):
    """Request body for ``POST /api/answer``."""

    question: str
    limit: int = 10
    source_type: str | None = None
    scope: QueryScopeModel | None = None


class Citation(BaseModel):
    """A document-level source backing a generated answer (matches TypeScript ``CitedChunk``)."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    summary: str
    # Optional chunk anchor used by the web UI to scroll the detail pane to the
    # cited chunk. Populated when the answer path retains chunk-level metadata.
    chunk_id: int | None = None
    section_path: str | None = None
    page: int | None = None
    order: int | None = None
    text: str | None = None


class AnswerResponse(BaseModel):
    """An answer with its supporting citations."""

    answer: str
    citations: list[Citation]


# --- intelligence / history --------------------------------------------------


class RecentIntelligenceItemModel(BaseModel):
    """A single recent-rail entry (matches TypeScript ``RecentIntelligenceItem``)."""

    id: uuid.UUID
    mode: str
    query: str
    preview: str
    status: str
    updated_at: datetime


class CreateSessionRequest(BaseModel):
    """Request body for ``POST /api/intelligence/sessions``."""

    mode: str
    query: str
    scope: QueryScopeModel | None = None


class IntelligenceSessionModel(BaseModel):
    """A full intelligence session including its computed result and status."""

    id: uuid.UUID
    mode: str
    query: str
    scope: QueryScopeModel | None = None
    preview: str
    status: str
    # Computed payload, present once status is ready. ask → {answer, citations};
    # search → {results, total_count, limit, offset, search_latency_ms}.
    result: dict | None = None
    error: str | None = None
    updated_at: datetime


class ChatMessageModel(BaseModel):
    """A single message in a chat request."""

    role: str
    content: str


class ChatRequest(BaseModel):
    """Request body for ``POST /api/intelligence/chat``."""

    messages: list[ChatMessageModel]
    source_type: str | None = None


class ChatMessageResponseModel(BaseModel):
    """An assistant message with optional citations."""

    id: str
    role: str
    content: str
    citations: list[Citation] = Field(default_factory=list)


class ChatConversationMessageModel(BaseModel):
    """A persisted chat message."""

    id: uuid.UUID
    role: str
    content: str
    status: str
    citations: list[Citation] = Field(default_factory=list)
    tool_trace: list[dict] | None = None
    error: str | None = None
    created_at: datetime | None = None
    turn_id: uuid.UUID | None = None


class ChatTurnModel(BaseModel):
    """Durable execution state for one assistant turn."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    status: str
    attempt: int
    event_sequence: int
    phase: str
    assistant_draft: str
    error_code: str | None = None
    error: str | None = None
    deadline_at: datetime
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime


class ChatConversationModel(BaseModel):
    """A durable chat conversation with all messages."""

    id: uuid.UUID
    title: str
    preview: str
    status: str
    created_at: datetime
    updated_at: datetime
    messages: list[ChatConversationMessageModel]
    active_turn: ChatTurnModel | None = None
    profile_id: str | None = None
    model_label: str | None = None


class CreateChatTurnRequest(BaseModel):
    """Submit a durable turn, optionally starting a new conversation."""

    conversation_id: uuid.UUID | None = None
    profile_id: str | None = Field(default=None, min_length=1, max_length=200)
    message: str


class ChatTurnSubmissionModel(BaseModel):
    """Accepted or retried turn with its durable message placeholders."""

    turn: ChatTurnModel
    conversation: ChatConversationModel
    user_message: ChatConversationMessageModel
    assistant_message: ChatConversationMessageModel


class CreateChatConversationRequest(BaseModel):
    """Request body for creating a conversation from its first user message."""

    profile_id: str | None = Field(default=None, min_length=1, max_length=200)

    message: str


class SendChatMessageRequest(BaseModel):
    """Request body for appending a chat message."""

    message: str


class SendChatMessageResponseModel(BaseModel):
    """Append/retry response for a chat message."""

    user_message: ChatConversationMessageModel
    assistant_message: ChatConversationMessageModel
    conversation: ChatConversationModel


class ChatResponseModel(BaseModel):
    """Response from ``POST /api/intelligence/chat``."""

    message: ChatMessageResponseModel


# --- entities & graph --------------------------------------------------------


class EntityModel(BaseModel):
    """An entity with its document count (matches TypeScript ``EntityResult``)."""

    model_config = _from_attrs

    entity_id: int
    name: str
    entity_type: str
    description: str | None = None
    document_count: int
    identity_scope: str = "global"


class EntityDocumentModel(BaseModel):
    """A document associated with an entity (matches TypeScript ``EntityDocument``)."""

    model_config = _from_attrs

    document_id: uuid.UUID
    title: str
    mention_count: int
    source_meta: dict = Field(default_factory=dict)
    url: str | None = None


class ConnectedEntityModel(BaseModel):
    """An entity co-occurring with another (matches TypeScript ``ConnectedEntity``)."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    entity_id: int
    name: str
    entity_type: str
    # Service layer uses co_occurrence_count; frontend uses shared_document_count.
    shared_document_count: int = Field(validation_alias="co_occurrence_count")


class EntityTypeGroup(BaseModel):
    """Entities of a single type (matches TypeScript ``EntityTypeGroup``)."""

    entity_type: str
    entities: list[EntityModel]
    total_count: int


class ConnectedEntityGroup(BaseModel):
    """Connected entities of a single type (matches TypeScript ``ConnectedEntityGroup``)."""

    entity_type: str
    entities: list[ConnectedEntityModel]
    total_count: int


class EntityDetailResponse(BaseModel):
    """An entity with its documents and connected entities."""

    entity: EntityModel
    documents: list[EntityDocumentModel]
    connected_entities: list[ConnectedEntityGroup]
    resolved_from_entity_id: int | None = None
    aliases: list["EntityAliasModel"] = Field(default_factory=list)
    curation_events: list["EntityCurationEventModel"] = Field(default_factory=list)


class EntityAliasModel(BaseModel):
    """A curated alias or the retained spelling of a merged source."""

    model_config = _from_attrs

    alias_id: int | None
    canonical_entity_id: int
    name: str
    name_key: str
    entity_type: str
    created_at: datetime | None
    source_entity_id: int | None = None


class EntityCurationEventModel(BaseModel):
    """Compact audit event returned with an entity detail."""

    model_config = _from_attrs

    event_id: uuid.UUID
    operation: str
    canonical_entity_id: int | None
    source_entity_id: int | None
    payload: dict
    created_at: datetime


class CreateEntityAliasRequest(BaseModel):
    """Request body for adding an exact alternate entity spelling."""

    name: str


class MergeEntitiesRequest(BaseModel):
    """Request body for an explicit source-to-canonical entity merge."""

    target_entity_id: int


class EntityCurationResponse(BaseModel):
    """Canonical entity and action summary returned by curation mutations."""

    operation: str
    entity: EntityModel
    alias: EntityAliasModel | None = None
    source_entity_id: int | None = None
    affected_document_count: int = 0
    idempotent: bool = False


class DocumentLinkModel(BaseModel):
    """A typed relationship between two documents (matches TypeScript ``DocumentLink``)."""

    model_config = _from_attrs

    link_id: int
    other_document_id: uuid.UUID
    other_title: str
    link_type: str
    direction: str
    score: float | None = None
    evidence: str | None = None


# --- documents ---------------------------------------------------------------


class DocumentSummary(BaseModel):
    """Link-free output projection, including stored inbox summaries; no DB writes."""

    abstract: str | None = None
    summary: str | None = None

    @field_validator("summary", "abstract")
    @classmethod
    def clean_summary(cls, value: str | None) -> str | None:
        return clean_summary_text(value)


class LibraryDocumentModel(BaseModel):
    """A document row in the library list (matches TypeScript ``Document``)."""

    id: uuid.UUID
    title: str
    status: str
    content_type: str
    source_name: str
    source_meta: dict = Field(default_factory=dict)
    url: str | None = None
    stream_id: uuid.UUID | None = None
    stream_kind: str | None = None
    external_id: str | None = None
    created_at: datetime
    updated_at: datetime
    summary: DocumentSummary | None = None
    # Fields not available in the list view — always null.
    normalized_content: None = None
    error_message: str | None = None


class LibraryResponseModel(BaseModel):
    """Matches TypeScript ``LibraryResponse``."""

    items: list[LibraryDocumentModel]
    cursor: str | None = None


class DocumentDetailModel(BaseModel):
    """Full document record (matches TypeScript ``Document``)."""

    processing_stage: Literal["understanding"] | None = None
    id: uuid.UUID
    title: str
    status: str
    content_type: str
    summary: DocumentSummary | None = None
    normalized_content: str | None = None
    error_message: str | None = None
    source_name: str
    source_meta: dict = Field(default_factory=dict)
    url: str | None = None
    external_id: str | None = None
    created_at: datetime
    updated_at: datetime
    # stream_kind requires a join the service layer doesn't do — always null for now.
    stream_id: uuid.UUID | None = None
    stream_kind: None = None


# --- inbox / triage ----------------------------------------------------------


class InboxDocumentModel(BaseModel):
    """The ``document`` field inside an InboxItem (matches TypeScript ``Document``)."""

    id: str
    title: str
    status: str
    content_type: str
    source_name: str
    source_meta: dict = Field(default_factory=dict)
    url: str | None = None
    external_id: str | None = None
    stream_id: str | None = None
    # Fields not surfaced by the feed query.
    normalized_content: None = None
    summary: DocumentSummary | None = None
    stream_kind: str | None = None
    error_message: None = None
    created_at: str
    updated_at: str


class InboxItemModel(BaseModel):
    """Matches TypeScript ``InboxItem``."""

    document: InboxDocumentModel
    archived_at: str | None = None
    triage_labels: list[str] = Field(default_factory=list)
    snippet: str = ""
    classifier_score: float | None = None
    decided_by_rule: str | None = None
    disposition: str | None = None
    snoozed_until: str | None = None


class InboxResponseModel(BaseModel):
    """Matches TypeScript ``InboxResponse``."""

    items: list[InboxItemModel]
    cursor: None = None


class InboxBatchActionRequest(BaseModel):
    """Requested document ids for an atomic inbox archive state transition."""

    document_ids: list[uuid.UUID] = Field(min_length=1)

    @model_validator(mode="after")
    def normalize_document_ids(self) -> "InboxBatchActionRequest":
        """Keep the first occurrence of each id so callers receive a unique result."""
        self.document_ids = list(dict.fromkeys(self.document_ids))
        return self


class InboxBatchActionResponse(BaseModel):
    """The unique document ids changed by an inbox batch action."""

    affected_document_ids: list[uuid.UUID]


class SnoozeRequest(BaseModel):
    """Create or conditionally replace an Inbox document snooze."""

    snoozed_until: datetime
    expected_snoozed_until: datetime | None = None


class CancelSnoozeRequest(BaseModel):
    """Conditionally cancel the exact schedule the caller last observed."""

    expected_snoozed_until: datetime


class SnoozeResponse(BaseModel):
    snoozed_until: datetime


class RejectRequest(BaseModel):
    """Request body for ``POST /api/quarantine/:id/reject`` (and legacy inbox endpoint)."""

    reason: str


# --- quarantine ---------------------------------------------------------------


class QuarantineItemModel(BaseModel):
    """A single row in the quarantine queue (matches TypeScript ``QuarantineItem``)."""

    ledger_id: int
    stream_id: str
    stream_title: str | None = None
    external_id: str
    subject: str | None = None
    sender: str | None = None
    scores: dict = Field(default_factory=dict)
    labels: list[str] = Field(default_factory=list)
    decided_by_rule: str
    decided_at: datetime
    message_preview: str | None = None
    shadow_decision: dict | None = None


class QuarantineResponse(BaseModel):
    """Matches TypeScript ``QuarantineResponse``."""

    items: list[QuarantineItemModel]
    cursor: None = None


# --- streams -----------------------------------------------------------------


class StreamAccountCoverageModel(BaseModel):
    id: str
    name: str
    error: str | None = None
    checked_before: date | None = None
    ledger_balance: str | None = None
    available_balance: str | None = None
    currency: str | None = None
    balance_checked_at: datetime | None = None
    update_status: str | None = None


class StreamCoverageModel(BaseModel):
    """Safe history scope; a successful poll is not necessarily a complete scan."""

    history_start: date | None = None
    checked_before: date | None = None
    scan_in_progress: bool
    next_page: int = Field(ge=1)
    accounts: list[StreamAccountCoverageModel] | None = None


class PlaidAccountDisplayModel(BaseModel):
    name: str
    last_four: str | None = None


class StreamModel(BaseModel):
    """A stream subscription (matches TypeScript ``Stream``)."""

    id: uuid.UUID
    kind: str
    mode: str
    url: str
    title: str | None = None
    enabled: bool
    poll_interval_seconds: int
    last_polled_at: datetime | None = None
    last_success_at: datetime | None = None
    consecutive_failures: int
    last_error: str | None = None
    created_at: datetime
    config: dict | None = None
    capture_status: "EmailCaptureStatusModel | None" = None
    sync_status: str | None = None
    retry_at: datetime | None = None
    sync_coverage: StreamCoverageModel | None = None
    selected_accounts: list[PlaidAccountDisplayModel] | None = None


class EmailCaptureStatusModel(BaseModel):
    """Safe capture-policy summary for an email stream response."""

    strategy: EmailCaptureStrategy
    label: str
    skipped_count: int
    pending_count: int
    oldest_skipped_checked_at: datetime | None = None
    most_recent_signal_matched_at: datetime | None = None


class StreamCreateRequest(BaseModel):
    """Request body for ``POST /api/streams``. Passwords are never accepted here."""

    kind: str
    url: str
    title: str | None = None
    config: dict | None = None
    poll_interval_seconds: int | None = None
    mode: str | None = None


class StreamUpdateRequest(BaseModel):
    """Request body for ``PATCH /api/streams/:id``."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    poll_interval_seconds: int | None = None
    mode: str | None = None


class EmailStreamCreateRequest(BaseModel):
    """Request body for ``POST /api/streams/email``.

    The password is encrypted before it is stored in the database.
    Do not log the request body for this endpoint.
    """

    model_config = ConfigDict(extra="forbid")

    host: str = Field(min_length=1)
    port: int = Field(default=993, ge=1, le=65535)
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    mailboxes: str = "INBOX"
    mode: str | None = None
    email_capture: EmailCaptureConfig | None = None

    @field_validator("mailboxes")
    @classmethod
    def validate_mailboxes(cls, value: str) -> str:
        mailboxes = [mailbox.strip() for mailbox in value.split(",") if mailbox.strip()]
        validate_watched_mailboxes(mailboxes or ["INBOX"])
        return value


class EmailCaptureUpdateRequest(BaseModel):
    """Narrow request body for the dedicated email capture-policy endpoint."""

    model_config = ConfigDict(extra="forbid")

    strategy: EmailCaptureStrategy
    initial_backfill_count: int | None = Field(default=None, ge=0, le=500, strict=True)


class PrivacyStreamCreateRequest(BaseModel):
    """Dedicated secret-bearing setup; provider host is never user supplied."""

    model_config = ConfigDict(extra="forbid")

    token: SecretStr = Field(min_length=1, max_length=512)
    environment: Literal["live"] = "live"
    history_start: date

    @field_validator("history_start")
    @classmethod
    def validate_history(cls, value):
        if value > datetime.now(UTC).date() or value < date(2014, 1, 1):
            raise ValueError("Choose a history start date from 2014 through today.")
        return value


class GithubStreamCreateRequest(BaseModel):
    """Request body for ``POST /api/streams/github``.

    The token is encrypted before it is stored in the database.
    Do not log the request body for this endpoint.
    """

    owner_repo: str
    token: str
    mode: str | None = None


class JiraStreamCreateRequest(BaseModel):
    """Request body for ``POST /api/streams/jira``.

    The API token is encrypted before it is stored in the database.
    Do not log the request body for this endpoint.
    """

    site_url: str
    project: str
    email: str
    token: str
    jql: str = ""
    mode: str | None = None


class SlackOAuthStartResponse(BaseModel):
    """A local-admin browser authorization URL; it contains no access token."""

    authorize_url: str


class SlackChannelSelectionRequest(BaseModel):
    """The selected channel IDs to capture after the local OAuth callback."""

    model_config = ConfigDict(extra="forbid")

    channel_ids: list[str] = Field(min_length=1, max_length=3)
    mode: str | None = None

    @field_validator("channel_ids")
    @classmethod
    def validate_channel_ids(cls, value: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(item.strip() for item in value if item.strip()))
        if not cleaned or len(cleaned) > 3 or any(len(item) > 255 for item in cleaned):
            raise ValueError("select between one and three valid Slack channel IDs")
        return cleaned


# --- ingest ------------------------------------------------------------------


class IngestUrlRequest(BaseModel):
    """Request body for ``POST /api/ingest/url``."""

    url: str


class IngestNoteRequest(BaseModel):
    """Request body for ``POST /api/ingest/note``."""

    text: str
    title: str | None = None


class IngestResultModel(BaseModel):
    """Result of a manual ingestion. Emits ``{ id, status }`` matching the frontend type."""

    id: uuid.UUID
    status: str
