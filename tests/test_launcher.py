"""Unit tests for hermione.launcher helper functions."""

from __future__ import annotations

import os
import socket
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import psycopg
import pytest

from hermione.launcher import (
    add_quiet_progress_env,
    allocate_free_port,
    build_api_command,
    build_database_url,
    build_instance_env,
    build_worker_command,
    check_ollama,
    delete_pgdata,
    desktop_ready_line,
    ensure_database,
    ensure_web_deps,
    public_loopback_url,
    resolve_data_root,
    resolve_pgdata,
    start_postgres,
    stop_postgres,
    wait_for_port,
    write_instance_env,
)


def test_allocate_free_port_returns_int():
    port = allocate_free_port()
    assert isinstance(port, int)
    assert 1024 < port <= 65535


def test_allocate_free_port_is_available():
    port = allocate_free_port()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", port))


def test_allocate_free_port_returns_different_ports():
    p1 = allocate_free_port()
    p2 = allocate_free_port()
    assert p1 != p2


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


def test_resolve_pgdata(tmp_path):
    data_root = tmp_path / "hermione-dev"
    fake_home = tmp_path / "home"
    with patch("platform.system", return_value="Darwin"), patch(
        "hermione.launcher.Path.home", return_value=fake_home
    ):
        pgdata = resolve_pgdata(data_root)

    assert pgdata == fake_home / "Library" / "Caches" / "Hermione" / "hermione-dev" / "pgdata"


def test_public_loopback_url_uses_localhost():
    assert public_loopback_url(5173) == "http://localhost:5173"
    assert public_loopback_url(8000, scheme="https") == "https://localhost:8000"


def test_build_database_url_converts_to_sqlalchemy_psycopg():
    server = MagicMock()
    server.get_uri.return_value = "postgresql://postgres:@/hermione?host=/tmp/pg"

    db_url = build_database_url(server, "hermione")

    assert db_url == "postgresql+psycopg://postgres:@/hermione?host=/tmp/pg"
    server.get_uri.assert_called_once_with("hermione")


def test_ensure_database_creates_when_missing():
    conn = MagicMock()
    select_result = MagicMock()
    select_result.fetchone.return_value = None
    create_result = MagicMock()
    conn.execute.side_effect = [select_result, create_result]
    ctx = MagicMock()
    ctx.__enter__.return_value = conn
    ctx.__exit__.return_value = False
    server = MagicMock()
    server.get_uri.return_value = "postgresql://postgres:@/postgres?host=/tmp/pg"

    with patch("psycopg.connect", return_value=ctx) as connect:
        ensure_database(server, "hermione")

    connect.assert_called_once_with(
        "postgresql://postgres:@/postgres?host=/tmp/pg",
        autocommit=True,
    )
    assert conn.execute.call_count == 2


def test_ensure_database_skips_when_present():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (1,)
    ctx = MagicMock()
    ctx.__enter__.return_value = conn
    ctx.__exit__.return_value = False
    server = MagicMock()
    server.get_uri.return_value = "postgresql://postgres:@/postgres?host=/tmp/pg"

    with patch("psycopg.connect", return_value=ctx):
        ensure_database(server, "hermione")

    conn.execute.assert_called_once_with(
        "select 1 from pg_database where datname = %s",
        ("hermione",),
    )


def _ollama_tags_response(model_names: list[str]) -> httpx.Response:
    import json

    body = json.dumps({"models": [{"name": m} for m in model_names]})
    return httpx.Response(200, content=body.encode(), headers={"content-type": "application/json"})


def test_check_ollama_all_present():
    models = ["nomic-embed-text", "llama3.2:3b"]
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
    with patch("httpx.get", return_value=_ollama_tags_response(["llama3.2:3b"])):
        result = check_ollama()
    assert result.ok is False
    assert "nomic-embed-text" in result.message
    assert "ollama pull" in result.message


def test_check_ollama_missing_llm_model():
    with patch("httpx.get", return_value=_ollama_tags_response(["nomic-embed-text"])):
        result = check_ollama()
    assert result.ok is False
    assert "llama3.2:3b" in result.message


def test_check_ollama_both_missing():
    with patch("httpx.get", return_value=_ollama_tags_response([])):
        result = check_ollama()
    assert result.ok is False
    assert "nomic-embed-text" in result.message
    assert "llama3.2:3b" in result.message


