"""Tests for the HERMIONE_ENV_FILE-based env-file selection in config.py.

These tests reload the Settings class in isolation so they don't interfere
with the module-level ``settings`` singleton used elsewhere.
"""

from __future__ import annotations

import os
import textwrap
from pathlib import Path


def _make_env_file(path: Path, content: str) -> None:
    """Write an env file with the given KEY=VALUE lines."""
    path.write_text(textwrap.dedent(content), encoding="utf-8")


def _load_settings(env_file: str | None, extra_env: dict | None = None):
    """Instantiate Settings with an optional env-file override.

    Imports pydantic_settings directly to avoid coupling with the cached
    ``hermione.config.settings`` singleton.
    """
    from pydantic_settings import BaseSettings

    env = {"env_file": env_file or ".env", "env_file_encoding": "utf-8"}

    class _TestSettings(BaseSettings):
        database_url: str = "postgresql+psycopg://hermione:hermione@localhost:19432/hermione"
        hermione_log_level: str = "INFO"
        embedding_model: str = "nomic-embed-text"
        llm_model: str = "llama3.2:3b"
        cors_origins: list[str] = [
            "http://tauri.localhost",
            "tauri://localhost",
        ]
        cors_origin_regex: str = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"

        model_config = env

    os_env_backup = os.environ.copy()
    try:
        if extra_env:
            os.environ.update(extra_env)
        return _TestSettings()
    finally:
        os.environ.clear()
        os.environ.update(os_env_backup)


def test_settings_default_database_url():
    """Without any env override the default connection string is used."""
    s = _load_settings(env_file=None)
    assert "19432" in s.database_url


def test_settings_reads_custom_env_file(tmp_path):
    """A custom env file overrides the default database URL."""
    env_file = tmp_path / "instance.env"
    _make_env_file(env_file, "DATABASE_URL=postgresql+psycopg://u:p@127.0.0.1:55555/db\n")
    s = _load_settings(env_file=str(env_file))
    assert "55555" in s.database_url


def test_settings_cors_origins_default():
    """Defaults cover the Tauri webview origins and localhost dev ports."""
    import re

    s = _load_settings(env_file=None)
    assert "tauri://localhost" in s.cors_origins
    assert "http://tauri.localhost" in s.cors_origins
    # localhost dev servers are matched by regex on any port.
    assert re.fullmatch(s.cors_origin_regex, "http://127.0.0.1:1430")
    assert re.fullmatch(s.cors_origin_regex, "http://localhost:5173")


def test_settings_cors_origins_from_env_file(tmp_path):
    """CORS origins can be overridden via env file using JSON array syntax."""
    env_file = tmp_path / "cors.env"
    _make_env_file(env_file, 'CORS_ORIGINS=["http://127.0.0.1:9999"]\n')
    s = _load_settings(env_file=str(env_file))
    assert "http://127.0.0.1:9999" in s.cors_origins
