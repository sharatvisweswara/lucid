"""Tests for the LUCID_ENV_FILE-based env-file selection in config.py.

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
    ``lucid.config.settings`` singleton.
    """
    from pydantic_settings import BaseSettings

    # None must disable dotenv loading, never fall back to the user's checkout.
    env = {
        "env_file": env_file,
        "env_file_encoding": "utf-8",
        "hide_input_in_errors": True,
    }

    class _TestSettings(BaseSettings):
        database_url: str = "postgresql+psycopg://lucid:lucid@localhost:19432/lucid"
        lucid_log_level: str = "INFO"
        embedding_model: str = "nomic-embed-text"
        llm_provider: str = "ollama"
        llm_ollama_base_url: str = "http://127.0.0.1:11434/v1"
        llm_ollama_api_key: str = "ollama"
        llm_ollama_model: str = "llama3.2:3b"
        llm_openrouter_base_url: str = "https://openrouter.ai/api/v1"
        llm_openrouter_api_key: str = ""
        llm_openrouter_model: str = "llama3.2:3b"
        chat_llm_base_url: str | None = None
        chat_llm_api_key: str | None = None
        chat_llm_model: str | None = None
        chat_llm_timeout: float = 300.0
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
        return _TestSettings(_env_file=env_file)
    finally:
        os.environ.clear()
        os.environ.update(os_env_backup)


def test_settings_default_database_url():
    """Without any env override the default connection string is used."""
    s = _load_settings(env_file=None)
    assert "19432" in s.database_url


def test_no_env_file_never_opens_checkout_dotenv(tmp_path, monkeypatch):
    """An existing private .env must not participate in a default-settings test."""
    (tmp_path / ".env").write_text("UNEXPECTED_PRIVATE_FIELD=synthetic-sentinel\n")
    monkeypatch.chdir(tmp_path)
    original_open = Path.open

    def guarded_open(path, *args, **kwargs):
        if path.name == ".env":
            raise AssertionError("The no-env-file helper tried to open checkout .env")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    assert _load_settings(env_file=None).lucid_log_level == "INFO"


def test_settings_error_rendering_omits_synthetic_input(tmp_path):
    import json

    import pytest
    from pydantic import ValidationError

    marker = "synthetic-private-input-sentinel"
    invalid = tmp_path / "invalid.env"
    invalid.write_text(f"UNEXPECTED_PRIVATE_FIELD={marker}\n")
    with pytest.raises(ValidationError) as error:
        _load_settings(env_file=str(invalid))
    assert marker not in str(error.value)
    safe_details = error.value.errors(include_input=False, include_context=False)
    assert marker not in json.dumps(safe_details)

    from lucid.config import Settings

    with pytest.raises(ValidationError) as production_error:
        Settings(_env_file=None, embedding_dimensions=marker)
    assert marker not in str(production_error.value)
    safe_details = production_error.value.errors(include_input=False, include_context=False)
    assert marker not in json.dumps(safe_details)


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


def test_settings_provider_selection_from_env_file(tmp_path):
    """The configured provider selects the matching provider-specific model settings."""
    env_file = tmp_path / "provider.env"
    _make_env_file(
        env_file,
        "LLM_PROVIDER=openrouter\n"
        "LLM_OPENROUTER_API_KEY=test-key\n"
        "LLM_OPENROUTER_MODEL=llama3.2:3b\n",
    )
    s = _load_settings(env_file=str(env_file))
    assert s.llm_provider == "openrouter"
    assert s.llm_openrouter_api_key == "test-key"
    assert s.llm_openrouter_model == "llama3.2:3b"


def test_settings_provider_config_builds_selected_provider(tmp_path):
    """The concrete provider definition carries base URL, key, and model together."""
    from lucid.config import Settings

    env_file = tmp_path / "provider-object.env"
    _make_env_file(
        env_file,
        "LLM_PROVIDER=openrouter\n"
        "LLM_OPENROUTER_API_KEY=test-key\n"
        "LLM_OPENROUTER_MODEL=llama3.2:3b\n",
    )

    s = Settings(_env_file=str(env_file))
    provider = s.llm_provider_config

    assert provider.name == "openrouter"
    assert provider.kind == "openrouter"
    assert provider.api_key == "test-key"
    assert provider.model == "llama3.2:3b"


def test_chat_provider_config_falls_back_to_shared_llm_settings(tmp_path):
    """Chat keeps the existing provider config when no chat override is set."""
    from lucid.config import Settings

    env_file = tmp_path / "chat-fallback.env"
    _make_env_file(
        env_file,
        "LLM_PROVIDER=ollama\n"
        "LLM_OLLAMA_BASE_URL=http://127.0.0.1:11434/v1\n"
        "LLM_OLLAMA_API_KEY=ollama\n"
        "LLM_OLLAMA_MODEL=qwen3.5:4b\n",
    )

    s = Settings(_env_file=str(env_file))
    provider = s.llm_provider_config
    chat_provider = s.chat_llm_provider_config

    assert chat_provider.name == provider.name
    assert chat_provider.kind == provider.kind
    assert chat_provider.base_url == provider.base_url
    assert chat_provider.api_key == provider.api_key
    assert chat_provider.model == provider.model
    assert chat_provider.timeout_seconds == 300.0


def test_chat_provider_config_overrides_do_not_change_shared_llm_settings(tmp_path):
    """Chat overrides apply only to chat, not the shared ask/search provider config."""
    from lucid.config import Settings

    env_file = tmp_path / "chat-override.env"
    _make_env_file(
        env_file,
        "LLM_PROVIDER=ollama\n"
        "LLM_OLLAMA_BASE_URL=http://shared.local/v1\n"
        "LLM_OLLAMA_API_KEY=shared-key\n"
        "LLM_OLLAMA_MODEL=shared-model\n"
        "CHAT_LLM_BASE_URL=http://chat.local/v1\n"
        "CHAT_LLM_API_KEY=chat-key\n"
        "CHAT_LLM_MODEL=chat-model\n"
        "CHAT_LLM_TIMEOUT=45\n",
    )

    s = Settings(_env_file=str(env_file))

    assert s.llm_provider_config.base_url == "http://shared.local/v1"
    assert s.llm_provider_config.api_key == "shared-key"
    assert s.llm_provider_config.model == "shared-model"
    assert s.chat_llm_provider_config.base_url == "http://chat.local/v1"
    assert s.chat_llm_provider_config.api_key == "chat-key"
    assert s.chat_llm_provider_config.model == "chat-model"
    assert s.chat_llm_provider_config.timeout_seconds == 45.0
