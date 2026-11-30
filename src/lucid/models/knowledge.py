import enum
import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from lucid.graph.names import entity_name_key_default

_ts = DateTime(timezone=True)


class DocumentStatus(enum.Enum):
    pending = "pending"
    processing = "processing"
    ready = "ready"
    failed = "failed"


class TriageDisposition(enum.Enum):
    skipped = "skipped"
    pending = "pending"
    indexed = "indexed"
    quarantined = "quarantined"
    rejected = "rejected"


class StreamKind(enum.Enum):
    rss = "rss"
    email = "email"
    calendar = "calendar"
    github = "github"
    jira = "jira"
    slack = "slack"
    privacy = "privacy"
    teller = "teller"  # Historical source attribution only.
    plaid = "plaid"


class StreamMode(enum.Enum):
    inbox = "inbox"
    capture = "capture"


class Base(DeclarativeBase):
    pass


class EncryptedSecret(Base):
    __tablename__ = "encrypted_secrets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, server_default=func.now(), onupdate=func.now()
    )


class Stream(Base):
    __tablename__ = "streams"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[StreamKind] = mapped_column(nullable=False)
    mode: Mapped[StreamMode] = mapped_column(nullable=False, default=StreamMode.capture)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    secret_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("encrypted_secrets.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    cursor: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    plaid_next_poll_at: Mapped[datetime | None] = mapped_column(_ts)
    last_success_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    documents: Mapped[list["Document"]] = relationship(
        back_populates="stream", foreign_keys="Document.stream_id"
    )
    secret: Mapped["EncryptedSecret | None"] = relationship()

    __table_args__ = (UniqueConstraint("kind", "url", name="uq_streams_kind_url"),)


class PlaidSyncBatch(Base):
    """Complete, validated delta awaiting durable application to the local library."""

    __tablename__ = "plaid_sync_batches"
    stream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("streams.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[str] = mapped_column(Text, primary_key=True)
    start_cursor: Mapped[str | None] = mapped_column(Text)
    next_cursor: Mapped[str] = mapped_column(Text)
    update_status: Mapped[str] = mapped_column(Text)
    account: Mapped[dict] = mapped_column(JSONB)
    changes: Mapped[list] = mapped_column(JSONB)
    applied: Mapped[int] = mapped_column(Integer, nullable=False)


class PlaidSetup(Base):
    """Durable one-use Link exchange and encrypted pre-activation credentials."""

    __tablename__ = "plaid_setups"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    capability_hash: Mapped[str] = mapped_column(String(64), unique=True)
    profile: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(_ts)
    status: Mapped[str] = mapped_column(String(32))
    repair_stream_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("streams.id", ondelete="CASCADE")
    )
    stream_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    item_id: Mapped[str | None] = mapped_column(Text)
    token_ciphertext: Mapped[str | None] = mapped_column(Text)
    link_ciphertext: Mapped[str | None] = mapped_column(Text)
    accounts: Mapped[list | dict] = mapped_column(JSONB, default=list)


class SourceObservation(Base):
    """Versioned adapter-allowlisted provider facts, independent of model output."""

    __tablename__ = "source_observations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("streams.id", ondelete="CASCADE"), nullable=False
    )
    record_type: Mapped[str] = mapped_column(String(40), nullable=False)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    observed_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    __table_args__ = (
        Index("ix_source_observations_item", "stream_id", "record_type", "external_id", "id"),
        Index("ix_source_observations_document", "document_id"),
    )


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    documents: Mapped[list["Document"]] = relationship(back_populates="source")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    normalized_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    canonical_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    evidence_generation: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Pins the analysis responsible for publishing this generation's completed ingestion.
    ingestion_understanding_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[DocumentStatus] = mapped_column(
        default=DocumentStatus.pending,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), nullable=False)
    source_meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    stream_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("streams.id", ondelete="SET NULL"), nullable=True
    )
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True, default=None)
    snoozed_until: Mapped[datetime | None] = mapped_column(_ts, nullable=True, default=None)
    resurfaced_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, server_default=func.now(), onupdate=func.now()
    )

    @property
    def indexed_for_understanding(self) -> bool:
        """The source is durably indexed, even while its mandatory analysis is pending."""
        return self.status == DocumentStatus.ready or (
            self.evidence_generation is not None
            and self.ingestion_understanding_run_id is not None
        )

    source: Mapped["Source"] = relationship(back_populates="documents")
    stream: Mapped["Stream | None"] = relationship(
        back_populates="documents", foreign_keys=[stream_id]
    )
    summary: Mapped["Summary | None"] = relationship(
        back_populates="document",
        uselist=False,
        primaryjoin="and_(Document.id == Summary.document_id, Summary.is_current == True)",
    )
    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", order_by="Chunk.position"
    )
    document_entities: Mapped[list["DocumentEntity"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index(
            "ix_documents_title_fts",
            text("to_tsvector('english', title)"),
            postgresql_using="gin",
        ),
        Index(
            "uq_documents_stream_external",
            "stream_id",
            "external_id",
            unique=True,
            postgresql_where=text("stream_id IS NOT NULL"),
        ),
        Index("ix_documents_stream_archived", "stream_id", "archived_at"),
        Index(
            "ix_documents_snoozed_due",
            "snoozed_until",
            postgresql_where=text("snoozed_until IS NOT NULL AND archived_at IS NULL"),
        ),
    )


class EvidenceVersion(Base):
    """A source snapshot, independent from generated document derivatives."""

    __tablename__ = "evidence_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    generation: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    __table_args__ = (UniqueConstraint("document_id", "generation"),)


class UnderstandingRun(Base):
    __tablename__ = "understanding_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_generation: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_generation: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    report: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    request_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    __table_args__ = (UniqueConstraint("document_id", "evidence_generation", "policy_generation"),)


class UnderstandingRevision(Base):
    """Immutable interpretation, independent of a mutable worker checkpoint."""

    __tablename__ = "understanding_revisions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    evidence_generation: Mapped[str] = mapped_column(String(64))
    payload_hash: Mapped[str] = mapped_column(String(64))
    report: Mapped[dict] = mapped_column(JSONB)
    contracts: Mapped[dict] = mapped_column(JSONB)
    lineage: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    __table_args__ = (UniqueConstraint("document_id", "payload_hash"),)


class UnderstandingObjectRevision(Base):
    __tablename__ = "understanding_object_revisions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("understanding_revisions.id", ondelete="CASCADE"), index=True
    )
    class_id: Mapped[str] = mapped_column(String(80))
    source_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    origin: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSONB)


