"""Tests for the create_app() factory in hermione.api.app.

Covers the CORS-origins-from-config path and the optional static-file mount.
These tests do NOT require a live database — they exercise only the application
factory logic.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch


def _has_cors_middleware(app) -> bool:
    from starlette.middleware.cors import CORSMiddleware

    return any(m.cls is CORSMiddleware for m in app.user_middleware)


def _cors_origins(app) -> list[str]:
    from starlette.middleware.cors import CORSMiddleware

    for m in app.user_middleware:
        if m.cls is CORSMiddleware:
            return m.kwargs.get("allow_origins", [])
    return []


def _has_static_mount(app, name: str = "static") -> bool:
    """Return True if any mount with the given name exists in the route table."""
    return any(getattr(route, "name", None) == name for route in app.routes)


# ---------------------------------------------------------------------------
# CORS origins from config
# ---------------------------------------------------------------------------


def test_cors_origins_default_when_no_web_dist():
    """Without web/dist present the default Vite origins are used for CORS."""
    with patch("hermione.api.app._WEB_DIST", new=Path("/nonexistent/dist")):
        from hermione.api.app import create_app

        application = create_app()

    assert _has_cors_middleware(application)
    origins = _cors_origins(application)
    assert "http://localhost:5173" in origins
    assert "http://127.0.0.1:5173" in origins


def test_cors_origins_from_settings(monkeypatch):
    """Custom CORS origins from settings are forwarded to the middleware."""
    monkeypatch.setattr(
        "hermione.config.settings.cors_origins",
        ["http://127.0.0.1:9999"],
    )
    with patch("hermione.api.app._WEB_DIST", new=Path("/nonexistent/dist")):
        from hermione.api.app import create_app

        application = create_app()

    origins = _cors_origins(application)
    assert "http://127.0.0.1:9999" in origins


# ---------------------------------------------------------------------------
# Static-file mount toggle
# ---------------------------------------------------------------------------


def test_no_static_mount_when_web_dist_absent():
    """Static files are NOT mounted when web/dist doesn't exist."""
    with patch("hermione.api.app._WEB_DIST", new=Path("/nonexistent/dist")):
        from hermione.api.app import create_app

        application = create_app()

    assert not _has_static_mount(application)


def test_static_mount_when_web_dist_present(tmp_path):
    """Static files ARE mounted at / when web/dist is a real directory."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")

    with patch("hermione.api.app._WEB_DIST", new=dist):
        from hermione.api.app import create_app

        application = create_app()

    assert _has_static_mount(application)


def test_no_cors_middleware_when_web_dist_present(tmp_path):
    """CORS middleware is omitted in packaged (same-origin) mode."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")

    with patch("hermione.api.app._WEB_DIST", new=dist):
        from hermione.api.app import create_app

        application = create_app()

    assert not _has_cors_middleware(application)
