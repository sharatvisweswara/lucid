"""Per-instance launcher helpers for ``hermione up`` / ``hermione reset``.

This module keeps the instance runtime boundary small: Hermione owns one
embedded Postgres data directory per named instance, derives a normal
``DATABASE_URL`` from it, and runs the existing migrations and child processes
against that URL.
"""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import time
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import httpx

PUBLIC_LOOPBACK_HOST = "localhost"

if TYPE_CHECKING:
    from pgembed.postgres_server import PostgresServer


def resolve_data_root(instance: str) -> Path:
    """Return the OS app-data directory for a named instance, creating it if absent."""
    system = platform.system()
    if system == "Darwin":
        base = Path.home() / "Library" / "Application Support" / "Hermione"
    else:
        xdg = os.environ.get("XDG_DATA_HOME", "")
        base = Path(xdg) / "hermione" if xdg else Path.home() / ".local" / "share" / "hermione"

    root = base / instance
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_pgdata(data_root: Path) -> Path:
    """Return the embedded Postgres data directory for an instance.

    The instance env and metadata live under the app-data root, but pgembed's
    startup path on macOS breaks when the socket directory contains spaces. Keep
    PGDATA in a cache-root path without spaces and leave the rest of the
    instance state where users expect it.
    """
    instance = data_root.name
    system = platform.system()
    if system == "Darwin":
        base = Path.home() / "Library" / "Caches" / "Hermione"
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME", "")
        base = Path(xdg_cache) / "hermione" if xdg_cache else Path.home() / ".cache" / "hermione"

    root = base / instance
    root.mkdir(parents=True, exist_ok=True)
    return root / "pgdata"


def allocate_free_port() -> int:
    """Bind a socket to ``127.0.0.1:0``, read the OS-assigned port, then close it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def public_loopback_url(port: int, scheme: str = "http") -> str:
    """Return a user-facing loopback URL that works in browsers."""
    return f"{scheme}://{PUBLIC_LOOPBACK_HOST}:{port}"


def build_database_url(server: PostgresServer, database: str = "hermione") -> str:
    """Return a SQLAlchemy psycopg URL for the embedded server."""
    raw_url = server.get_uri(database)
    return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)


def start_postgres(pgdata: Path, *, cleanup_mode: str | None = "stop") -> PostgresServer:
    """Start or attach to an embedded Postgres server rooted at *pgdata*."""
    import pgembed

    return pgembed.get_server(pgdata, cleanup_mode=cleanup_mode)


def ensure_database(server: PostgresServer, database: str = "hermione") -> None:
    """Create *database* if it does not already exist."""
    import psycopg
    from psycopg import sql

    admin_url = server.get_uri("postgres")
    with psycopg.connect(admin_url, autocommit=True) as conn:
        existing = conn.execute(
            "select 1 from pg_database where datname = %s",
            (database,),
        ).fetchone()
        if existing is None:
            conn.execute(sql.SQL("create database {}").format(sql.Identifier(database)))


def stop_postgres(server: PostgresServer | None) -> None:
    """Stop the embedded server if a handle was created."""
    if server is None:
        return
    server.cleanup()


def delete_pgdata(pgdata: Path) -> bool:
    """Delete an instance's embedded Postgres data directory.

    Returns True when a data directory existed, False otherwise.
    """
    if not pgdata.exists():
        return False

    try:
        server = start_postgres(pgdata, cleanup_mode="delete")
        server.cleanup()
    except Exception:
        pass

    if pgdata.exists():
        try:
            from pgembed.utils import PostmasterInfo

            info = PostmasterInfo.read_from_pgdata(pgdata)
        except Exception:
            info = None

        if info is not None and info.is_running():
            info.process.terminate()
            with suppress(Exception):
                info.process.wait(timeout=2)
            if info.process.is_running():
                info.process.kill()

        shutil.rmtree(pgdata, ignore_errors=True)

    return True


class OllamaPreflightResult(NamedTuple):
    """Result of the Ollama readiness check."""

    ok: bool
    message: str


def check_ollama(
    embedding_model: str = "nomic-embed-text",
    llm_model: str = "qwen3.5:4b",
    base_url: str = "http://127.0.0.1:11434",
) -> OllamaPreflightResult:
    """Check that Ollama is running and both required models are available."""
    try:
        resp = httpx.get(f"{base_url}/api/tags", timeout=5.0)
    except (httpx.ConnectError, httpx.TimeoutException):
        return OllamaPreflightResult(
            ok=False,
            message=("Ollama is not running. Install: https://ollama.com\nThen run: ollama serve"),
        )
    except httpx.HTTPError as exc:
        return OllamaPreflightResult(ok=False, message=f"Ollama responded with an error: {exc}")

    if resp.status_code != 200:
        return OllamaPreflightResult(
            ok=False, message=f"Ollama /api/tags returned HTTP {resp.status_code}"
        )

    try:
        data = resp.json()
        available = {m["name"] for m in data.get("models", [])}
    except Exception:
        return OllamaPreflightResult(ok=False, message="Could not parse Ollama /api/tags response")

    missing = []
    for model in (embedding_model, llm_model):
        normalised = model if ":" in model else f"{model}:latest"
        if model not in available and normalised not in available:
            missing.append(model)

    if missing:
        lines = [f"Missing model: {m}\nPull it with: ollama pull {m}" for m in missing]
        return OllamaPreflightResult(ok=False, message="\n".join(lines))

    return OllamaPreflightResult(ok=True, message="")


def build_instance_env(*, db_url: str, api_port: int) -> dict[str, str]:
    """Build the key/value pairs for the per-instance ``.env`` file."""
    return {
        "DATABASE_URL": db_url,
        "HERMIONE_API_PORT": str(api_port),
        "CORS_ORIGINS": '["http://127.0.0.1:5173","http://localhost:5173"]',
        "VITE_API_PROXY_TARGET": f"http://127.0.0.1:{api_port}",
    }


def write_instance_env(data_root: Path, env_vars: dict[str, str]) -> Path:
    """Write env vars to ``<data_root>/.env`` in KEY=VALUE format."""
    env_path = data_root / ".env"
    lines = [f"{k}={v}\n" for k, v in env_vars.items()]
    env_path.write_text("".join(lines), encoding="utf-8")
    return env_path


def wait_for_port(
    port: int, host: str = "127.0.0.1", timeout: float = 30.0, interval: float = 0.5
) -> None:
    """Block until a TCP port accepts a connection."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return
        except OSError:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"{host}:{port} did not become ready within {timeout}s"
                ) from None
            time.sleep(interval)


