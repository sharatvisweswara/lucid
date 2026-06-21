"""Encrypted secret storage helpers."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hermione.db import async_session
from hermione.models.knowledge import EncryptedSecret

ENCRYPTION_KEY_ENV_VAR = "HERMIONE_ENCRYPTION_KEY"


def _resolve_env_file_path(env_file: str | Path | None = None) -> Path:
    configured = env_file or os.environ.get("HERMIONE_ENV_FILE", ".env")
    return Path(configured)


def _extract_env_value(text: str, key: str) -> str | None:
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != key:
            continue
        parsed = value.strip()
        if parsed[:1] == parsed[-1:] and parsed[:1] in {"'", '"'}:
            parsed = parsed[1:-1]
        return parsed or None
    return None


def _write_env_value(path: Path, key: str, value: str) -> None:
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = existing.splitlines()
    replaced = False
    updated: list[str] = []
    for raw_line in lines:
        if raw_line.strip().startswith(f"{key}="):
            updated.append(f"{key}={value}")
            replaced = True
        else:
            updated.append(raw_line)

    if not replaced:
        if updated and updated[-1] != "":
            updated.append("")
        updated.append(f"{key}={value}")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(updated) + "\n", encoding="utf-8")


def generate_encryption_key() -> str:
    """Return a new Fernet-compatible encryption key."""
    return Fernet.generate_key().decode("utf-8")


def ensure_encryption_key(env_file: str | Path | None = None) -> tuple[str, Path, bool]:
    """Ensure the env file contains an encryption key.

    Returns ``(key, path, created)`` where ``created`` means the env file was
    updated by this call.
    """
    path = _resolve_env_file_path(env_file)
    existing_file_value = (
        _extract_env_value(path.read_text(encoding="utf-8"), ENCRYPTION_KEY_ENV_VAR)
        if path.exists()
        else None
    )
    if existing_file_value:
        os.environ.setdefault(ENCRYPTION_KEY_ENV_VAR, existing_file_value)
        return existing_file_value, path, False

    existing_env_value = os.environ.get(ENCRYPTION_KEY_ENV_VAR, "").strip() or None
    key = existing_env_value or generate_encryption_key()
    _write_env_value(path, ENCRYPTION_KEY_ENV_VAR, key)
    os.environ[ENCRYPTION_KEY_ENV_VAR] = key
    return key, path, True


def load_encryption_key() -> str:
    """Load the configured encryption key from env or the configured env file."""
    from_env = os.environ.get(ENCRYPTION_KEY_ENV_VAR, "").strip()
    if from_env:
        return from_env

    path = _resolve_env_file_path()
    if path.exists():
        from_file = _extract_env_value(path.read_text(encoding="utf-8"), ENCRYPTION_KEY_ENV_VAR)
        if from_file:
            os.environ[ENCRYPTION_KEY_ENV_VAR] = from_file
            return from_file

    raise RuntimeError(
        f"{ENCRYPTION_KEY_ENV_VAR} is not configured. "
        "Run `hermione secrets ensure-key` once before storing encrypted values."
    )


def _get_fernet() -> Fernet:
    key = load_encryption_key()
    try:
        return Fernet(key.encode("utf-8"))
    except ValueError as exc:
        raise RuntimeError(f"{ENCRYPTION_KEY_ENV_VAR} is not a valid Fernet key") from exc


def encrypt_value(value: str) -> str:
    """Encrypt a plaintext value for storage."""
    return _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_value(ciphertext: str) -> str:
    """Decrypt a stored ciphertext value."""
    try:
        plaintext = _get_fernet().decrypt(ciphertext.encode("utf-8"))
    except InvalidToken as exc:
        raise RuntimeError(
            "Encrypted secret could not be decrypted with the configured key"
        ) from exc
    return plaintext.decode("utf-8")


def new_encrypted_secret(value: str) -> EncryptedSecret:
    """Build an ORM row for a plaintext secret."""
    return EncryptedSecret(ciphertext=encrypt_value(value))


async def create_encrypted_secret(
    value: str,
    *,
    session: AsyncSession | None = None,
) -> EncryptedSecret:
    """Persist an encrypted secret row."""
    secret = new_encrypted_secret(value)
    if session is not None:
        session.add(secret)
        await session.flush()
        return secret

    async with async_session() as managed_session:
        managed_session.add(secret)
        await managed_session.commit()
        await managed_session.refresh(secret)
        return secret


async def reveal_encrypted_secret(secret_id: uuid.UUID | None) -> str | None:
    """Return the plaintext value for a stored encrypted secret."""
    if secret_id is None:
        return None

    async with async_session() as session:
        result = await session.execute(
            select(EncryptedSecret.ciphertext).where(EncryptedSecret.id == secret_id)
        )
        ciphertext = result.scalar_one_or_none()

    if ciphertext is None:
        return None
    return decrypt_value(ciphertext)
