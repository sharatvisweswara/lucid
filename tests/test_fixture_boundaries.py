"""Test-process entrypoints must reject personal database and source-tree targets."""

import os
import subprocess
import sys

import pytest


def test_fixture_processes_reject_personal_database_before_startup(tmp_path):
    poisoned_dotenv = tmp_path / "forbidden.env"
    poisoned_dotenv.write_text("UNKNOWN_SYNTHETIC_FIELD=must-not-be-loaded\n")
    env = {
        **os.environ,
        "LUCID_ENV_FILE": str(poisoned_dotenv),
        "DATABASE_URL": "postgresql+psycopg://fixture:fixture@127.0.0.1:1/lucid",
    }
    for code, message in (
        ("import scripts.e2e.api_fixture", "dedicated loopback lucid_e2e"),
        (
            "from scripts.docker.deployment_fixture import serve_api; serve_api()",
            "isolated deployment-test",
        ),
    ):
        result = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True
        )
        assert result.returncode != 0
        assert message in result.stderr


def test_e2e_artifact_reset_rejects_source_directory():
    result = subprocess.run(
        ["node", "scripts/e2e/run.mjs"],
        env={**os.environ, "E2E_ARTIFACTS_DIR": "src/guard-test-never-created"},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "dedicated e2e directory" in result.stderr


async def test_database_setup_failure_redacts_connection_inputs(monkeypatch):
    from tests import conftest

    marker = "synthetic-private-database-input"
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        f"postgresql+psycopg://fixture:{marker}@127.0.0.1:1/lucid_test",
    )

    async def unavailable(*_args):
        raise RuntimeError(marker)

    monkeypatch.setattr(conftest, "_recreate_database", unavailable)
    setup = conftest._setup_test_db.__wrapped__()
    with pytest.raises(RuntimeError) as error:
        await anext(setup)
    import traceback

    assert marker not in "".join(traceback.format_exception(error.value))


@pytest.mark.parametrize("database", ["synthetic-private-input", "synthetic_private_input"])
def test_reset_guards_redact_rejected_database_names(database):
    from scripts.e2e.reset_db import _validate_database_name

    from tests.conftest import _database_name

    for guard in (_validate_database_name, _database_name):
        with pytest.raises(RuntimeError) as error:
            guard(f"postgresql+psycopg://fixture:fixture@127.0.0.1:1/{database}")
        assert database not in str(error.value)
