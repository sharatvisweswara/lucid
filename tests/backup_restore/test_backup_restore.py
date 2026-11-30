"""Focused safety/failure tests. Real containers are exercised by verify_roundtrip.py."""

import argparse
import hashlib
import importlib.util
import io
import json
import os
import tarfile
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[2] / "scripts/backup_restore/backup_restore.py"
spec = importlib.util.spec_from_file_location("backup_restore", MODULE)
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


def archive(tmp_path, *, mutate=None, manifest_mutate=None):
    files = {name: b"fixture" for name in br.PAYLOADS}
    manifest = {
        "format": 1,
        "checksums": {n: hashlib.sha256(v).hexdigest() for n, v in files.items()},
        "owner": {"uid": os.getuid(), "gid": os.getgid()},
    }
    if manifest_mutate:
        manifest_mutate(manifest)
    files["manifest.json"] = json.dumps(manifest).encode()
    entries = []
    for name, value in files.items():
        info = tarfile.TarInfo(name)
        info.mode = 0o600
        info.size = len(value)
        entries.append((info, value))
    if mutate:
        mutate(entries)
    path = tmp_path / "backup.tar"
    with tarfile.open(path, "w") as tar:
        for info, value in entries:
            tar.addfile(info, io.BytesIO(value))
    path.chmod(0o600)
    output = tmp_path / "output"
    output.mkdir()
    return path, output


def test_valid_archive_private_members(tmp_path):
    path, output = archive(tmp_path)
    assert br.unpack(path, output)["format"] == 1
    assert {p.name for p in output.iterdir()} == br.MEMBERS
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in output.iterdir())


@pytest.mark.parametrize(
    "mutation",
    [
        lambda e: e.pop(),
        lambda e: e.append(e[0]),
        lambda e: setattr(e[0][0], "name", "../escape"),
        lambda e: setattr(e[0][0], "name", "/absolute"),
        lambda e: setattr(e[0][0], "type", tarfile.SYMTYPE),
        lambda e: setattr(e[0][0], "type", tarfile.LNKTYPE),
        lambda e: setattr(e[0][0], "type", tarfile.DIRTYPE),
        lambda e: setattr(e[0][0], "mode", 0o644),
        lambda e: e.__setitem__(0, (e[0][0], b"changed")),
    ],
)
def test_reject_unsafe_missing_corrupt_components(tmp_path, mutation):
    path, output = archive(tmp_path, mutate=mutation)
    with pytest.raises(br.BackupError):
        br.unpack(path, output)
    assert not (tmp_path / "escape").exists()


@pytest.mark.parametrize(
    "mutation",
    [
        lambda m: m.update(format=2),
        lambda m: m["checksums"].pop("operator.env"),
        lambda m: m["owner"].update(uid=-1),
    ],
)
def test_reject_manifest_mismatch(tmp_path, mutation):
    path, output = archive(tmp_path, manifest_mutate=mutation)
    with pytest.raises(br.BackupError):
        br.unpack(path, output)


def test_reject_public_archive(tmp_path):
    path, output = archive(tmp_path)
    path.chmod(0o644)
    with pytest.raises(br.BackupError):
        br.unpack(path, output)


