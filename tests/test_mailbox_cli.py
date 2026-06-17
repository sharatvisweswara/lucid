"""Tests for CLI surface removed by the clean split."""

from typer.testing import CliRunner

from hermione.cli.app import app

runner = CliRunner()


def test_mailbox_subcommands_are_not_exposed():
    result = runner.invoke(app, ["mailbox", "list"])

    assert result.exit_code == 2
    assert "No such command 'mailbox'" in result.output


def test_secret_backed_connectors_are_not_exposed():
    for command in ("mailbox", "github", "jira"):
        result = runner.invoke(app, [command, "list"])
        assert result.exit_code == 2
        assert f"No such command '{command}'" in result.output
