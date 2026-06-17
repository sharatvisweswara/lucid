"""Local config for CLI backend endpoint selection."""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path


def resolve_cli_config_dir() -> Path:
    """Return the per-user config directory for the Hermione CLI."""
    system = platform.system()
    if system == "Darwin":
        base = Path.home() / "Library" / "Application Support" / "Hermione"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME", "")
        base = Path(xdg) / "hermione" if xdg else Path.home() / ".config" / "hermione"
    base.mkdir(parents=True, exist_ok=True)
    return base


def resolve_cli_config_path() -> Path:
    """Return the config file path storing the selected backend origin."""
    return resolve_cli_config_dir() / "client.json"


def normalise_backend_origin(value: str) -> str:
    """Return a canonical backend origin without a trailing slash or `/api` suffix."""
    origin = value.strip().rstrip("/")
    if origin.endswith("/api"):
        origin = origin[:-4]
    return origin.rstrip("/")


def load_backend_origin() -> str | None:
    """Return the saved backend origin, if one is configured."""
    path = resolve_cli_config_path()
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    origin = payload.get("backend_origin")
    return normalise_backend_origin(origin) if isinstance(origin, str) and origin.strip() else None


def save_backend_origin(origin: str) -> Path:
    """Persist a backend origin and return the config file path."""
    path = resolve_cli_config_path()
    payload = {"backend_origin": normalise_backend_origin(origin)}
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def clear_backend_origin() -> Path:
    """Delete any saved backend origin and return the config file path."""
    path = resolve_cli_config_path()
    path.unlink(missing_ok=True)
    return path
