from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings, loaded from environment variables and .env file."""

    database_url: str = "postgresql+psycopg://hermione:hermione@localhost:19432/hermione"
    hermione_log_level: str = "INFO"
    embedding_dimensions: int = 1536

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
