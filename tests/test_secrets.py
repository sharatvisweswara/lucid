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


def test_ensure_key_rejects_invalid_file_without_replacing(tmp_path, monkeypatch):
    env_file = tmp_path / "instance.env"
    original = "HERMIONE_ENCRYPTION_KEY=not-a-key\nOTHER=value\n"
    env_file.write_text(original)
    monkeypatch.delenv(ENCRYPTION_KEY_ENV_VAR, raising=False)
    with pytest.raises(RuntimeError, match="not a valid Fernet key") as exc:
        ensure_encryption_key(env_file)
    assert "not-a-key" not in str(exc.value)
    assert env_file.read_text() == original


def test_ensure_key_rejects_conflicting_override(tmp_path, monkeypatch):
    env_file = tmp_path / "instance.env"
    original = f"HERMIONE_ENCRYPTION_KEY={generate_encryption_key()}\n"
    env_file.write_text(original)
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, generate_encryption_key())
    with pytest.raises(RuntimeError, match="differs between"):
        ensure_encryption_key(env_file)
    assert env_file.read_text() == original


def test_ensure_key_preserves_exported_quoted_key_and_private_permissions(tmp_path, monkeypatch):
    key = generate_encryption_key()
    env_file = tmp_path / "instance.env"
    original = f'export HERMIONE_ENCRYPTION_KEY = "{key}" # preserved\n'
    env_file.write_text(original)
    monkeypatch.delenv(ENCRYPTION_KEY_ENV_VAR, raising=False)
    result, _, created = ensure_encryption_key(env_file)
    assert result == key
    assert not created
    assert env_file.read_text() == original
    assert env_file.stat().st_mode & 0o777 == 0o600


def test_ensure_key_persists_supplied_key_privately(tmp_path, monkeypatch):
    key = generate_encryption_key()
    env_file = tmp_path / "instance.env"
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, key)
    assert ensure_encryption_key(env_file) == (key, env_file, True)
    assert env_file.stat().st_mode & 0o777 == 0o600


def test_wrong_valid_key_cannot_decrypt(monkeypatch):
    from hermione.secrets import encrypt_value

    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, generate_encryption_key())
    ciphertext = encrypt_value("fixture-credential")
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, generate_encryption_key())
    with pytest.raises(RuntimeError, match="could not be decrypted") as exc:
        decrypt_value(ciphertext)
    assert ciphertext not in str(exc.value)
    assert "fixture-credential" not in str(exc.value)


@pytest.mark.parametrize("key", ["bad-key", "🔑", "a" * 44])
def test_malformed_environment_key_is_rejected_without_writing(tmp_path, monkeypatch, key):
    env_file = tmp_path / "instance.env"
    monkeypatch.setenv(ENCRYPTION_KEY_ENV_VAR, key)
    with pytest.raises(RuntimeError, match="not a valid Fernet key"):
        ensure_encryption_key(env_file)
    assert not env_file.exists()
