"""Unit tests for hermione.launcher helper functions.

All tests run without a live Docker daemon or Ollama process — external
boundaries are mocked at the socket / httpx level.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from hermione.launcher import (
    allocate_free_port,
    build_api_command,
    build_instance_env,
    build_worker_command,
    check_ollama,
    compose_env,
    compose_project_name,
    ensure_web_deps,
    public_loopback_url,
    resolve_data_root,
    wait_for_port,
    wait_for_postgres,
    write_instance_env,
)

# ---------------------------------------------------------------------------
# Port allocation
# ---------------------------------------------------------------------------


def test_allocate_free_port_returns_int():
    port = allocate_free_port()
    assert isinstance(port, int)
    assert 1024 < port <= 65535


def test_allocate_free_port_is_available():
    """Verify that the returned port is at least immediately bindable."""
    port = allocate_free_port()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", port))


def test_allocate_free_port_returns_different_ports():
    """Two consecutive calls should return different ports."""
    p1 = allocate_free_port()
    p2 = allocate_free_port()
    assert p1 != p2


# ---------------------------------------------------------------------------
# Data-root resolution
# ---------------------------------------------------------------------------


def test_resolve_data_root_creates_directory(tmp_path):
    with (
        patch("hermione.launcher.Path.home", return_value=tmp_path),
        patch("platform.system", return_value="Darwin"),
    ):
        root = resolve_data_root("testinst")

    assert root.is_dir()
    assert root.name == "testinst"


def test_resolve_data_root_macos(tmp_path):
    with (
        patch("hermione.launcher.Path.home", return_value=tmp_path),
        patch("platform.system", return_value="Darwin"),
    ):
        root = resolve_data_root("myinstance")

    expected = tmp_path / "Library" / "Application Support" / "Hermione" / "myinstance"
    assert root == expected


def test_resolve_data_root_linux_xdg(tmp_path):
    xdg = str(tmp_path / "xdg")
    with (
        patch("platform.system", return_value="Linux"),
        patch.dict(os.environ, {"XDG_DATA_HOME": xdg}),
    ):
        root = resolve_data_root("inst")

    expected = Path(xdg) / "hermione" / "inst"
    assert root == expected
    assert root.is_dir()


def test_resolve_data_root_linux_fallback(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "XDG_DATA_HOME"}
    with (
        patch("hermione.launcher.Path.home", return_value=tmp_path),
        patch("platform.system", return_value="Linux"),
        patch.dict(os.environ, env, clear=True),
    ):
        root = resolve_data_root("inst2")

    expected = tmp_path / ".local" / "share" / "hermione" / "inst2"
    assert root == expected
    assert root.is_dir()


# ---------------------------------------------------------------------------
# Compose helpers
# ---------------------------------------------------------------------------


def test_compose_project_name():
    assert compose_project_name("default") == "hermione-default"
    assert compose_project_name("prod") == "hermione-prod"


def test_public_loopback_url_uses_localhost():
    assert public_loopback_url(5173) == "http://localhost:5173"
    assert public_loopback_url(8000, scheme="https") == "https://localhost:8000"


def test_compose_env_sets_required_keys():
    env = compose_env("dev", 54321)
    assert env["COMPOSE_PROJECT_NAME"] == "hermione-dev"
    assert env["HERMIONE_DB_PORT"] == "54321"
    # Should inherit the current environment too
    assert "PATH" in env


# ---------------------------------------------------------------------------
# wait_for_postgres
# ---------------------------------------------------------------------------


def test_wait_for_postgres_succeeds_immediately():
    """Simulate Postgres accepting a real psycopg connection on first probe."""
    with patch("psycopg.connect") as mock_conn:
        wait_for_postgres("postgresql+psycopg://u:p@127.0.0.1:5555/db")
    # The SQLAlchemy driver prefix is stripped before handing the URL to psycopg.
    mock_conn.assert_called_once_with("postgresql://u:p@127.0.0.1:5555/db", connect_timeout=2)


def test_wait_for_postgres_times_out():
    with (
        patch("psycopg.connect", side_effect=OSError("refused")),
        patch("time.sleep"),
    ):
        import pytest

        with pytest.raises(TimeoutError, match="5555"):
            wait_for_postgres(
                "postgresql+psycopg://u:p@127.0.0.1:5555/db",
                timeout=0.0,
            )


def test_wait_for_postgres_parses_url():
    """Verify that the host and port are correctly parsed from the URL."""
    with patch("psycopg.connect") as mock_conn:
        wait_for_postgres("postgresql+psycopg://hermione:hermione@127.0.0.1:12345/hermione")
        mock_conn.assert_called_once_with(
            "postgresql://hermione:hermione@127.0.0.1:12345/hermione", connect_timeout=2
        )


# ---------------------------------------------------------------------------
# Ollama preflight
# ---------------------------------------------------------------------------


def _ollama_tags_response(model_names: list[str]) -> httpx.Response:
    """Build a fake /api/tags response with the given model names."""
    import json

    body = json.dumps({"models": [{"name": m} for m in model_names]})
    return httpx.Response(200, content=body.encode(), headers={"content-type": "application/json"})


def test_check_ollama_all_present():
    models = ["nomic-embed-text", "qwen3.5:4b"]
    with patch("httpx.get", return_value=_ollama_tags_response(models)):
        result = check_ollama()
    assert result.ok is True
    assert result.message == ""


def test_check_ollama_not_running():
    with patch("httpx.get", side_effect=httpx.ConnectError("refused")):
        result = check_ollama()
    assert result.ok is False
    assert "not running" in result.message
    assert "https://ollama.com" in result.message


def test_check_ollama_missing_embed_model():
    # Only the LLM is present
    with patch("httpx.get", return_value=_ollama_tags_response(["qwen3.5:4b"])):
        result = check_ollama()
    assert result.ok is False
    assert "nomic-embed-text" in result.message
    assert "ollama pull" in result.message


def test_check_ollama_missing_llm_model():
    with patch("httpx.get", return_value=_ollama_tags_response(["nomic-embed-text"])):
        result = check_ollama()
    assert result.ok is False
    assert "qwen3.5:4b" in result.message


def test_check_ollama_both_missing():
    with patch("httpx.get", return_value=_ollama_tags_response([])):
        result = check_ollama()
    assert result.ok is False
    assert "nomic-embed-text" in result.message
    assert "qwen3.5:4b" in result.message


def test_check_ollama_timeout():
    with patch("httpx.get", side_effect=httpx.TimeoutException("timed out")):
        result = check_ollama()
    assert result.ok is False
    assert "not running" in result.message


def test_check_ollama_latest_suffix_normalisation():
    """nomic-embed-text:latest should match the bare model name nomic-embed-text."""
    models = ["nomic-embed-text:latest", "qwen3.5:4b"]
    with patch("httpx.get", return_value=_ollama_tags_response(models)):
        result = check_ollama()
    assert result.ok is True


# ---------------------------------------------------------------------------
# build_instance_env / write_instance_env
# ---------------------------------------------------------------------------


def test_build_instance_env_contains_required_keys():
    env = build_instance_env(db_port=54321, api_port=9000, instance="dev")
    assert "DATABASE_URL" in env
    assert "54321" in env["DATABASE_URL"]
    assert env["HERMIONE_API_PORT"] == "9000"
    assert "CORS_ORIGINS" in env
    assert "VITE_API_PROXY_TARGET" in env
    assert "9000" in env["VITE_API_PROXY_TARGET"]


def test_write_instance_env_creates_file(tmp_path):
    env_vars = {"DATABASE_URL": "postgresql://x", "HERMIONE_API_PORT": "8888"}
    env_path = write_instance_env(tmp_path, env_vars)
    assert env_path.exists()
    content = env_path.read_text()
    assert "DATABASE_URL=postgresql://x" in content
    assert "HERMIONE_API_PORT=8888" in content


def test_write_instance_env_ends_with_newline(tmp_path):
    env_path = write_instance_env(tmp_path, {"FOO": "bar"})
    assert env_path.read_text().endswith("\n")


def test_build_api_command_default_has_no_reload():
    cmd = build_api_command(9000)
    assert cmd[:3] == ["uv", "run", "uvicorn"]
    assert "--port" in cmd and "9000" in cmd
    assert "--reload" not in cmd


def test_build_api_command_reload_watches_src():
    cmd = build_api_command(9000, reload=True)
    assert "--reload" in cmd
    assert cmd[cmd.index("--reload-dir") + 1] == "src/hermione"


def test_build_worker_command_default_runs_worker():
    assert build_worker_command() == ["uv", "run", "hermione", "worker", "run"]


def test_build_worker_command_reload_uses_watchfiles():
    cmd = build_worker_command(reload=True)
    assert cmd[:3] == ["uv", "run", "watchfiles"]
    assert "hermione worker run" in cmd
    assert cmd[-1] == "src/hermione"


def test_wait_for_port_returns_when_listening():
    """wait_for_port returns promptly once something accepts on the port."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        wait_for_port(port, timeout=2.0)  # should not raise
    finally:
        srv.close()


