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
