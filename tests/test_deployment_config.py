"""Operator configuration, secret redaction, and bounded model diagnostics."""

import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from dotenv import dotenv_values

from lucid.config import Settings
from lucid.deployment import configuration_errors, model_errors
from lucid.secrets import generate_encryption_key


def configured(**overrides):
    return Settings(_env_file=None, lucid_encryption_key=generate_encryption_key(), **overrides)


def test_example_inventory_matches_settings():
    example = Path(".env.example").read_text()
    # Include commented optional chat overrides in the inventory.
    example = example.replace("# CHAT_LLM_", "CHAT_LLM_")
    from io import StringIO

    names = {name.lower() for name in dotenv_values(stream=StringIO(example))}
    expected = {
        (field.validation_alias or name).lower() for name, field in Settings.model_fields.items()
    }
    assert names == expected


def test_example_works_after_key_provisioning(tmp_path, monkeypatch):
    from lucid.secrets import ensure_encryption_key

    env_file = tmp_path / ".env"
    env_file.write_text(Path(".env.example").read_text())
    monkeypatch.delenv("LUCID_ENCRYPTION_KEY", raising=False)
    ensure_encryption_key(env_file)
    settings = Settings(_env_file=env_file)
    assert configuration_errors(settings) == []
    assert settings.llm_provider_config.model == Settings(_env_file=None).llm_ollama_model


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"embedding_base_url": ""}, "EMBEDDING_BASE_URL"),
        ({"embedding_base_url": "http://invalid host/v1"}, "EMBEDDING_BASE_URL"),
        ({"embedding_api_key": ""}, "EMBEDDING_API_KEY"),
        ({"llm_ollama_api_key": ""}, "LLM_OLLAMA_API_KEY"),
        ({"embedding_base_url": "http://user:password@private/v1"}, "EMBEDDING_BASE_URL"),
        ({"llm_ollama_base_url": "http://private:bad/v1"}, "LLM_OLLAMA_BASE_URL"),
        ({"embedding_model": " "}, "EMBEDDING_MODEL"),
        ({"database_url": "bad-secret-url"}, "DATABASE_URL"),
        ({"embedding_dimensions": 0}, "EMBEDDING_DIMENSIONS"),
        ({"chunk_overlap": 1500}, "CHUNK_OVERLAP"),
        ({"slack_oauth_client_id": "client-only"}, "SLACK_OAUTH_CLIENT_SECRET"),
        ({"llm_provider": "openrouter"}, "LLM_OPENROUTER_API_KEY"),
        (
            {"llm_provider": "openrouter", "llm_openrouter_api_key": "fixture-key"},
            "LLM_OPENROUTER_MODEL",
        ),
        ({"cors_origin_regex": "["}, "CORS_ORIGIN_REGEX"),
    ],
)
def test_malformed_configuration_reports_field_without_values(overrides, field):
    errors = configuration_errors(configured(**overrides))
    assert any(field in error for error in errors)
    assert not any("bad-secret-url" in error or "user:password" in error for error in errors)


def test_optional_slack_and_private_endpoint_overrides():
    settings = configured(
        embedding_base_url="http://192.168.1.10:11434/v1",
        llm_ollama_base_url="http://model.internal:11434/v1",
    )
    assert configuration_errors(settings) == []


def test_sensitive_settings_are_not_in_repr():
    settings = configured(
        embedding_api_key="sensitive-embedding",
        slack_oauth_client_secret="sensitive-slack",
        LUCID_PLAID_SECRET="sensitive-plaid",
        LUCID_PLAID_CLIENT_ID="sensitive-client",
    )
    assert "sensitive" not in repr(settings)
    assert settings.lucid_encryption_key not in repr(settings)
    assert settings.database_url not in repr(settings)
    assert "sensitive" not in repr(settings.llm_provider_config)


