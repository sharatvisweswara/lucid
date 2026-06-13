"""Per-instance launcher helpers for ``hermione up`` / ``hermione reset``.

This module contains pure-ish functions that allocate resources, resolve paths,
and build configuration for a named Hermione instance.  Keeping them separate
from the Typer command definitions makes them unit-testable without spawning
Docker or Ollama.

Instance isolation guarantee
-----------------------------
Each instance receives a unique ``COMPOSE_PROJECT_NAME`` (``hermione-<name>``).
Docker Compose names all resources — containers, networks, and named volumes —
with that prefix, so ``docker compose down -v`` against one project can never
touch another project's volume.
"""

from __future__ import annotations

import os
import platform
import socket
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

import httpx

PUBLIC_LOOPBACK_HOST = "localhost"

# ---------------------------------------------------------------------------
# Data-root resolution
# ---------------------------------------------------------------------------


def resolve_data_root(instance: str) -> Path:
    """Return the OS app-data directory for a named instance, creating it if absent.

    - macOS: ``~/Library/Application Support/Hermione/<instance>/``
    - Linux: ``$XDG_DATA_HOME/hermione/<instance>/`` (falls back to
      ``~/.local/share/hermione/<instance>/``)

    Args:
        instance: The instance name (e.g. ``"default"``, ``"dev"``, ``"prod"``).

    Returns:
        An existing :class:`~pathlib.Path` pointing at the instance data root.
    """
    system = platform.system()
    if system == "Darwin":
        base = Path.home() / "Library" / "Application Support" / "Hermione"
    else:
        xdg = os.environ.get("XDG_DATA_HOME", "")
        base = Path(xdg) / "hermione" if xdg else Path.home() / ".local" / "share" / "hermione"

    root = base / instance
    root.mkdir(parents=True, exist_ok=True)
    return root


# ---------------------------------------------------------------------------
# Free-port allocation
# ---------------------------------------------------------------------------