def ensure_web_deps(web_dir: Path) -> bool:
    """Install the web UI's npm dependencies if ``node_modules`` is absent."""
    if not web_dir.is_dir():
        raise FileNotFoundError(f"web directory not found: {web_dir}")
    if (web_dir / "node_modules").is_dir():
        return False
    subprocess.run(["npm", "install"], cwd=web_dir, check=True)
    return True


def ensure_procrastinate_schema(db_url: str) -> bool:
    """Apply procrastinate's table schema to the instance DB if it's not present."""
    import asyncio

    import psycopg

    raw = db_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(raw) as conn:
        existing = conn.execute("select to_regclass('procrastinate_jobs')").fetchone()[0]
    if existing is not None:
        return False

    async def _apply() -> None:
        import procrastinate

        app = procrastinate.App(connector=procrastinate.PsycopgConnector(conninfo=raw))
        async with app.open_async():
            await app.schema_manager.apply_schema_async()

    asyncio.run(_apply())
    return True


def build_api_command(api_port: int, *, reload: bool = False) -> list[str]:
    """Build the uvicorn command for serving the instance API."""
    cmd = [
        "uv",
        "run",
        "uvicorn",
        "hermione.api.app:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(api_port),
    ]
    if reload:
        cmd += ["--reload", "--reload-dir", "src/hermione"]
    return cmd


def build_worker_command(*, reload: bool = False) -> list[str]:
    """Build the command for running the background worker."""
    if reload:
        return [
            "uv",
            "run",
            "watchfiles",
            "--filter",
            "python",
            "--target-type",
            "command",
            "hermione worker run",
            "src/hermione",
        ]
    return ["uv", "run", "hermione", "worker", "run"]


def run_migrations(db_url: str, env_file: Path, cwd: Path | None = None) -> None:
    """Run ``uv run alembic upgrade head`` with the given DATABASE_URL."""
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["HERMIONE_ENV_FILE"] = str(env_file)
    subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"],
        env=env,
        cwd=cwd,
        check=True,
    )
