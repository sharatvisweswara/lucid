"""Application settings.

Settings are loaded from environment variables and an optional ``.env`` file.
The path of that file can be overridden by setting ``HERMIONE_ENV_FILE`` in the
shell environment before the process starts — the launcher uses this to point
each named instance at its own generated env file under the OS app-data
directory, without touching the project-level ``.env``.

Example::

    HERMIONE_ENV_FILE=~/Library/Application Support/Hermione/dev/.env
"""

import os

from pydantic_settings import BaseSettings

# Allow per-instance env files chosen at launch time.  Falls back to .env so
# that existing single-instance workflows are unchanged.
_env_file = os.environ.get("HERMIONE_ENV_FILE", ".env")


class Settings(BaseSettings):
    """Application settings, loaded from environment variables and .env file."""

    # Fallback for manual runs that do not go through ``hermione up``.
    # The managed runtime writes a per-instance env file with the embedded
    # Postgres socket URL and points child processes at that file.
    database_url: str = "postgresql+psycopg://hermione:hermione@localhost:19432/hermione"
    hermione_log_level: str = "INFO"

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

    # CORS — origins allowed for the web UI dev server.
    # Defaults cover the standard Vite dev server ports.
    # Set CORS_ORIGINS to a JSON array to override, e.g.
    # CORS_ORIGINS=["http://127.0.0.1:9999"]
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # ``extra="ignore"`` so the per-instance env file the launcher generates may
    # carry orchestration keys (HERMIONE_API_PORT, VITE_API_PROXY_TARGET) that
    # aren't Settings fields without failing to load.
    model_config = {
        "env_file": _env_file,
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()