def test_wait_for_port_times_out():
    """wait_for_port raises TimeoutError when nothing is listening."""
    port = allocate_free_port()
    with pytest.raises(TimeoutError):
        wait_for_port(port, timeout=0.5, interval=0.1)


def test_ensure_web_deps_missing_dir(tmp_path):
    """A missing web directory raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        ensure_web_deps(tmp_path / "does-not-exist")


def test_ensure_web_deps_present_is_noop(tmp_path):
    """Existing node_modules means no install runs."""
    (tmp_path / "node_modules").mkdir()
    with patch("hermione.launcher.subprocess.run") as run:
        assert ensure_web_deps(tmp_path) is False
        run.assert_not_called()


def test_ensure_web_deps_installs_when_absent(tmp_path):
    """Absent node_modules triggers `npm install` in the web directory."""
    with patch("hermione.launcher.subprocess.run") as run:
        assert ensure_web_deps(tmp_path) is True
        run.assert_called_once()
        cmd = run.call_args.args[0]
        assert cmd[:2] == ["npm", "install"]
        assert run.call_args.kwargs["cwd"] == tmp_path


def test_generated_env_file_loads_through_real_settings(tmp_path):
    """The env file the launcher writes must load through the real Settings.

    Regression guard for two e2e-only failures the mocks missed: CORS_ORIGINS
    is a ``list[str]`` field that pydantic parses as JSON (a comma-separated
    value crashes), and the file carries orchestration keys (HERMIONE_API_PORT,
    VITE_API_PROXY_TARGET) that aren't Settings fields (Settings must ignore
    extras). Both alembic and the API/worker subprocesses load this same file
    via HERMIONE_ENV_FILE, so a parse failure here breaks ``hermione up``.
    """
    from hermione.config import Settings

    env_vars = build_instance_env(db_port=54321, api_port=9000, instance="dev")
    env_path = write_instance_env(tmp_path, env_vars)

    settings = Settings(_env_file=str(env_path))
    assert "http://127.0.0.1:5173" in settings.cors_origins
    assert "54321" in settings.database_url