class UnderstandingState(Base):
    __tablename__ = "understanding_state"
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("understanding_revisions.id", ondelete="CASCADE")
    )
    correction_version: Mapped[int] = mapped_column(Integer, default=0)
    summary_stale: Mapped[bool] = mapped_column(Boolean, default=False)


class CorrectionDecision(Base):
    __tablename__ = "understanding_corrections"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("understanding_revisions.id", ondelete="CASCADE")
    )
    version: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    payload_hash: Mapped[str] = mapped_column(String(64))
    undo_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("understanding_corrections.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("document_id", "version"),
        UniqueConstraint("document_id", "idempotency_key"),
    )


class CorrectionOperation(Base):
    __tablename__ = "understanding_correction_operations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    decision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("understanding_corrections.id", ondelete="CASCADE"), index=True
    )
    target_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("understanding_object_revisions.id", ondelete="CASCADE"), nullable=True
    )
    before_values: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    position: Mapped[int] = mapped_column(Integer)
    class_id: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSONB)


class EffectiveCategory(Base):
    __tablename__ = "effective_categories"
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    class_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    evidence_generation: Mapped[str] = mapped_column(String(64))
    contract: Mapped[str] = mapped_column(String(64))
    classification_generation: Mapped[str] = mapped_column(String(64))
    selected: Mapped[bool] = mapped_column(Boolean)
    origin: Mapped[str] = mapped_column(String(20))
    __table_args__ = (Index("ix_effective_categories_selected", "class_id", "selected"),)


class AssociationCoverage(Base):
    __tablename__ = "association_coverage"
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    report: Mapped[dict] = mapped_column(JSONB, default=dict)


