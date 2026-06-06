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

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
