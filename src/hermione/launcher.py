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
    llm_model: str = "llama3.2:3b",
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


def build_instance_env(*, db_url: str, api_port: int, desktop: bool = False) -> dict[str, str]:
    """Build the key/value pairs for the per-instance ``.env`` file."""
    cors_origins = ["http://127.0.0.1:5173", "http://localhost:5173"]
    if desktop:
        cors_origins.append("http://tauri.localhost")
    return {
        "DATABASE_URL": db_url,
        "HERMIONE_API_PORT": str(api_port),
        "CORS_ORIGINS": "[" + ",".join(f'"{origin}"' for origin in cors_origins) + "]",
        "VITE_API_PROXY_TARGET": f"http://127.0.0.1:{api_port}",
    }


def write_instance_env(data_root: Path, env_vars: dict[str, str]) -> Path:
    """Write env vars to ``<data_root>/.env`` in KEY=VALUE format."""
    env_path = data_root / ".env"
    lines = [f"{k}={v}\n" for k, v in env_vars.items()]
    env_path.write_text("".join(lines), encoding="utf-8")
    return env_path


def add_quiet_progress_env(env: dict[str, str]) -> dict[str, str]:
    """Return env vars with noisy ML progress bars disabled for pipe-safe workers."""
    return {
        **env,
        "TQDM_DISABLE": env.get("TQDM_DISABLE", "1"),
        "HF_HUB_DISABLE_PROGRESS_BARS": env.get("HF_HUB_DISABLE_PROGRESS_BARS", "1"),
    }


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


def desktop_ready_line(api_url: str) -> str:
    """Return the machine-readable readiness line consumed by the Tauri shell."""
    return f"HERMIONE_DESKTOP_READY {api_url}"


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


def run_desktop_backend(instance: str = "default", *, reload: bool = False) -> None:
    """Run the backend-only Hermione runtime for the Tauri sidecar.

    This intentionally mirrors the backend half of ``hermione up``. Tauri owns
    the native window; this function owns embedded Postgres, migrations, API,
    worker, and teardown.
    """
    import contextlib
    import signal
    import threading

    data_root = resolve_data_root(instance)
    pgdata = resolve_pgdata(data_root)
    api_port = allocate_free_port()
    api_url = public_loopback_url(api_port)

    postgres = start_postgres(pgdata)
    procs: list[subprocess.Popen] = []

    def _terminate_all() -> None:
        for proc in procs:
            with contextlib.suppress(Exception):
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        # Use a shared 5s deadline across all processes so sequential waits
        # don't compound into a 10s-per-process stall.
        deadline = time.monotonic() + 5.0
        for proc in procs:
            remaining = max(0.0, deadline - time.monotonic())
            with contextlib.suppress(Exception):
                proc.wait(timeout=remaining)
        for proc in procs:
            if proc.poll() is None:
                with contextlib.suppress(Exception):
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)

    def _stop_postgres() -> None:
        # Read the postmaster PID now, before server.cleanup() might remove
        # the pgdata/postmaster.pid file mid-shutdown, leaving us with no PID.
        postgres_pid: int | None = None
        with contextlib.suppress(Exception):
            from pgembed.utils import PostmasterInfo

            info = PostmasterInfo.read_from_pgdata(pgdata)
            if info is not None:
                postgres_pid = info.process.pid

        # Run cleanup in a daemon thread so a slow shutdown doesn't block the
        # process from exiting when the graceful-shutdown deadline passes.
        t = threading.Thread(target=stop_postgres, args=(postgres,), daemon=True)
        t.start()
        t.join(timeout=5.0)

        if postgres_pid is not None:
            # After cleanup (whether it completed or timed out), check if
            # postgres is still alive and SIGKILL it if so. server.cleanup()
            # can return without actually stopping postgres (e.g. T-state
            # postmaster ignores SIGTERM from pg_ctl stop).
            try:
                os.kill(postgres_pid, 0)  # raises ProcessLookupError if gone
                os.kill(postgres_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except Exception:
                pass

    try:
        ensure_database(postgres)
        db_url = build_database_url(postgres, "hermione")
        env_vars = build_instance_env(db_url=db_url, api_port=api_port, desktop=True)
        env_file = write_instance_env(data_root, env_vars)
        run_migrations(db_url, env_file)
        ensure_procrastinate_schema(db_url)

        from hermione.config import settings

        result = check_ollama(
            embedding_model=settings.embedding_model,
            llm_model=settings.llm_model,
        )
        if not result.ok:
            raise RuntimeError(result.message)

        child_env = add_quiet_progress_env(os.environ.copy())
        child_env["HERMIONE_ENV_FILE"] = str(env_file)
        child_env["DATABASE_URL"] = db_url
        child_env["HERMIONE_API_PORT"] = str(api_port)
        child_env["CORS_ORIGINS"] = env_vars["CORS_ORIGINS"]

        api_proc = subprocess.Popen(
            build_api_command(api_port, reload=reload),
            env=child_env,
            start_new_session=True,
        )
        procs.append(api_proc)

        worker_proc = subprocess.Popen(
            build_worker_command(reload=reload),
            env=child_env,
            start_new_session=True,
        )
        procs.append(worker_proc)

        wait_for_port(api_port, timeout=60.0)
        print(desktop_ready_line(api_url), flush=True)

        def _stop(signum, frame):  # noqa: ANN001
            _terminate_all()
            _stop_postgres()
            raise SystemExit(0)

        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        api_proc.wait()
    finally:
        _terminate_all()
        _stop_postgres()