class AssociationObservation(Base):
    """Current effective, applicable builder input, not a factual relationship."""

    __tablename__ = "association_observations"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    object_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("understanding_object_revisions.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    builder_id: Mapped[str] = mapped_column(String(80))
    builder_revision: Mapped[str] = mapped_column(String(64))
    class_id: Mapped[str] = mapped_column(String(80))
    class_contract: Mapped[str] = mapped_column(String(64))
    evidence_generation: Mapped[str] = mapped_column(String(64))
    logical_key: Mapped[str] = mapped_column(String(64), unique=True)
    scope_key: Mapped[str] = mapped_column(String(64))
    input_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    candidate_after: Mapped[int] = mapped_column(BigInteger, default=0)
    dirty: Mapped[bool] = mapped_column(Boolean, default=True)
    coverage: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (
        Index("ix_association_candidates", "builder_id", "scope_key", "id"),
        Index("ix_association_dirty", "dirty", "id"),
    )


class AssociationProposal(Base):
    """Immutable comparison of two specific effective object observations."""

    __tablename__ = "association_proposals"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    builder_id: Mapped[str] = mapped_column(String(80))
    builder_revision: Mapped[str] = mapped_column(String(64))
    predicate: Mapped[str] = mapped_column(String(80))
    semantic_key: Mapped[str] = mapped_column(String(64), index=True)
    input_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    left_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    right_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    comparison: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("semantic_key", "input_hash"),
        UniqueConstraint("semantic_key", "version"),
    )


class AssociationParticipant(Base):
    __tablename__ = "association_participants"
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("association_proposals.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(16), primary_key=True)
    object_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("understanding_object_revisions.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    logical_key: Mapped[str] = mapped_column(String(64), index=True)
    input_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("role IN ('left', 'right')"),)


class AssociationDecision(Base):
    __tablename__ = "association_decisions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("association_proposals.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(20))
    idempotency_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    defer_until: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    origin: Mapped[str] = mapped_column(String(16), default="user", server_default="user")
    policy: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("proposal_id", "version"),
        CheckConstraint("action IN ('confirm', 'reject', 'defer', 'revoke', 'restore')"),
        CheckConstraint(
            "(origin = 'user' AND policy IS NULL) OR "
            "(origin = 'rule' AND action = 'confirm' AND policy IS NOT NULL "
            "AND jsonb_typeof(policy) = 'object')",
            name="ck_association_decision_origin",
        ),
    )


class AssociationReview(Base):
    __tablename__ = "association_review"
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("association_proposals.id", ondelete="CASCADE"), primary_key=True
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("association_decisions.id", ondelete="CASCADE")
    )
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    defer_until: Mapped[datetime | None] = mapped_column(_ts, nullable=True)


class ConfirmedAssociation(Base):
    __tablename__ = "confirmed_associations"
    semantic_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("association_proposals.id", ondelete="CASCADE"), unique=True
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("association_decisions.id", ondelete="CASCADE"), unique=True
    )
    left_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    right_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )


class Summary(Base):
    __tablename__ = "summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="summary")


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(), nullable=True)
    section_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="chunks")

    __table_args__ = (
        Index("ix_chunks_document_position", "document_id", "position"),
        Index(
            "ix_chunks_fts",
            text("to_tsvector('english', content)"),
            postgresql_using="gin",
        ),
        Index(
            "ix_chunks_section_fts",
            text("to_tsvector('english', coalesce(section_path, ''))"),
            postgresql_using="gin",
        ),
    )


class Link(Base):
    __tablename__ = "links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    to_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    link_type: Mapped[str] = mapped_column(String(50), nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    from_document: Mapped["Document"] = relationship(foreign_keys=[from_document_id])
    to_document: Mapped["Document"] = relationship(foreign_keys=[to_document_id])

    __table_args__ = (
        Index("ix_links_from_document", "from_document_id"),
        Index("ix_links_to_document", "to_document_id"),
    )


class Entity(Base):
    """A named entity extracted from one or more documents."""

    __tablename__ = "entities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    name_key: Mapped[str] = mapped_column(Text, nullable=False, default=entity_name_key_default)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    identity_scope: Mapped[str] = mapped_column(
        Text, nullable=False, default="global", server_default="global"
    )
    canonical_entity_id: Mapped[int | None] = mapped_column(
        ForeignKey("entities.id", ondelete="RESTRICT"), nullable=True
    )
    retired_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    document_entities: Mapped[list["DocumentEntity"]] = relationship(back_populates="entity")

    __table_args__ = (
        Index("ix_entities_name", "name"),
        Index("ix_entities_canonical_entity_id", "canonical_entity_id"),
        Index(
            "uq_entities_active_key",
            "identity_scope",
            "name_key",
            "entity_type",
            unique=True,
            postgresql_where=text("canonical_entity_id IS NULL"),
        ),
    )


class EntityAlias(Base):
    """A user-curated alternate spelling for a canonical entity."""

    __tablename__ = "entity_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_entity_id: Mapped[int] = mapped_column(
        ForeignKey("entities.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    name_key: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "name_key",
            "entity_type",
            name="uq_entity_aliases_name_key_type",
        ),
        Index("ix_entity_aliases_canonical_entity_id", "canonical_entity_id"),
    )


