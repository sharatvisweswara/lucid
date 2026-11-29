import hashlib
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.json_schema import SkipJsonSchema


def account_ref(stream_id, provider_account_id):
    """Use a stream-bound opaque selector, never send provider account IDs to the picker."""
    return hashlib.sha256(f"{stream_id}:{provider_account_id}".encode()).hexdigest()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scope(StrictModel):
    stream_ids: list[UUID] = Field(min_length=1, max_length=100)
    account_ids: list[str] = Field(default_factory=list, max_length=200)
    time_basis: Literal["captured", "received", "posted", "source"]

    @field_validator("account_ids", "stream_ids")
    @classmethod
    def distinct(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("Duplicate sources or accounts are not allowed.")
        return values


class Recurrence(StrictModel):
    cron: str = Field(min_length=1, max_length=120)
    timezone: str = Field(min_length=1, max_length=100)


class Definition(Recurrence):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=8000)
    profile_id: str = Field(min_length=1, max_length=200)
    # Accepted for older clients. New schedules always resolve their source roster at run time.
    scope: SkipJsonSchema[Scope | None] = Field(default=None, exclude=True)
    window: Literal["previous_day", "previous_week"]
    allow_hosted: bool = False


class ScheduleView(Definition):
    id: UUID
    revision: int
    archived: bool
    enabled: bool
    next_due_at: datetime | None


class ProfileView(BaseModel):
    provider: str | None = None
    id: str
    label: str
    model: str
    local: bool
    available: bool
    status: str
    version: str


class AccountChoice(BaseModel):
    id: str
    name: str


class SourceChoice(BaseModel):
    id: UUID
    title: str
    kind: str
    enabled: bool
    last_success_at: datetime | None
    local_only: bool
    accounts: list[AccountChoice]


class RunView(BaseModel):
    id: UUID
    schedule_id: UUID | None
    revision: int | None
    name: str
    trigger: Literal["scheduled", "manual", "test"]
    status: Literal[
        "queued", "running", "succeeded", "failed", "interrupted", "skipped", "cancelled"
    ]
    scheduled_for: datetime
    window_start: datetime
    window_end: datetime
    timezone: str
    profile_id: str
    model_label: str
    model: str
    conversation_id: UUID | None
    turn_id: UUID | None
    assistant_message_id: UUID | None
    coverage: dict
    error_code: str | None
    attempt: int
    created_at: datetime


class AttemptView(BaseModel):
    number: int
    status: str
    error_code: str | None
    created_at: datetime
    started_at: datetime | None
    dispatched_at: datetime | None
    finished_at: datetime | None


class RunDetail(RunView):
    attempts: list[AttemptView]


class RunHistory(BaseModel):
    items: list[RunView]
    next_cursor: str | None
