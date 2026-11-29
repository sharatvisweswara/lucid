"""Application settings.

Settings are loaded from environment variables and an optional ``.env`` file.
The path of that file can be overridden with ``LUCID_ENV_FILE`` when a
deployment wants a non-default config file.
"""

import os
import uuid
from dataclasses import dataclass, field
from typing import Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings

# Allow a deployment-specific env file. Falls back to the repo-level ``.env``.
_env_file = os.environ.get("LUCID_ENV_FILE", ".env")


@dataclass(frozen=True)
class LLMProviderConfig:
    name: Literal["ollama", "openrouter", "openai"]
    kind: Literal["openai_like", "openrouter"]
    base_url: str
    api_key: str = field(repr=False)
    model: str
    supports_structured_outputs: bool = True
    timeout_seconds: float | None = None


class Settings(BaseSettings):
    """Application settings, loaded from environment variables and .env file."""

    # Default local Docker connection string.
    database_url: str = Field(
        default="postgresql+psycopg://lucid:lucid@localhost:19432/lucid", repr=False
    )
    lucid_log_level: str = "INFO"
    lucid_encryption_key: str | None = Field(default=None, repr=False)
    # Native Procrastinate durable worker heartbeat; independent of job slots.
    worker_heartbeat_seconds: float = Field(default=10.0, ge=1.0, le=60.0)
    worker_stale_seconds: float = Field(default=60.0, ge=3.0, le=600.0)
    queue_lag_warning_seconds: float = Field(default=300.0, ge=1.0)
    # Exact-match allowlist. Covers the production Tauri webview origins, which
    # use a custom scheme no regex can sensibly cover: http://tauri.localhost on
    # Windows/Android, tauri://localhost on macOS/Linux/iOS.
    cors_origins: list[str] = [
        "http://tauri.localhost",
        "tauri://localhost",
    ]
    # Any localhost/127.0.0.1 origin on any port is allowed. This is a
    # single-user local backend, and the dev clients bind to assorted localhost
    # ports — the Vite server (5173) and the Tauri dev server (an arbitrary port
    # like 1430) — so matching by pattern avoids chasing port numbers.
    cors_origin_regex: str = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"

    # embedding (OpenAI-compatible API — works with Ollama, OpenRouter, etc.)
    embedding_base_url: str = "http://127.0.0.1:11434/v1"
    embedding_api_key: str = Field(default="ollama", repr=False)
    embedding_model: str = "nomic-embed-text"
    embedding_dimensions: int = 768

    # llm providers
    llm_provider: Literal["ollama", "openrouter", "openai"] = "ollama"
    llm_ollama_base_url: str = "http://127.0.0.1:11434/v1"
    llm_ollama_api_key: str = Field(default="ollama", repr=False)
    llm_ollama_model: str = "llama3.2:3b"
    llm_openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_openrouter_api_key: str = Field(default="", repr=False)
    # Cloud model IDs use the selected provider catalog, not Ollama tags.
    llm_openrouter_model: str = ""
    llm_openai_base_url: str = "https://api.openai.com/v1"
    llm_openai_api_key: str = Field(default="", repr=False)
    llm_openai_model: str = ""
    llm_ollama_models: list[str] = Field(default_factory=list, max_length=256)
    llm_openrouter_models: list[str] = Field(default_factory=list, max_length=256)
    llm_openai_models: list[str] = Field(default_factory=list, max_length=256)
    chat_llm_base_url: str | None = None
    chat_llm_api_key: str | None = Field(default=None, repr=False)
    chat_llm_model: str | None = None
    # Additional operator-approved chat models on the configured chat endpoint.
    scheduled_ai_models: list[str] = Field(default_factory=list, max_length=32)
    chat_llm_timeout: float = 300.0
    chat_turn_timeout: float = Field(default=600.0, ge=30.0)
    chat_turn_stale_seconds: int = Field(default=120, ge=30)
    chat_turn_max_model_calls: int = Field(default=4, ge=1)
    chat_turn_max_tool_calls: int = Field(default=8, ge=1)
    chat_turn_max_output_chars: int = Field(default=24000, ge=1000)
    chat_turn_max_total_tokens: int = Field(default=32000, ge=1000)

    # chunking
    chunk_size: int = 1500
    chunk_overlap: int = 200

    # streams — RSS and email ingestion
    # Env vars: STREAM_POLL_INTERVAL_SECONDS, STREAM_BACKFILL_COUNT, etc.
    stream_poll_interval_seconds: int = 3600
    stream_backfill_count: int = 20
    stream_failure_threshold: int = 5
    stream_http_timeout: float = 30.0

    # Use explicit aliases: old experimental dotenv keys must not enable production.
    plaid_client_id: str = Field(default="", validation_alias="LUCID_PLAID_CLIENT_ID", repr=False)
    plaid_secret: str = Field(default="", validation_alias="LUCID_PLAID_SECRET", repr=False)
    plaid_environment: Literal["sandbox", "production"] = Field(
        default="sandbox", validation_alias="LUCID_PLAID_ENVIRONMENT"
    )
    plaid_redirect_uri: str = Field(default="", validation_alias="LUCID_PLAID_REDIRECT_URI")

    # Experimental, observation-only email decisions; never controls admission.
    decision_shadow_enabled: bool = False
    decision_shadow_deciders: list[dict] = Field(default_factory=list, repr=False)
    decision_shadow_timeout_seconds: float = Field(default=60.0, gt=0.0, le=120.0)
    decision_shadow_language: str = Field(default="und", min_length=2, max_length=35)

    # Shared content understanding, distinct from triage/admission policy.
    understanding_enabled: bool = False
    understanding_base_url: str = "http://127.0.0.1:11434"
    understanding_classifier_model: str = "lucid-tev-8k"
    understanding_classifier_context: int = Field(default=8192, ge=2048, le=32768)
    understanding_extractor_model: str = "numind/nuextract3:Q4_K_M"
    understanding_timeout_seconds: float = Field(default=90, ge=1, le=300)
    understanding_run_timeout_seconds: float = Field(default=600, ge=30, le=1800)
    understanding_max_windows: int = Field(default=16, ge=1, le=64)

    # Explicit, user-approved retained-document cohort; no implicit corpus scan.
    associations_enabled: bool = False
    association_pilot_documents: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    association_object_batch: int = Field(default=25, ge=1, le=25)
    association_candidate_batch: int = Field(default=50, ge=1, le=50)
    association_visible_per_object: int = Field(default=10, ge=1, le=10)
    association_pilot_pair_limit: int = Field(default=50, ge=1, le=50)
    association_policies: list[dict] = Field(default_factory=list, max_length=16)

    # IMAP defaults
    # Env vars: IMAP_PORT, IMAP_TLS, IMAP_DEFAULT_MAILBOX, IMAP_CONNECTION_TIMEOUT,
    #           IMAP_KEYRING_PREFIX, IMAP_MAX_ATTACHMENT_SIZE_MB
    imap_port: int = 993
    imap_tls: bool = True
    imap_default_mailbox: str = "INBOX"
    imap_connection_timeout: float = 30.0
    imap_keyring_prefix: str = "lucid/imap"
    imap_max_attachment_size_mb: int = 50
    imap_new_metadata_batch_size: int = Field(default=200, ge=1, le=1000)
    imap_signal_recheck_batch_size: int = Field(default=200, ge=1, le=1000)
    imap_capture_batch_size: int = Field(default=20, ge=1, le=100)

    # Slack capture remains rate- and participation-bounded. Captured source
    # messages are retained as evidence for the shared understanding pipeline.
    slack_oauth_client_id: str = ""
    slack_oauth_client_secret: str = Field(default="", repr=False)
    slack_oauth_redirect_uri: str = "http://127.0.0.1:8000/api/streams/slack/oauth/callback"
    slack_snapshot_interval_seconds: int = Field(default=900, ge=900)
    slack_max_channels: int = Field(default=3, ge=1, le=10)
    slack_initial_backfill_roots: int = Field(default=100, ge=1, le=500)
    slack_history_pages_per_poll: int = Field(default=2, ge=1, le=10)
    slack_snapshot_batch_size: int = Field(default=20, ge=1, le=100)
    slack_max_messages_per_thread: int = Field(default=100, ge=1, le=500)
    slack_reconciliation_roots_per_poll: int = Field(default=20, ge=1, le=100)
    slack_temporary_thread_chars: int = Field(default=12 * 1024, ge=512, le=128 * 1024)
    slack_summary_max_chars: int = Field(default=2_000, ge=200, le=10_000)

    # ``extra="ignore"`` so deployment-specific env files may carry extra keys
    # without failing to load.
    model_config = {
        "env_file": _env_file,
        "env_file_encoding": "utf-8",
        "extra": "ignore",
        "hide_input_in_errors": True,
    }

    @model_validator(mode="after")
    def validate_association_policies(self):
        from lucid.associations.policies import validate_rules

        try:
            self.association_policies = validate_rules(self.association_policies)
        except ValueError:
            raise PydanticCustomError(
                "association_policy_config", "ASSOCIATION_POLICIES is invalid."
            ) from None
        return self

    @model_validator(mode="after")
    def validate_shadow_configuration(self):
        from lucid.decisions.service import validate_deciders

        try:
            self.decision_shadow_deciders = validate_deciders(self.decision_shadow_deciders)
        except ValueError:
            raise PydanticCustomError(
                "decision_shadow_config", "DECISION_SHADOW_DECIDERS is invalid."
            ) from None
        if self.decision_shadow_enabled and not self.decision_shadow_deciders:
            raise PydanticCustomError(
                "decision_shadow_config",
                "DECISION_SHADOW_ENABLED requires at least one configured decider.",
            )
        return self

    @model_validator(mode="after")
    def validate_heartbeat_window(self):
        if self.worker_stale_seconds < 3 * self.worker_heartbeat_seconds:
            raise PydanticCustomError(
                "heartbeat_window",
                "WORKER_STALE_SECONDS must be at least 3x WORKER_HEARTBEAT_SECONDS.",
            )
        return self

    def provider_config(self, name: Literal["ollama", "openrouter", "openai"]):
        base = getattr(self, f"llm_{name}_base_url").rstrip("/")
        key = getattr(self, f"llm_{name}_api_key")
        self.check_endpoint_key(base, key, name)
        return LLMProviderConfig(
            name=name,
            kind="openrouter" if name == "openrouter" else "openai_like",
            base_url=base,
            api_key=key,
            model=getattr(self, f"llm_{name}_model"),
        )

    def check_endpoint_key(self, base: str, key: str, provider: str | None = None):
        endpoints = {
            "openrouter": "https://openrouter.ai/api/v1",
            "openai": "https://api.openai.com/v1",
        }
        from lucid.deployment import _valid_endpoint

        if not _valid_endpoint(base):
            raise ValueError("Invalid model endpoint")
        for name, canonical in endpoints.items():
            other_key = getattr(self, f"llm_{name}_api_key")
            if (provider == name or (key and key == other_key)) and base.rstrip("/") != canonical:
                raise ValueError("A hosted provider credential must use its own HTTPS endpoint")

    @property
    def llm_provider_config(self) -> LLMProviderConfig:
        return self.provider_config(self.llm_provider)

    @property
    def chat_llm_provider_config(self) -> LLMProviderConfig:
        return self.chat_config(self.llm_provider_config)

    def chat_config(self, provider: LLMProviderConfig) -> LLMProviderConfig:
        base = (
            self.chat_llm_base_url if self.chat_llm_base_url is not None else provider.base_url
        ).rstrip("/")
        origins = {
            "https://openrouter.ai/api/v1": "openrouter",
            "https://api.openai.com/v1": "openai",
        }
        name = origins.get(base, provider.name if base == provider.base_url else "ollama")
        # Each endpoint owns its key. A legacy override to a different origin must
        # supply a dedicated key or use that named provider's own configuration.
        key = self.chat_llm_api_key
        if key is None:
            if base == provider.base_url:
                key = provider.api_key
            elif name in ("openai", "openrouter"):
                key = getattr(self, f"llm_{name}_api_key")
            else:
                key = "ollama" if provider.api_key == "ollama" else ""
        self.check_endpoint_key(base, key, name)
        return LLMProviderConfig(
            name=name,
            kind="openrouter" if name == "openrouter" else "openai_like",
            base_url=base,
            api_key=key,
            model=provider.model if self.chat_llm_model is None else self.chat_llm_model,
            timeout_seconds=self.chat_llm_timeout,
        )


settings = Settings()