class EntityCurationEvent(Base):
    """Append-only provenance for manual and migration entity curation."""

    __tablename__ = "entity_curation_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    canonical_entity_id: Mapped[int | None] = mapped_column(
        ForeignKey("entities.id", ondelete="RESTRICT"), nullable=True
    )
    source_entity_id: Mapped[int | None] = mapped_column(
        ForeignKey("entities.id", ondelete="RESTRICT"), nullable=True
    )
    payload: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    idempotency_key: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "operation in ('merge', 'alias_added', 'alias_removed', 'migration_normalization')",
            name="ck_entity_curation_events_operation",
        ),
        Index("ix_entity_curation_events_canonical", "canonical_entity_id"),
        Index("ix_entity_curation_events_source", "source_entity_id"),
    )


class DocumentEntity(Base):
    """Join table linking entities to the documents that mention them."""

    __tablename__ = "document_entities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    entity_id: Mapped[int] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="document_entities")
    entity: Mapped["Entity"] = relationship(back_populates="document_entities")

    __table_args__ = (
        UniqueConstraint("document_id", "entity_id", name="uq_document_entities"),
        Index("ix_document_entities_document", "document_id"),
        Index("ix_document_entities_entity", "entity_id"),
    )


class EmailTriageConfig(Base):
    """Per-stream triage configuration for email (IMAP) streams."""

    __tablename__ = "email_triage_config"

    stream_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("streams.id", ondelete="CASCADE"), primary_key=True
    )
    allow_senders: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    deny_senders: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    allow_domains: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    deny_domains: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    drop_bulk: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    run_classifier: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    promotional_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.6)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, server_default=func.now(), onupdate=func.now()
    )

    stream: Mapped["Stream"] = relationship()


class StreamTriageLedger(Base):
    """One row per (stream_id, external_id) ever seen — dedup store and audit log."""

    __tablename__ = "stream_triage_ledger"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stream_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("streams.id", ondelete="CASCADE"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    disposition: Mapped[TriageDisposition] = mapped_column(nullable=False)
    scores: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    shadow_decision: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    labels: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    decided_by_rule: Mapped[str] = mapped_column(Text, nullable=False)
    classifier_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    message_ref: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    source_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_ingested_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    signal_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    last_signal_checked_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    signal_matched_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    capture_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    capture_last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_capture_retry_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    review_decision: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_reason_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    stream: Mapped["Stream"] = relationship()
    document: Mapped["Document | None"] = relationship()

    __table_args__ = (
        UniqueConstraint("stream_id", "external_id", name="uq_triage_ledger_stream_external"),
        Index("ix_triage_ledger_stream_disposition", "stream_id", "disposition"),
        Index("ix_triage_ledger_content_hash", "content_hash"),
        Index(
            "ix_triage_ledger_stream_disposition_signal_checked",
            "stream_id",
            "disposition",
            "last_signal_checked_at",
        ),
        Index(
            "ix_triage_ledger_stream_disposition_capture_retry",
            "stream_id",
            "disposition",
            "next_capture_retry_at",
        ),
        CheckConstraint(
            "disposition::text not in ('skipped', 'pending') or document_id is null",
            name="ck_triage_ledger_selective_without_document",
        ),
    )


class EmailMessageLocation(Base):
    """A mailbox/UID locator for a selectively captured email message."""

    __tablename__ = "email_message_locations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ledger_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("stream_triage_ledger.id", ondelete="CASCADE"),
        nullable=False,
    )
    stream_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("streams.id", ondelete="CASCADE"), nullable=False
    )
    mailbox: Mapped[str] = mapped_column(Text, nullable=False)
    uidvalidity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uid: Mapped[int] = mapped_column(BigInteger, nullable=False)
    flags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default=text("'{}'::text[]")
    )
    present: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    last_seen_at: Mapped[datetime] = mapped_column(_ts, nullable=False, server_default=func.now())
    last_checked_at: Mapped[datetime] = mapped_column(
        _ts, nullable=False, server_default=func.now()
    )

    ledger: Mapped["StreamTriageLedger"] = relationship()
    stream: Mapped["Stream"] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "stream_id",
            "mailbox",
            "uidvalidity",
            "uid",
            name="uq_email_message_locations_stream_mailbox_uid",
        ),
        Index("ix_email_message_locations_ledger_id", "ledger_id"),
        Index(
            "ix_email_message_locations_stream_present_checked",
            "stream_id",
            "present",
            "last_checked_at",
        ),
    )


