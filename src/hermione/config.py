"""Application settings.

Settings are loaded from environment variables and an optional ``.env`` file.
The path of that file can be overridden with ``HERMIONE_ENV_FILE`` when a
deployment wants a non-default config file.
"""

import os

from pydantic_settings import BaseSettings

# Allow a deployment-specific env file. Falls back to the repo-level ``.env``.
_env_file = os.environ.get("HERMIONE_ENV_FILE", ".env")


class Settings(BaseSettings):
    """Application settings, loaded from environment variables and .env file."""

    # Default local Docker connection string.
    database_url: str = "postgresql+psycopg://hermione:hermione@localhost:19432/hermione"
    hermione_log_level: str = "INFO"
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
    embedding_api_key: str = "ollama"
    embedding_model: str = "nomic-embed-text"
    embedding_dimensions: int = 768

    # llm (OpenAI-compatible API — works with Ollama, OpenRouter, etc.)
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "llama3.2:3b"

    # chunking
    chunk_size: int = 1500
    chunk_overlap: int = 200

    # streams — RSS and email ingestion
    # Env vars: STREAM_POLL_INTERVAL_SECONDS, STREAM_BACKFILL_COUNT, etc.
    stream_poll_interval_seconds: int = 3600
    stream_backfill_count: int = 20
    stream_failure_threshold: int = 5
    stream_http_timeout: float = 30.0

    # IMAP defaults
    # Env vars: IMAP_PORT, IMAP_TLS, IMAP_DEFAULT_MAILBOX, IMAP_CONNECTION_TIMEOUT,
    #           IMAP_KEYRING_PREFIX, IMAP_MAX_ATTACHMENT_SIZE_MB
    imap_port: int = 993
    imap_tls: bool = True
    imap_default_mailbox: str = "INBOX"
    imap_connection_timeout: float = 30.0
    imap_keyring_prefix: str = "hermione/imap"
    imap_max_attachment_size_mb: int = 50

    # ``extra="ignore"`` so deployment-specific env files may carry extra keys
    # without failing to load.
    model_config = {
        "env_file": _env_file,
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()