def test_check_ollama_timeout():
    with patch("httpx.get", side_effect=httpx.TimeoutException("timed out")):
        result = check_ollama()
    assert result.ok is False
    assert "not running" in result.message


def test_check_ollama_latest_suffix_normalisation():
    models = ["nomic-embed-text:latest", "llama3.2:3b"]
    with patch("httpx.get", return_value=_ollama_tags_response(models)):
        result = check_ollama()
    assert result.ok is True


def test_build_instance_env_contains_required_keys():
    env = build_instance_env(
        db_url="postgresql+psycopg://postgres:@/hermione?host=/tmp/hermione",
        api_port=9000,
    )
    assert env["DATABASE_URL"].endswith("host=/tmp/hermione")
    assert env["HERMIONE_API_PORT"] == "9000"
    assert "CORS_ORIGINS" in env
    assert "VITE_API_PROXY_TARGET" in env
    assert "9000" in env["VITE_API_PROXY_TARGET"]


def test_build_instance_env_desktop_adds_tauri_dev_origin():
    env = build_instance_env(
        db_url="postgresql+psycopg://postgres:@/hermione?host=/tmp/hermione",
        api_port=9000,
        desktop=True,
    )
    assert "http://tauri.localhost" in env["CORS_ORIGINS"]


def test_desktop_ready_line_is_machine_readable():
    assert desktop_ready_line("http://localhost:9000") == (
        "HERMIONE_DESKTOP_READY http://localhost:9000"
    )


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


def test_add_quiet_progress_env_disables_noisy_progress_bars():
    env = add_quiet_progress_env({"PATH": "/bin"})
    assert env["PATH"] == "/bin"
    assert env["TQDM_DISABLE"] == "1"
    assert env["HF_HUB_DISABLE_PROGRESS_BARS"] == "1"


def test_add_quiet_progress_env_preserves_explicit_values():
    env = add_quiet_progress_env({"TQDM_DISABLE": "0", "HF_HUB_DISABLE_PROGRESS_BARS": "0"})
    assert env["TQDM_DISABLE"] == "0"
    assert env["HF_HUB_DISABLE_PROGRESS_BARS"] == "0"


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
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        wait_for_port(port, timeout=2.0)
    finally:
        srv.close()


def test_wait_for_port_times_out():
    port = allocate_free_port()
    with pytest.raises(TimeoutError):
        wait_for_port(port, timeout=0.5, interval=0.1)


def test_ensure_web_deps_missing_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        ensure_web_deps(tmp_path / "does-not-exist")


def test_ensure_web_deps_present_is_noop(tmp_path):
    (tmp_path / "node_modules").mkdir()
    with patch("hermione.launcher.subprocess.run") as run:
        assert ensure_web_deps(tmp_path) is False
        run.assert_not_called()


def test_ensure_web_deps_installs_when_absent(tmp_path):
    with patch("hermione.launcher.subprocess.run") as run:
        assert ensure_web_deps(tmp_path) is True
        run.assert_called_once()
        cmd = run.call_args.args[0]
        assert cmd[:2] == ["npm", "install"]
        assert run.call_args.kwargs["cwd"] == tmp_path


def test_delete_pgdata_returns_false_when_missing(tmp_path):
    assert delete_pgdata(tmp_path / "missing") is False


def test_generated_env_file_loads_through_real_settings(tmp_path):
    from hermione.config import Settings

    env_vars = build_instance_env(
        db_url="postgresql+psycopg://postgres:@/hermione?host=/tmp/hermione",
        api_port=9000,
    )
    env_path = write_instance_env(tmp_path, env_vars)

    settings = Settings(_env_file=str(env_path))
    assert "http://127.0.0.1:5173" in settings.cors_origins
    assert "host=/tmp/hermione" in settings.database_url


def test_pgembed_smoke_start_database_and_vector_extension(tmp_path):
    pgdata = tmp_path / "pgdata"
    postgres = start_postgres(pgdata)
    try:
        ensure_database(postgres, "hermione")
        db_url = build_database_url(postgres, "hermione")
        raw_url = db_url.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(raw_url) as conn:
            conn.execute("create extension if not exists vector")
            conn.commit()
            assert conn.execute("select current_database()").fetchone() == ("hermione",)
            assert conn.execute(
                "select extname from pg_extension where extname = 'vector'"
            ).fetchone() == ("vector",)
    finally:
        stop_postgres(postgres)
        delete_pgdata(pgdata)
