"""Tests for encrypted secret storage."""

import uuid

import pytest

from hermione.db import async_session
from hermione.models.knowledge import EncryptedSecret, StreamKind
from hermione.secrets import (
    ENCRYPTION_KEY_ENV_VAR,
    decrypt_value,
    ensure_encryption_key,
    generate_encryption_key,
    reveal_encrypted_secret,
)
from hermione.streams.service import create_stream, delete_stream


def test_ensure_encryption_key_writes_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / "instance.env"
    monkeypatch.setenv("HERMIONE_ENV_FILE", str(env_file))
    monkeypatch.delenv(ENCRYPTION_KEY_ENV_VAR, raising=False)

    key, path, created = ensure_encryption_key()

    assert created is True
    assert path == env_file
    assert env_file.exists()
    assert f"{ENCRYPTION_KEY_ENV_VAR}={key}" in env_file.read_text(encoding="utf-8")

    second_key, second_path, second_created = ensure_encryption_key()
    assert second_created is False
    assert second_key == key
    assert second_path == env_file


@pytest.mark.asyncio
async def test_create_stream_stores_secret_in_encrypted_table(monkeypatch):
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, generate_encryption_key())

    stream = await create_stream(
        kind=StreamKind.email,
        url=f"imap://{uuid.uuid4()}",
        config={"host": "imap.example.com", "username": "ada@example.com"},
        secret_value="hunter2",
    )

    assert stream.secret_id is not None
    assert await reveal_encrypted_secret(stream.secret_id) == "hunter2"

    async with async_session() as session:
        secret = await session.get(EncryptedSecret, stream.secret_id)
        assert secret is not None
        assert secret.ciphertext != "hunter2"
        assert decrypt_value(secret.ciphertext) == "hunter2"


@pytest.mark.asyncio
async def test_delete_stream_removes_encrypted_secret(monkeypatch):
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, generate_encryption_key())

    stream = await create_stream(
        kind=StreamKind.github,
        url=f"https://api.github.com/repos/acme/{uuid.uuid4()}",
        config={"repos": ["acme/hermione"]},
        secret_value="ghp-secret",
    )
    secret_id = stream.secret_id

    await delete_stream(stream.id)

    async with async_session() as session:
        assert await session.get(EncryptedSecret, secret_id) is None