def test_model_probe_missing_unreachable_and_no_response_leaks(monkeypatch):
    original_client = httpx.Client
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.host == "embedding.local":
            return httpx.Response(200, json={"data": []})
        raise httpx.ConnectError("do-not-print-token", request=request)

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    settings = configured(
        embedding_base_url="http://embedding.local/v1", llm_ollama_base_url="http://llm.local/v1"
    )
    errors = model_errors(settings, timeout=0.1)
    assert "model is missing" in errors[0]
    assert "endpoint unavailable" in errors[1]
    assert "do-not-print-token" not in str(errors)
    assert len(seen) == 2  # shared chat target is not probed twice
    assert all(request.method == "GET" and request.url.path == "/v1/models" for request in seen)


def test_model_probe_accepts_installed_ollama_latest_and_explicit_chat(monkeypatch):
    original_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original_client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    json={
                        "data": [
                            {"id": "nomic-embed-text:latest"},
                            {"id": "llama3.2:3b"},
                            {"id": "chat-fixture"},
                        ]
                    },
                )
            ),
            **kwargs,
        ),
    )
    assert model_errors(configured(chat_llm_model="chat-fixture")) == []


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("LUCID_ENCRYPTION_KEY", "do-not-print-key", "valid Fernet key"),
        ("LUCID_ENCRYPTION_KEY", "", "required"),
        ("EMBEDDING_DIMENSIONS", "do-not-print-input", "EMBEDDING_DIMENSIONS"),
        ("CORS_ORIGINS", "do-not-print-json", "JSON syntax"),
    ],
)
def test_check_command_fails_safely_for_invalid_config(tmp_path, name, value, message):
    env = dict(os.environ, LUCID_ENV_FILE=str(tmp_path / "absent.env"), PYTHONPATH="src")
    env["LUCID_ENCRYPTION_KEY"] = generate_encryption_key()
    env[name] = value
    result = subprocess.run(
        [sys.executable, "scripts/docker/check_config.py"], env=env, capture_output=True, text=True
    )
    assert result.returncode == 1
    assert message in result.stdout
    assert "do-not-print" not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_compose_bootstraps_without_operator_file_and_shares_config(tmp_path):
    import json
    import shutil

    if not shutil.which("docker"):
        pytest.skip("Docker Compose is not installed")
    missing = tmp_path / "missing.env"
    env = dict(os.environ, LUCID_ENV_FILE=str(missing), COMPOSE_DISABLE_ENV_FILE="1")
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    services = json.loads(result.stdout)["services"]
    assert "postgres" in services
    assert "LUCID_ENCRYPTION_KEY" not in services["api"]["environment"]
    key = generate_encryption_key()
    missing.write_text(
        f"LUCID_ENCRYPTION_KEY={key}\n"
        "EMBEDDING_BASE_URL=http://private-model:11434/v1\n"
        "LLM_OLLAMA_MODEL=fixture-model\n"
        "SLACK_OAUTH_CLIENT_ID=fixture-id\nSLACK_OAUTH_CLIENT_SECRET=fixture-secret\n"
        "LUCID_PLAID_CLIENT_ID=fixture-client\nLUCID_PLAID_SECRET=fixture-plaid\n"
    )
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    services = json.loads(result.stdout)["services"]
    for name in ("migrate", "api", "worker", "scheduled-ai", "interactive-chat"):
        config = services[name]["environment"]
        assert config["LUCID_ENCRYPTION_KEY"] == key
        assert config["EMBEDDING_BASE_URL"] == "http://private-model:11434/v1"
        assert config["LLM_OLLAMA_MODEL"] == "fixture-model"
        assert config["SLACK_OAUTH_CLIENT_SECRET"] == "fixture-secret"
        assert config["LUCID_PLAID_SECRET"] == "fixture-plaid"
    chat = services["interactive-chat"]
    assert chat["command"] == ["/app/.venv/bin/python", "-m", "lucid.workers.interactive_chat"]
    assert chat["restart"] == "unless-stopped"
    assert not chat.get("ports")
    assert "lucid-interactive-chat.heartbeat" in str(chat["healthcheck"]["test"])
    assert "LUCID_PLAID_SECRET" not in str(services["web"])
    assert "LUCID_ENCRYPTION_KEY" not in str(services["web"])
