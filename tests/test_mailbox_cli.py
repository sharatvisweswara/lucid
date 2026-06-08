"""Tests for the mailbox sub-CLI (email stream management)."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from typer.testing import CliRunner

from hermione.cli.app import app

runner = CliRunner()

_STREAM_ID = uuid.uuid4()
_EMAIL_STREAM = MagicMock(
    id=_STREAM_ID,
    kind="email",
    url="imap.example.com",
    title="Work email",
    enabled=True,
    consecutive_failures=0,
    last_polled_at=None,
    config={
        "host": "imap.example.com",
        "port": 993,
        "username": "user@example.com",
        "secret_ref": "hermione:imap:imap.example.com",
        "mailboxes": ["INBOX"],
    },
)


def test_mailbox_add_stores_credential_in_keyring():
    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("hermione.streams.service.create_stream", new_callable=AsyncMock) as mock_create,
        patch("keyring.get_password", return_value=None),
        patch("keyring.set_password") as mock_set,
    ):
        mock_create.return_value = _EMAIL_STREAM
        result = runner.invoke(
            app,
            [
                "mailbox",
                "add",
                "user@example.com",
                "imap.example.com",
                "--password",
                "s3cr3t",
            ],
        )
        assert result.exit_code == 0, result.output
        mock_set.assert_called_once()
        args = mock_set.call_args[0]
        assert args[1] == "user@example.com"
        assert args[2] == "s3cr3t"
        mock_create.assert_called_once()


def test_mailbox_add_reuses_existing_keyring_credential():
    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("hermione.streams.service.create_stream", new_callable=AsyncMock) as mock_create,
        patch("keyring.get_password", return_value="existing-password"),
        patch("keyring.set_password") as mock_set,
    ):
        mock_create.return_value = _EMAIL_STREAM
        result = runner.invoke(
            app,
            ["mailbox", "add", "user@example.com", "imap.example.com"],
        )
        assert result.exit_code == 0, result.output
        mock_set.assert_not_called()
        assert "existing" in result.output.lower() or "keyring" in result.output.lower()
        mock_create.assert_called_once()


def test_mailbox_add_rejects_private_host():
    result = runner.invoke(
        app,
        ["mailbox", "add", "user@example.com", "127.0.0.1", "--password", "s3cr3t"],
    )
    assert result.exit_code != 0


def test_mailbox_add_duplicate_is_handled():
    from sqlalchemy.exc import IntegrityError

    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("hermione.streams.service.create_stream", new_callable=AsyncMock) as mock_create,
        patch("keyring.get_password", return_value="existing-password"),
        patch("keyring.set_password"),
    ):
        mock_create.side_effect = IntegrityError(None, None, None)
        result = runner.invoke(
            app,
            ["mailbox", "add", "user@example.com", "imap.example.com"],
        )
        assert result.exit_code == 0
        assert "already" in result.output.lower() or "exists" in result.output.lower()


def test_mailbox_list_shows_entries():
    with patch("hermione.streams.service.get_streams", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = [_EMAIL_STREAM]
        result = runner.invoke(app, ["mailbox", "list"])

    assert result.exit_code == 0
    assert str(_STREAM_ID) in result.output
    assert "imap.example.com" in result.output


def test_mailbox_list_empty():
    with patch("hermione.streams.service.get_streams", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = []
        result = runner.invoke(app, ["mailbox", "list"])

    assert result.exit_code == 0
    assert "no" in result.output.lower() or "empty" in result.output.lower()


def test_mailbox_remove():
    with (
        patch("hermione.streams.service.get_streams", new_callable=AsyncMock) as mock_get,
        patch("hermione.streams.service.delete_stream", new_callable=AsyncMock) as mock_del,
    ):
        mock_get.return_value = [_EMAIL_STREAM]
        result = runner.invoke(app, ["mailbox", "remove", str(_STREAM_ID)])

    assert result.exit_code == 0
    mock_del.assert_called_once()


def test_mailbox_remove_invalid_id():
    result = runner.invoke(app, ["mailbox", "remove", "not-a-uuid"])
    assert result.exit_code != 0


def test_mailbox_reset_cursor():
    with patch(
        "hermione.streams.service.reset_stream_cursor", new_callable=AsyncMock
    ) as mock_reset:
        result = runner.invoke(app, ["mailbox", "reset-cursor", str(_STREAM_ID)])

    assert result.exit_code == 0
    mock_reset.assert_called_once_with(_STREAM_ID)
