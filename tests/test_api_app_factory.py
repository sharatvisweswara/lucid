"""Tests for the split-mode create_app() factory in hermione.api.app."""

from __future__ import annotations


def _has_cors_middleware(app) -> bool:
    from starlette.middleware.cors import CORSMiddleware

    return any(m.cls is CORSMiddleware for m in app.user_middleware)


def _cors_origins(app) -> list[str]:
    from starlette.middleware.cors import CORSMiddleware

    for m in app.user_middleware:
        if m.cls is CORSMiddleware:
            return m.kwargs.get("allow_origins", [])
    return []


def _cors_origin_regex(app) -> str | None:
    from starlette.middleware.cors import CORSMiddleware

    for m in app.user_middleware:
        if m.cls is CORSMiddleware:
            return m.kwargs.get("allow_origin_regex")
    return None


def _has_static_mount(app, name: str = "static") -> bool:
    return any(getattr(route, "name", None) == name for route in app.routes)


def test_split_mode_uses_default_cors_origins():
    import re

    from hermione.api.app import create_app

    application = create_app()

    assert _has_cors_middleware(application)
    origins = _cors_origins(application)
    assert "http://tauri.localhost" in origins  # Windows/Android Tauri origin
    assert "tauri://localhost" in origins  # macOS/Linux/iOS Tauri origin

    # localhost dev origins (Vite, Tauri dev server) are covered by the regex
    # on any port rather than enumerated.
    regex = _cors_origin_regex(application)
    assert regex is not None
    assert re.fullmatch(regex, "http://127.0.0.1:1430")  # Tauri dev server
    assert re.fullmatch(regex, "http://localhost:5173")  # Vite dev server


def test_cors_origins_from_settings(monkeypatch):
    monkeypatch.setattr(
        "hermione.config.settings.cors_origins",
        ["http://127.0.0.1:9999"],
    )

    from hermione.api.app import create_app

    application = create_app()

    assert _cors_origins(application) == ["http://127.0.0.1:9999"]


def test_split_mode_does_not_mount_static_files():
    from hermione.api.app import create_app

    application = create_app()

    assert not _has_static_mount(application)
