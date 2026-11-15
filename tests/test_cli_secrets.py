"""Tests for the CLI secret-management utility."""

from typer.testing import CliRunner

from hermione.cli.app import app
from hermione.secrets import ENCRYPTION_KEY_ENV_VAR

runner = CliRunner()


def test_secrets_ensure_key_writes_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / "instance.env"
    monkeypatch.setenv("HERMIONE_ENV_FILE", str(env_file))
    monkeypatch.delenv(ENCRYPTION_KEY_ENV_VAR, raising=False)

    result = runner.invoke(app, ["secrets", "ensure-key"])

    assert result.exit_code == 0
    assert ENCRYPTION_KEY_ENV_VAR in result.output
    assert env_file.exists()
    assert ENCRYPTION_KEY_ENV_VAR in env_file.read_text(encoding="utf-8")


def test_ensure_key_explicit_file_and_no_secret_output(tmp_path, monkeypatch):
    from hermione.secrets import generate_encryption_key

    key = generate_encryption_key()
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, key)
    env_file = tmp_path / "custom.env"
    result = runner.invoke(app, ["secrets", "ensure-key", "--env-file", str(env_file)])
    assert result.exit_code == 0
    assert key not in result.output
    assert key in env_file.read_text()
    result = runner.invoke(app, ["secrets", "ensure-key", "--env-file", str(env_file)])
    assert result.exit_code == 0
    assert "already configured" in result.output
    assert key not in result.output


def test_ensure_key_invalid_key_returns_actionable_error(tmp_path, monkeypatch):
    monkeypatch.delenv(ENCRYPTION_KEY_ENV_VAR, raising=False)
    env_file = tmp_path / "invalid.env"
    env_file.write_text("HERMIONE_ENCRYPTION_KEY=do-not-print-me\n")
    result = runner.invoke(app, ["secrets", "ensure-key", "--env-file", str(env_file)])
    assert result.exit_code == 1
    assert "valid Fernet key" in result.output
    assert "do-not-print-me" not in result.output