def allocate_free_port() -> int:
    """Bind a socket to ``127.0.0.1:0``, read the OS-assigned port, then close it.

    There is a small TOCTOU window between releasing the socket and the child
    process binding that port, but this is acceptable on a developer machine.

    Returns:
        An available TCP port on the loopback interface.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------
# Compose helpers
# ---------------------------------------------------------------------------


def compose_project_name(instance: str) -> str:
    """Return the Docker Compose project name for a named instance.

    Args:
        instance: The instance name.

    Returns:
        A string like ``"hermione-dev"``.
    """
    return f"hermione-{instance}"


def public_loopback_url(port: int, scheme: str = "http") -> str:
    """Return a user-facing loopback URL that works in browsers."""
    return f"{scheme}://{PUBLIC_LOOPBACK_HOST}:{port}"


def compose_env(instance: str, db_port: int) -> dict[str, str]:
    """Build the environment dict used when invoking ``docker compose``.

    Args:
        instance: The instance name.
        db_port: The host port allocated for Postgres.

    Returns:
        A dict suitable for passing to ``subprocess.run(env=...)``.  It inherits
        the current process environment and adds the Compose-specific keys.
    """
    env = os.environ.copy()
    env["COMPOSE_PROJECT_NAME"] = compose_project_name(instance)
    env["HERMIONE_DB_PORT"] = str(db_port)
    return env


# ---------------------------------------------------------------------------
# Postgres readiness probe
# ---------------------------------------------------------------------------


def wait_for_postgres(db_url: str, timeout: float = 30.0, interval: float = 1.0) -> None:
    """Block until Postgres is ready to accept queries on the target database.

    Uses a real psycopg connection attempt rather than a raw TCP probe so that
    the function only returns once the database exists and can serve queries.
    This avoids a race condition on fresh containers where the TCP port is
    open while ``initdb`` is still running and the target database has not
    yet been created.

    Args:
        db_url: A SQLAlchemy-style ``postgresql+psycopg://`` connection string.
        timeout: Maximum seconds to wait before raising ``TimeoutError``.
        interval: Seconds between probe attempts.

    Raises:
        TimeoutError: If Postgres does not become ready within *timeout*.
    """
    import psycopg

    # Strip the SQLAlchemy driver prefix so psycopg can parse the URL.
    raw_url = db_url.replace("postgresql+psycopg://", "postgresql://", 1)

    deadline = time.monotonic() + timeout
    while True:
        try:
            with psycopg.connect(raw_url, connect_timeout=2):
                return
        except Exception:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Postgres at {raw_url!r} did not become ready within {timeout}s"
                ) from None
            time.sleep(interval)


# ---------------------------------------------------------------------------
# Ollama preflight
# ---------------------------------------------------------------------------


class OllamaPreflightResult(NamedTuple):
    """Result of the Ollama readiness check."""

    ok: bool
    message: str


def check_ollama(
    embedding_model: str = "nomic-embed-text",
    llm_model: str = "qwen3.5:4b",
    base_url: str = "http://127.0.0.1:11434",
) -> OllamaPreflightResult:
    """Check that Ollama is running and both required models are available.

    Makes a single GET request to ``/api/tags`` on the Ollama daemon.  If
    Ollama is not reachable, returns a result with install instructions.  If
    one or more models are absent, returns instructions to pull them.

    Args:
        embedding_model: Name of the embedding model (default ``nomic-embed-text``).
        llm_model: Name of the LLM model (default ``qwen3.5:4b``).
        base_url: Base URL of the Ollama daemon.

    Returns:
        An :class:`OllamaPreflightResult` with ``ok=True`` when everything is
        present, or ``ok=False`` with a human-readable ``message``.
    """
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
        # Ollama may omit the ":latest" tag suffix; normalise before comparing.
        normalised = model if ":" in model else f"{model}:latest"
        if model not in available and normalised not in available:
            missing.append(model)

    if missing:
        lines = [f"Missing model: {m}\nPull it with: ollama pull {m}" for m in missing]
        return OllamaPreflightResult(ok=False, message="\n".join(lines))

    return OllamaPreflightResult(ok=True, message="")


# ---------------------------------------------------------------------------
# Instance env-file builder
# ---------------------------------------------------------------------------


def build_instance_env(
    *,
    db_port: int,
    api_port: int,
    instance: str,
) -> dict[str, str]:
    """Build the key/value pairs for the per-instance ``.env`` file.

    Args:
        db_port: The host port allocated for Postgres.
        api_port: The port the API server will bind to.
        instance: The instance name (used only in the generated comment).

    Returns:
        A dict of env-var names to string values.
    """
    db_url = f"postgresql+psycopg://hermione:hermione@127.0.0.1:{db_port}/hermione"
    return {
        "DATABASE_URL": db_url,
        "HERMIONE_API_PORT": str(api_port),
        # pydantic-settings parses list[str] fields as JSON, so this must be a
        # JSON array, not a comma-separated string, or Settings() will fail to
        # load when the API subprocess reads this env file.
        "CORS_ORIGINS": '["http://127.0.0.1:5173","http://localhost:5173"]',
        "VITE_API_PROXY_TARGET": f"http://127.0.0.1:{api_port}",
    }


def write_instance_env(data_root: Path, env_vars: dict[str, str]) -> Path:
    """Write env vars to ``<data_root>/.env`` in KEY=VALUE format.

    Args:
        data_root: The instance data directory (created if absent).
        env_vars: Mapping of variable names to values.

    Returns:
        The path of the written file.
    """
    env_path = data_root / ".env"
    lines = [f"{k}={v}\n" for k, v in env_vars.items()]
    env_path.write_text("".join(lines), encoding="utf-8")
    return env_path


# ---------------------------------------------------------------------------
# Subprocess helpers
# ---------------------------------------------------------------------------


def run_compose(args: list[str], instance: str, db_port: int, cwd: Path | None = None) -> None:
    """Run ``docker compose <args>`` with the correct project name and port env.

    Args:
        args: Arguments to pass after ``docker compose`` (e.g. ``["up", "-d"]``).
        instance: The instance name.
        db_port: The host-side Postgres port.
        cwd: Working directory for the subprocess.  Defaults to the current dir.
    """
    env = compose_env(instance, db_port)
    subprocess.run(["docker", "compose", *args], env=env, cwd=cwd, check=True)


def wait_for_port(
    port: int, host: str = "127.0.0.1", timeout: float = 30.0, interval: float = 0.5
) -> None:
    """Block until a TCP port accepts a connection.

    Args:
        port: The TCP port to probe.
        host: The host to connect to.
        timeout: Maximum seconds to wait before raising ``TimeoutError``.
        interval: Seconds between probe attempts.

    Raises:
        TimeoutError: If the port does not accept connections within *timeout*.
    """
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
    """Install the web UI's npm dependencies if ``node_modules`` is absent.

    Args:
        web_dir: Path to the ``web/`` directory.

    Returns:
        True if ``npm install`` was run, False if dependencies already existed.

    Raises:
        FileNotFoundError: If *web_dir* does not exist.
    """
    if not web_dir.is_dir():
        raise FileNotFoundError(f"web directory not found: {web_dir}")
    if (web_dir / "node_modules").is_dir():
        return False
    subprocess.run(["npm", "install"], cwd=web_dir, check=True)
    return True


def ensure_procrastinate_schema(db_url: str) -> bool:
    """Apply procrastinate's table schema to the instance DB if it's not present.

    Hermione's Alembic migrations don't manage procrastinate's tables, so the
    launcher creates them once per instance after running migrations. The check
    on ``procrastinate_jobs`` keeps this idempotent across repeated
    ``hermione up`` runs. A throwaway app pointed at *db_url* is used because the
    module-level worker app binds to the default DATABASE_URL at import time,
    not this instance's dynamically allocated port.

    Args:
        db_url: A ``postgresql+psycopg://`` connection string for the instance.

    Returns:
        True if the schema was applied, False if it already existed.
    """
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
    """Build the uvicorn command for serving the instance API.

    Args:
        api_port: The port uvicorn should bind on the loopback interface.
        reload: When True, watch ``src/hermione`` and restart on source changes.

    Returns:
        The argv list to pass to :class:`subprocess.Popen`.
    """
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
    """Build the command for running the background worker.

    Args:
        reload: When True, wrap the worker in ``watchfiles`` so it restarts when
            Python sources under ``src/hermione`` change. ``watchfiles`` ships
            with ``uvicorn[standard]``.

    Returns:
        The argv list to pass to :class:`subprocess.Popen`.
    """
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
    """Run ``uv run alembic upgrade head`` with the given DATABASE_URL.

    Args:
        db_url: The full SQLAlchemy connection string for this instance.
        env_file: The per-instance env file path.
        cwd: Working directory (should be the project root containing
             ``alembic.ini``).
    """
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["HERMIONE_ENV_FILE"] = str(env_file)
    subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"],
        env=env,
        cwd=cwd,
        check=True,
    )
