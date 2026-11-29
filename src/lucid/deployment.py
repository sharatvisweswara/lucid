"""Operator configuration validation; network probes are explicitly opt-in."""

from __future__ import annotations

import argparse
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from lucid.config import Settings


def _valid_endpoint(value: str) -> bool:
    try:
        url = urlsplit(value)
        _ = url.port
        return bool(
            url.scheme in {"http", "https"}
            and url.hostname
            and not any(char.isspace() for char in value)
            and not url.username
            and not url.password
            and not url.query
            and not url.fragment
        )
    except ValueError:
        return False


def configuration_errors(settings: Settings) -> list[str]:
    """Return actionable errors containing field names, never configured values."""
    from sqlalchemy.engine import make_url

    from lucid.secrets import validate_encryption_key

    errors = []
    try:
        url = make_url(settings.database_url)
        if url.drivername != "postgresql+psycopg" or not url.host or not url.database:
            raise ValueError
    except Exception:
        errors.append("DATABASE_URL must be a postgresql+psycopg URL with host and database.")
    if not settings.lucid_encryption_key:
        errors.append("LUCID_ENCRYPTION_KEY is required; run scripts/docker/setup.sh once.")
    else:
        try:
            validate_encryption_key(settings.lucid_encryption_key)
        except RuntimeError as exc:
            errors.append(str(exc))

    for name in ("ollama", "openai", "openrouter"):
        try:
            settings.provider_config(name)
        except ValueError:
            prefix = f"LLM_{name.upper()}"
            return errors + [f"Check {prefix}_BASE_URL and {prefix}_API_KEY binding."]
    try:
        _ = settings.chat_llm_provider_config
    except ValueError:
        return errors + ["Check CHAT_LLM_BASE_URL and CHAT_LLM_API_KEY binding."]
    try:
        settings.check_endpoint_key(settings.embedding_base_url, settings.embedding_api_key)
    except ValueError:
        return errors + ["Check EMBEDDING_BASE_URL and EMBEDDING_API_KEY binding."]
    endpoints = {
        "EMBEDDING_BASE_URL": settings.embedding_base_url,
        f"LLM_{settings.llm_provider.upper()}_BASE_URL": settings.llm_provider_config.base_url,
    }
    if settings.chat_llm_base_url is not None:
        endpoints["CHAT_LLM_BASE_URL"] = settings.chat_llm_base_url
    if settings.slack_oauth_client_id or settings.slack_oauth_client_secret:
        if not (settings.slack_oauth_client_id and settings.slack_oauth_client_secret):
            errors.append(
                "Slack OAuth requires both SLACK_OAUTH_CLIENT_ID and SLACK_OAUTH_CLIENT_SECRET."
            )
        endpoints["SLACK_OAUTH_REDIRECT_URI"] = settings.slack_oauth_redirect_uri
    for name, value in endpoints.items():
        if not _valid_endpoint(value):
            errors.append(
                f"{name} must be an HTTP(S) URL without credentials, query, or fragment."
            )
    for name, value in (
        ("EMBEDDING_MODEL", settings.embedding_model),
        (f"LLM_{settings.llm_provider.upper()}_MODEL", settings.llm_provider_config.model),
        ("CHAT_LLM_MODEL", settings.chat_llm_provider_config.model),
    ):
        if not value.strip():
            errors.append(f"{name} must name an installed model.")
    for name, value in (
        ("EMBEDDING_API_KEY", settings.embedding_api_key),
        (f"LLM_{settings.llm_provider.upper()}_API_KEY", settings.llm_provider_config.api_key),
        ("CHAT_LLM_API_KEY", settings.chat_llm_provider_config.api_key),
    ):
        if not value.strip():
            errors.append(f"{name} is required for the selected model endpoint.")
    if settings.embedding_dimensions <= 0:
        errors.append("EMBEDDING_DIMENSIONS must be positive and match the embedding model.")
    if not 0 <= settings.chunk_overlap < settings.chunk_size:
        errors.append("CHUNK_OVERLAP must be nonnegative and less than CHUNK_SIZE.")
    try:
        re.compile(settings.cors_origin_regex)
    except re.error:
        errors.append("CORS_ORIGIN_REGEX must be a valid regular expression.")
    return errors


def model_errors(settings: Settings, *, timeout: float = 5.0) -> list[str]:
    """Check explicitly selected models using bounded OpenAI-compatible GET /models.

    Never download a model, call generation, or fall back to a different provider.
    Do not include response bodies or exception strings (which may contain tokens).
    """
    import httpx

    try:
        settings.check_endpoint_key(settings.embedding_base_url, settings.embedding_api_key)
        _ = settings.chat_llm_provider_config
        _ = settings.llm_provider_config
    except ValueError:
        return ["Model endpoint credentials do not match the configured destination."]
    errors = []
    targets = [
        (
            "EMBEDDING",
            settings.embedding_base_url,
            settings.embedding_api_key,
            settings.embedding_model,
        ),
        (
            "LLM",
            settings.llm_provider_config.base_url,
            settings.llm_provider_config.api_key,
            settings.llm_provider_config.model,
        ),
        (
            "CHAT_LLM",
            settings.chat_llm_provider_config.base_url,
            settings.chat_llm_provider_config.api_key,
            settings.chat_llm_provider_config.model,
        ),
    ]
    checked = set()
    with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        for label, base_url, api_key, model in targets:
            identity = (base_url, api_key, model)
            if identity in checked:
                continue
            checked.add(identity)
            try:
                response = client.get(
                    f"{base_url.rstrip('/')}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                response.raise_for_status()
                models = {item["id"] for item in response.json()["data"]}
                # Ollama advertises an implicit :latest tag in its model list.
                if model not in models and f"{model}:latest" not in models:
                    errors.append(
                        f"{label} model is missing; install the configured model on that server "
                        "or correct the model name. No download or fallback was attempted."
                    )
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                errors.append(
                    f"{label} model endpoint unavailable or invalid; check BASE_URL, server, "
                    "network access, and API key (GET /models must succeed)."
                )
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models", action="store_true", help="Probe configured GET /models endpoints"
    )
    args = parser.parse_args()
    # Import under the error boundary: settings may fail to parse before startup.
    from pydantic import ValidationError
    from pydantic_settings import SettingsError

    try:
        from lucid.config import settings

        errors = configuration_errors(settings)
    except ValidationError as exc:
        errors = [
            "WORKER_STALE_SECONDS must be at least 3x WORKER_HEARTBEAT_SECONDS."
            if error["type"] == "heartbeat_window"
            else f"{'.'.join(str(part).upper() for part in error['loc'])}: invalid configuration."
            for error in exc.errors()
        ]
    except SettingsError:
        errors = [
            "Invalid environment value; check field types and JSON syntax (e.g. CORS_ORIGINS)."
        ]
    if not errors and args.models:
        errors = model_errors(settings)
    for error in errors:
        print(f"Configuration error: {error}")
    if errors:
        raise SystemExit(1)
    print(
        "Backend configuration valid." + (" Configured models available." if args.models else "")
    )


if __name__ == "__main__":
    main()