class IntelligenceSession(Base):
    """A persisted Intelligence page session (Ask / Search / Chat query)."""

    __tablename__ = "intelligence_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    # Original-case query for display. Uniqueness is enforced case-insensitively
    # via the lower(query) index below.
    query: Mapped[str] = mapped_column(Text, nullable=False)
    # Canonical LibraryFilters carried with this session's retrieval work.
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    preview: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Job status: pending → processing → ready | failed. A row is created
    # pending; the worker fills result and flips it to ready (or failed).
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    # The computed payload, written by the worker when status becomes ready.
    # ask → {answer, citations:[...]}; search → {results:[...], count}.
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Failure detail when status is failed.
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("mode in ('ask', 'search')", name="ck_intelligence_sessions_mode"),
        CheckConstraint(
            "status in ('pending', 'processing', 'ready', 'failed')",
            name="ck_intelligence_sessions_status",
        ),
        Index(
            "uq_intelligence_sessions_mode_query_scope_ci",
            "mode",
            text("lower(query)"),
            "scope",
            unique=True,
        ),
        Index("ix_intelligence_sessions_updated_at", text("updated_at DESC")),
    )


class ModelRoutingSettings(Base):
    """Single operator preference row; credentials live only in private server configuration."""

    __tablename__ = "model_routing_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    role_defaults: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    preserve_native_defaults: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    global_profile_id: Mapped[str | None] = mapped_column(Text)
    overrides: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class ChatConversation(Base):
    """A durable multi-turn chat conversation for the Intelligence page."""

    __tablename__ = "chat_conversations"

    model_profile: Mapped[dict | None] = mapped_column(JSONB)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    preview: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, server_default=func.now(), onupdate=func.now()
    )

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.position",
    )
    turns: Mapped[list["ChatTurn"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatTurn.created_at",
    )

    __table_args__ = (
        CheckConstraint(
            "status in ('processing', 'ready', 'failed', 'cancelled')",
            name="ck_chat_conversations_status",
        ),
        Index("ix_chat_conversations_updated_at", text("updated_at DESC")),
    )


class ChatMessage(Base):
    """One message in a durable chat conversation."""

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")
    citations: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    tool_trace: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    conversation: Mapped["ChatConversation"] = relationship(back_populates="messages")

    __table_args__ = (
        CheckConstraint("role in ('user', 'assistant')", name="ck_chat_messages_role"),
        CheckConstraint(
            "status in ('pending', 'processing', 'ready', 'failed', 'cancelled')",
            name="ck_chat_messages_status",
        ),
        UniqueConstraint(
            "conversation_id",
            "position",
            name="uq_chat_messages_conversation_position",
        ),
        Index("ix_chat_messages_conversation_position", "conversation_id", "position"),
    )


class ChatTurn(Base):
    """Durable execution state for one queued assistant turn."""

    __tablename__ = "chat_turns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_messages.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    assistant_message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_messages.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    procrastinate_job_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    phase: Mapped[str] = mapped_column(String(64), nullable=False, default="queued")
    assistant_draft: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline_at: Mapped[datetime] = mapped_column(_ts, nullable=False)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        _ts, server_default=func.now(), onupdate=func.now()
    )

    conversation: Mapped["ChatConversation"] = relationship(back_populates="turns")
    user_message: Mapped["ChatMessage"] = relationship(foreign_keys=[user_message_id])
    assistant_message: Mapped["ChatMessage"] = relationship(foreign_keys=[assistant_message_id])
    events: Mapped[list["ChatTurnEvent"]] = relationship(
        back_populates="turn",
        cascade="all, delete-orphan",
        order_by="ChatTurnEvent.sequence",
    )

    __table_args__ = (
        CheckConstraint(
            "status in ('queued', 'running', 'cancel_requested', "
            "'succeeded', 'failed', 'cancelled')",
            name="ck_chat_turns_status",
        ),
        Index(
            "uq_chat_turns_one_active_per_conversation",
            "conversation_id",
            unique=True,
            postgresql_where=text("status in ('queued', 'running', 'cancel_requested')"),
        ),
        Index("ix_chat_turns_status_updated_at", "status", "updated_at"),
    )


