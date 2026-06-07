from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings, loaded from environment variables and .env file."""

    database_url: str = "postgresql+psycopg://hermione:hermione@localhost:19432/hermione"
    hermione_log_level: str = "INFO"

    # embedding (OpenAI-compatible API — works with Ollama, OpenRouter, etc.)
    embedding_base_url: str = "http://localhost:11434/v1"
    embedding_api_key: str = "ollama"
    embedding_model: str = "nomic-embed-text"
    embedding_dimensions: int = 768

    # llm (OpenAI-compatible API — works with Ollama, OpenRouter, etc.)
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "gemma3:4b"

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

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