def test_atomic_pack_refuses_existing(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    for name in br.MEMBERS:
        br.write_private(work / name, b"fixture")
    output = tmp_path / "archive"
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        br.pack(work, output)
    assert output.read_bytes() == b"existing"
    assert not list(tmp_path.glob(".backup-*"))


def test_command_output_does_not_leak():
    with pytest.raises(br.BackupError) as exc:
        br.run(["sh", "-c", "echo synthetic-secret >&2; exit 2"])
    assert "synthetic-secret" not in str(exc.value)


def test_topology_is_isolated_and_ignores_source_commands():
    config = br.topology("trusted-image", "target_lucid_d4_test", "trusted-pg")
    assert config["networks"]["default"]["internal"] is True
    assert all("ports" not in s for s in config["services"].values())
    assert config["services"]["api"]["image"] == "trusted-image"
    assert "build" not in config["services"]["api"]


@pytest.mark.parametrize("kind", ["container", "volume", "network"])
def test_existing_project_any_resource_is_refused(monkeypatch, kind):
    monkeypatch.setattr(br, "run", lambda argv: b"existing" if argv[1] == kind else b"")
    with pytest.raises(br.BackupError):
        br.require_fresh_project("test-project")


@pytest.mark.parametrize(
    "scope_service", [None, "plaid-sandbox", "plaid-production", "scheduled-ai", "interactive-chat"]
)
@pytest.mark.parametrize("failed_command", ["stop", "exec"])
def test_backup_command_failure_resumes_source_and_cleans_temp(
    tmp_path, monkeypatch, failed_command, scope_service
):
    env = tmp_path / "operator.env"
    br.write_private(env, b"private")
    calls = []

    def fake(self, *args, **kwargs):
        calls.append(args)
        if args[0] == "config":
            return b"{}"
        if args[0] == "ps":
            return b"postgres\napi\nworker\n" + (
                f"{scope_service}\n".encode() if scope_service else b""
            )
        if args[0] == failed_command:
            raise br.BackupError("Injected command failure")
        return b""

    monkeypatch.setattr(br, "image_id", lambda _: "image")
    monkeypatch.setattr(br.Compose, "call", fake)
    args = argparse.Namespace(
        env=env,
        archive=tmp_path / "backup.tar",
        project="source-test",
        compose_file=["ignored"],
        image="image",
        database="test",
        db_user="lucid",
    )
    with pytest.raises(br.BackupError, match="Injected"):
        br.backup(args)
    expected = ("api", "worker", scope_service) if scope_service else ("api", "worker")
    assert ("start", *expected) in calls
    if scope_service:
        assert ("stop", "-t", "660", scope_service) in calls
    assert not list(tmp_path.glob(".lucid-backup-*"))
    assert not (tmp_path / "backup.tar").exists()


@pytest.mark.parametrize("cleanup_failure", [False, True])
def test_restore_failure_cleans_only_allocated_target(tmp_path, monkeypatch, cleanup_failure):
    path, _ = archive(tmp_path)
    target = tmp_path / "fresh"
    calls = []
    manifest = {
        "checksums": {},
        "proof": "proof",
        "app_image_id": "image",
        "postgres_image_id": "image",
    }

    def unpack(_archive, directory):
        for name in br.MEMBERS:
            br.write_private(directory / name, b"private")
        return manifest

    def fake(self, *args, **kwargs):
        calls.append(args)
        if args[0] == "up" or (args[0] == "down" and cleanup_failure):
            raise br.BackupError("Injected failure")
        return b""

    monkeypatch.setattr(br, "unpack", unpack)
    monkeypatch.setattr(br, "image_id", lambda _: "image")
    monkeypatch.setattr(br, "crypto", lambda *a, **k: {})
    monkeypatch.setattr(br, "require_fresh_project", lambda _: None)
    monkeypatch.setattr(br.Compose, "call", fake)
    args = argparse.Namespace(
        target=target,
        archive=path,
        project="fresh-test",
        database="test",
        image="image",
        postgres_image="pg",
        isolated_fresh_target=True,
    )
    with pytest.raises(br.BackupError):
        br.restore(args)
    assert ("down", "--volumes") in calls
    assert target.exists() == cleanup_failure
    assert not list(tmp_path.glob(".lucid-validate-*"))


def test_existing_target_refused_before_docker(tmp_path, monkeypatch):
    monkeypatch.setattr(br, "image_id", lambda _: pytest.fail("Must not touch Docker"))
    args = argparse.Namespace(target=tmp_path, isolated_fresh_target=True, database="test")
    with pytest.raises(br.BackupError, match="must not exist"):
        br.restore(args)


@pytest.mark.parametrize("kind", ["container", "volume", "network"])
def test_unlabeled_project_name_collision_is_refused(monkeypatch, kind):
    def fake(argv):
        return b"existing" if argv[1] == kind and argv[-1].startswith("name=") else b""

    monkeypatch.setattr(br, "run", fake)
    with pytest.raises(br.BackupError):
        br.require_fresh_project("test-project")


def test_key_failure_never_allocates_target(tmp_path, monkeypatch):
    path, _ = archive(tmp_path)
    target = tmp_path / "fresh"
    monkeypatch.setattr(br, "image_id", lambda _: "image")
    manifest = {
        "checksums": {},
        "proof": "bad",
        "app_image_id": "image",
        "postgres_image_id": "image",
    }
    monkeypatch.setattr(br, "unpack", lambda *_: manifest)

    def fail(*_a, **_k):
        raise br.BackupError("Key mismatch")

    monkeypatch.setattr(br, "crypto", fail)
    monkeypatch.setattr(
        br,
        "require_fresh_project",
        lambda _: pytest.fail("Key must be checked before inspecting target"),
    )
    args = argparse.Namespace(
        archive=path,
        target=target,
        project="fresh-test",
        database="test",
        image="image",
        postgres_image="pg",
        isolated_fresh_target=True,
    )
    with pytest.raises(br.BackupError, match="Key mismatch"):
        br.restore(args)
    assert not target.exists()


def test_archive_path_symlink_refused(tmp_path):
    path, output = archive(tmp_path)
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(br.BackupError):
        br.unpack(link, output)


def test_restore_topology_uses_only_parsed_settings_and_literal_values():
    config = br.topology(
        "trusted",
        "target_test",
        "pg",
        environment={
            "EMBEDDING_API_KEY": "literal$fixture",
            "LUCID_ENCRYPTION_KEY": "synthetic",
        },
    )
    for service in ("api", "worker"):
        assert "env_file" not in config["services"][service]
        values = config["services"][service]["environment"]
        assert values["EMBEDDING_API_KEY"] == "literal$$fixture"
        assert values["LUCID_API_HOST"] == "0.0.0.0"


@pytest.mark.parametrize("name", sorted(br.MEMBERS))
@pytest.mark.parametrize("failure", ["missing", "corrupt"])
def test_every_archive_component_is_required_and_checked(tmp_path, name, failure):
    def mutate(entries):
        if failure == "missing":
            entries[:] = [(info, value) for info, value in entries if info.name != name]
        else:
            entries[:] = [
                (info, b"x" * len(value) if info.name == name else value)
                for info, value in entries
            ]

    path, output = archive(tmp_path, mutate=mutate)
    with pytest.raises(br.BackupError):
        br.unpack(path, output)


def test_restore_requires_explicit_isolation_before_accessing_target():
    with pytest.raises(br.BackupError, match="isolated-fresh-target"):
        br.restore(argparse.Namespace(isolated_fresh_target=False))


@pytest.mark.parametrize("optimize", [False, True])
def test_offline_helper_binds_payload_and_ignores_unknown_env(optimize):
    import subprocess
    import sys

    from cryptography.fernet import Fernet

    payload = {
        "env": "LUCID_ENCRYPTION_KEY="
        + Fernet.generate_key().decode()
        + "\nPYTHONSTARTUP=/must-not-execute\n",
        "checksums": {"fixture": "original"},
    }
    command = [sys.executable] + (["-O"] if optimize else []) + ["-c", br.CRYPTO]
    isolated_env = {"PYTHONPATH": str(MODULE.parents[2] / "src"), "LUCID_ENV_FILE": os.devnull}
    positive = subprocess.run(
        command, input=json.dumps(payload).encode(), capture_output=True, env=isolated_env
    )
    assert positive.returncode == 0
    verified = json.loads(positive.stdout)
    assert "PYTHONSTARTUP" not in verified["environment"]
    payload["proof"] = verified["proof"]
    payload["checksums"]["fixture"] = "tampered"
    negative = subprocess.run(
        command, input=json.dumps(payload).encode(), capture_output=True, env=isolated_env
    )
    assert negative.returncode == 42
    assert negative.stdout == negative.stderr == b""


def test_backup_rejects_nonprimary_env_group_before_docker(tmp_path, monkeypatch):
    env = tmp_path / "operator.env"
    br.write_private(env, b"private")
    monkeypatch.setattr(br.os, "getgid", lambda: env.stat().st_gid + 1)
    monkeypatch.setattr(br, "image_id", lambda _: pytest.fail("Must reject before Docker"))
    monkeypatch.setattr(br, "Compose", lambda *_: pytest.fail("Must reject before Compose"))
    with pytest.raises(br.BackupError, match="primary GID.*chgrp"):
        br.backup(argparse.Namespace(env=env))
    assert env.read_bytes() == b"private"
    assert not list(tmp_path.glob(".lucid-backup-*"))


def test_restore_streams_dump_without_unbounded_reads(tmp_path, monkeypatch):
    target = tmp_path / "fresh"
    original_open = Path.open
    reads = []
    restored_digest = hashlib.sha256()
    expected_digest = hashlib.sha256()
    block = b"synthetic-dump-block" * 4096
    manifest = {
        "checksums": {},
        "proof": "proof",
        "app_image_id": "image",
        "postgres_image_id": "image",
        "schema": "fixture-schema",
    }

    class BoundedReader:
        def __init__(self, stream, path):
            self.stream = stream
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def read(self, size=-1):
            assert 0 < size <= 1024 * 1024, "Database dump read must be bounded"
            result = self.stream.read(size)
            reads.append((self.path, size, len(result)))
            return result

    def guarded_open(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        if path.name == "database.dump" and mode == "rb":
            return BoundedReader(stream, path)
        return stream

    def unpack(_archive, directory):
        for name in br.MEMBERS - {"database.dump"}:
            br.write_private(directory / name, b"private")
        with original_open(directory / "database.dump", "xb") as stream:
            for _ in range(48):
                stream.write(block)
                expected_digest.update(block)
        return manifest

    def fake_compose(self, *args, **kwargs):
        if "pg_restore" in args:
            # Exercise the actual restored file stream supplied to the command.
            for chunk in iter(lambda: kwargs["data"].read(64 * 1024), b""):
                restored_digest.update(chunk)
        if "psql" in args and b"SELECT version_num" in kwargs.get("data", b""):
            return b"fixture-schema"
        return b""

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr(br, "unpack", unpack)
    monkeypatch.setattr(br, "image_id", lambda _: "image")
    monkeypatch.setattr(br, "crypto", lambda *a, **k: {})
    monkeypatch.setattr(br, "require_fresh_project", lambda _: None)
    monkeypatch.setattr(br.Compose, "call", fake_compose)
    br.restore(
        argparse.Namespace(
            target=target,
            archive=tmp_path / "fixture.tar",
            project="fresh-test",
            database="target_test",
            image="image",
            postgres_image="pg",
            isolated_fresh_target=True,
        )
    )
    assert restored_digest.digest() == expected_digest.digest()
    staging_reads = [length for path, _size, length in reads if path.parent != target and length]
    assert len(staging_reads) > 1
    assert sum(staging_reads) == len(block) * 48
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in target.iterdir())


def run_offline_helper(payload):
    import subprocess
    import sys

    return subprocess.run(
        [sys.executable, "-c", br.CRYPTO],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env={"PYTHONPATH": str(MODULE.parents[2] / "src"), "LUCID_ENV_FILE": os.devnull},
    )


@pytest.fixture
def cors_payload():
    from cryptography.fernet import Fernet

    values = {
        "LUCID_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "CORS_ORIGINS": '["http://127.0.0.1:4173", "tauri://localhost"]',
        "EMBEDDING_API_KEY": "synthetic-private-key-with$literal[brackets]",
        "IMAP_TLS": "true",
        "PYTHONSTARTUP": "/arbitrary-hook-must-not-run",
        "UNRELATED_SECRET": "synthetic-unrelated-private-value",
    }
    return {
        "env": "\n".join(f"{name}={value}" for name, value in values.items()),
        "runtime_envs": [values.copy(), values.copy()],
        "checksums": {"fixture": "cors-json"},
    }


@pytest.mark.parametrize("quote", ["", "'"])
def test_offline_helper_complex_settings_match_native_env_and_remain_reusable(cors_payload, quote):
    import subprocess
    import sys

    origins = ["http://127.0.0.1:4173", "tauri://localhost"]
    raw_json = json.dumps(origins)
    cors_payload["env"] = cors_payload["env"].replace(
        "CORS_ORIGINS=" + raw_json, "CORS_ORIGINS=" + quote + raw_json + quote
    )
    # Equivalent JSON formatting in real Config.Env must compare by validated value.
    cors_payload["runtime_envs"][1]["CORS_ORIGINS"] = json.dumps(origins, separators=(",", ":"))
    result = run_offline_helper(cors_payload)
    assert result.returncode == 0
    assert result.stderr == b""
    validated = json.loads(result.stdout)
    restored = validated["environment"]
    assert json.loads(restored["CORS_ORIGINS"]) == origins
    assert restored["EMBEDDING_API_KEY"] == cors_payload["runtime_envs"][0]["EMBEDDING_API_KEY"]
    assert "PYTHONSTARTUP" not in restored and "UNRELATED_SECRET" not in restored
    assert b"synthetic-unrelated-private-value" not in result.stdout

    # Load the emitted values through the application's actual env Settings source.
    native = subprocess.run(
        [
            sys.executable,
            "-c",
            "from lucid.config import settings; print(settings.model_dump_json())",
        ],
        capture_output=True,
        env={
            **restored,
            "PYTHONPATH": str(MODULE.parents[2] / "src"),
            "LUCID_ENV_FILE": os.devnull,
        },
    )
    assert native.returncode == 0
    actual = json.loads(native.stdout)
    source_values = {
        key: value
        for key, value in cors_payload["runtime_envs"][0].items()
        if key not in {"PYTHONSTARTUP", "UNRELATED_SECRET"}
    }
    native_source = subprocess.run(
        [
            sys.executable,
            "-c",
            "from lucid.config import settings; print(settings.model_dump_json())",
        ],
        capture_output=True,
        env={
            **source_values,
            "PYTHONPATH": str(MODULE.parents[2] / "src"),
            "LUCID_ENV_FILE": os.devnull,
        },
    )
    assert native_source.returncode == 0
    assert actual == json.loads(native_source.stdout)
    assert actual["cors_origins"] == origins
    assert actual["imap_tls"] is True
    assert actual["embedding_api_key"] == restored["EMBEDDING_API_KEY"]

    # A later backup/restore must accept its own emitted environment and original proof.
    second_payload = {
        "env": "\n".join(f"{k}={v}" for k, v in restored.items()),
        "runtime_envs": [restored],
        "checksums": cors_payload["checksums"],
        "proof": validated["proof"],
    }
    again = run_offline_helper(second_payload)
    assert again.returncode == 0
    assert again.stderr == b""
    assert json.loads(again.stdout)["environment"] == restored


@pytest.mark.parametrize("where", ["operator", "runtime"])
@pytest.mark.parametrize(
    "invalid",
    [
        '["synthetic-private-invalid-origin"',
        '{"origin":"synthetic-private-invalid-origin"}',
        '"synthetic-private-invalid-origin"',
        "null",
        "[123]",
        "[{}]",
        "",
    ],
)
def test_offline_helper_rejects_invalid_complex_settings_without_secret_output(
    cors_payload, where, invalid
):
    if where == "operator":
        lines = cors_payload["env"].splitlines()
        cors_payload["env"] = "\n".join(
            "CORS_ORIGINS=" + invalid if line.startswith("CORS_ORIGINS=") else line
            for line in lines
        )
    else:
        cors_payload["runtime_envs"][1]["CORS_ORIGINS"] = invalid
    result = run_offline_helper(cors_payload)
    assert result.returncode == 42
    assert result.stdout == result.stderr == b""


def test_offline_helper_rejects_different_valid_runtime_cors(cors_payload):
    cors_payload["runtime_envs"][1]["CORS_ORIGINS"] = '["https://different.invalid"]'
    result = run_offline_helper(cors_payload)
    assert result.returncode == 42
    assert result.stdout == result.stderr == b""


def test_offline_helper_preserves_typed_pilot_document_ids(cors_payload):
    identifiers = ["00000000-0000-4000-8000-000000000017"]
    fields = {
        "ASSOCIATIONS_ENABLED": "true",
        "ASSOCIATION_PILOT_DOCUMENTS": json.dumps(identifiers),
    }
    cors_payload["env"] += "\n" + "\n".join(f"{key}={value}" for key, value in fields.items())
    for runtime in cors_payload["runtime_envs"]:
        runtime.update(fields)
    result = run_offline_helper(cors_payload)
    assert result.returncode == 0
    validated = json.loads(result.stdout)
    restored = validated["environment"]
    assert json.loads(restored["ASSOCIATION_PILOT_DOCUMENTS"]) == identifiers
    again = run_offline_helper(
        {
            "env": "\n".join(f"{key}={value}" for key, value in restored.items()),
            "runtime_envs": [restored],
            "checksums": cors_payload["checksums"],
            "proof": validated["proof"],
        }
    )
    assert again.returncode == 0
    assert json.loads(again.stdout)["environment"] == restored


def test_offline_helper_round_trips_plaid_aliases_and_rejects_runtime_drift(cors_payload):
    import secrets

    fields = {
        "LUCID_PLAID_CLIENT_ID": secrets.token_hex(8),
        "LUCID_PLAID_SECRET": secrets.token_hex(16),
        "LUCID_PLAID_ENVIRONMENT": "production",
        "LUCID_PLAID_REDIRECT_URI": "https://fixture.invalid/api/streams/plaid/browser/enroll",
    }
    ignored = {"PLAID_SECRET": "ignored-fixture"}
    cors_payload["env"] += "\n" + "\n".join(f"{k}={v}" for k, v in (fields | ignored).items())
    for runtime in cors_payload["runtime_envs"]:
        runtime.update(fields)
    result = run_offline_helper(cors_payload)
    assert result.returncode == 0 and not result.stderr
    validated = json.loads(result.stdout)
    restored = validated["environment"]
    assert all(restored.get(k) == v for k, v in fields.items())
    assert not (ignored.keys() & restored.keys())
    again = run_offline_helper(
        {
            "env": "\n".join(f"{k}={v}" for k, v in restored.items()),
            "runtime_envs": [restored],
            "checksums": cors_payload["checksums"],
            "proof": validated["proof"],
        }
    )
    assert again.returncode == 0 and not again.stderr
    assert json.loads(again.stdout)["environment"] == restored
    for key in fields:
        changed = "sandbox" if key.endswith("ENVIRONMENT") else "different"
        runtime = cors_payload["runtime_envs"][0] | {key: changed}
        failure = run_offline_helper(dict(cors_payload, runtime_envs=[runtime]))
        assert failure.returncode == 42 and failure.stdout == failure.stderr == b""