class ChatTurnEvent(Base):
    """Replayable coarse progress event for a durable chat turn."""

    __tablename__ = "chat_turn_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    turn_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_turns.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())

    turn: Mapped["ChatTurn"] = relationship(back_populates="events")

    __table_args__ = (
        UniqueConstraint("turn_id", "sequence", name="uq_chat_turn_events_turn_sequence"),
        Index("ix_chat_turn_events_turn_sequence", "turn_id", "sequence"),
    )


class ActivityEvent(Base):
    """Append-only operational journal; identifiers deliberately have no foreign keys.

    Events can precede a document/source commit and survive deletion of that object.
    Never put provider responses, errors, configuration, or task arguments here.
    """

    __tablename__ = "activity_events"
    __table_args__ = (
        Index("ix_activity_category_id", "category", "id"),
        Index("ix_activity_status_id", "status", "id"),
        Index("ix_activity_run_id", "run_id", "id"),
        Index("ix_activity_parent_id", "parent_run_id", "id"),
        Index("ix_activity_job_id", "job_id", "id"),
        Index("ix_activity_occurred_at", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_run_id: Mapped[str | None] = mapped_column(String(100))
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(String(240), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(_ts, server_default=func.clock_timestamp())
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    stream_id: Mapped[str | None] = mapped_column(String(36))
    document_id: Mapped[str | None] = mapped_column(String(36))
    source_name: Mapped[str | None] = mapped_column(String(160))
    document_title: Mapped[str | None] = mapped_column(String(160))
    counts: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class ActivityRun(Base):
    """Latest-event projection and expiring liveness proof for inline work.

    This is not a queue: Procrastinate alone schedules and executes jobs.
    """

    __tablename__ = "activity_runs"
    __table_args__ = (
        Index("ix_activity_runs_open", "terminal", "updated_at", "latest_event_id"),
        Index("ix_activity_runs_job", "job_id", "terminal"),
        Index("ix_activity_runs_latest_event", "latest_event_id", unique=True),
    )
    run_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    latest_event_id: Mapped[int] = mapped_column(
        ForeignKey("activity_events.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    terminal: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(_ts, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(_ts)


class AISchedule(Base):
    __tablename__ = "ai_schedules"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    definition: Mapped[dict] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(default=True)
    archived: Mapped[bool] = mapped_column(default=False)
    next_due_at: Mapped[datetime | None] = mapped_column(_ts, index=True)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())


class AIScheduleRevision(Base):
    __tablename__ = "ai_schedule_revisions"
    schedule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_schedules.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    definition: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())


class ScheduledAIRun(Base):
    __tablename__ = "scheduled_ai_runs"
    __table_args__ = (
        Index(
            "uq_scheduled_ai_occurrence",
            "schedule_id",
            "scheduled_for",
            unique=True,
            postgresql_where=text("trigger = 'scheduled'"),
        ),
        Index(
            "uq_scheduled_ai_active",
            "schedule_id",
            unique=True,
            postgresql_where=text("status in ('queued','running')"),
        ),
        Index("ix_scheduled_ai_history", "created_at", "id"),
        Index("ix_scheduled_ai_state", "status", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_schedules.id"))
    revision: Mapped[int | None] = mapped_column(Integer)
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    request_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    request_hash: Mapped[str | None] = mapped_column(String(64))
    scheduled_for: Mapped[datetime] = mapped_column(_ts)
    window_start: Mapped[datetime] = mapped_column(_ts)
    window_end: Mapped[datetime] = mapped_column(_ts)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    manifest: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    coverage: Mapped[dict] = mapped_column(JSONB, default=dict)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_conversations.id"), unique=True
    )
    turn_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("chat_turns.id"), unique=True)
    assistant_message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("chat_messages.id"))
    error_code: Mapped[str | None] = mapped_column(String(64))
    attempt: Mapped[int] = mapped_column(default=0)
    opened_at: Mapped[datetime | None] = mapped_column(_ts)
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())


class ScheduledAIAttempt(Base):
    __tablename__ = "scheduled_ai_attempts"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scheduled_ai_runs.id"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4)
    status: Mapped[str] = mapped_column(String(16))
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    retry_key: Mapped[str | None] = mapped_column(String(128))
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(_ts, server_default=func.now())
    heartbeat_at: Mapped[datetime | None] = mapped_column(_ts)
    dispatched_at: Mapped[datetime | None] = mapped_column(_ts)
    finished_at: Mapped[datetime | None] = mapped_column(_ts)
    __table_args__ = (UniqueConstraint("run_id", "retry_key"),)
