#!/usr/bin/env python3
"""Private offline backups and deliberately isolated fresh restores (Python 3.11+)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

MEMBERS = {"database.dump", "operator.env", "deployment.json", "manifest.json"}
PAYLOADS = MEMBERS - {"manifest.json"}
# This program runs only in an explicitly operator-selected, already local image.
CRYPTO = r"""
import io, json, sys
from importlib.metadata import version
from cryptography.fernet import Fernet
from dotenv import dotenv_values
try:
    data = json.load(sys.stdin)
    values = dotenv_values(stream=io.StringIO(data['env']), interpolate=False)
    key = values.get('LUCID_ENCRYPTION_KEY')
    if not key or '${' in data['env']:
        raise ValueError('missing key or interpolation')
    f = Fernet(key.encode('ascii'))
    from lucid.config import Settings
    from pydantic_settings.sources import InitSettingsSource
    decoder = InitSettingsSource(Settings, {})

    # Use the same environment names for the application's input and restored configuration.
    env_names = {name: (field.validation_alias or name).upper()
                 for name, field in Settings.model_fields.items()}

    def parse_settings(raw):
        normalized = {}
        by_name = {key.upper(): value for key, value in raw.items()}
        for name, env_name in env_names.items():
            if env_name not in by_name:
                continue
            value = by_name[env_name]
            field = Settings.model_fields[name]
            if isinstance(value, str) and decoder.field_is_complex(field):
                value = decoder.decode_complex_value(name, field, value)
            normalized[field.validation_alias or name] = value
        return Settings(_env_file=None, **normalized).model_dump(mode="json")

    expected = parse_settings(values)
    for runtime in data.get('runtime_envs', []):
        actual = parse_settings(runtime)
        if any(actual[k] != v for k, v in expected.items()
               if k != 'database_url'):
            raise ValueError('runtime config mismatch')
    for token in data.get('ciphertexts', []):
        f.decrypt(token.encode())
    binding = json.dumps(data['checksums'], sort_keys=True).encode()
    if 'proof' in data:
        if f.decrypt(data['proof'].encode()) != binding:
            raise ValueError('key binding mismatch')
    environment = {env_names[k]: json.dumps(v) if isinstance(v, (list, dict)) else str(v)
                   for k, v in expected.items() if v is not None}
    print(json.dumps({'app_version': version('lucid'),
                      'proof': f.encrypt(binding).decode(), 'environment': environment}))
except Exception:
    sys.exit(42)
"""
RECONCILE = """
BEGIN;
UPDATE procrastinate_jobs SET status='failed', worker_id=NULL, abort_requested=false
 WHERE status IN ('doing', 'aborting');
DELETE FROM procrastinate_workers;
UPDATE documents SET status='failed', error_message='Interrupted at backup; review and reprocess.'
 WHERE status='processing';
UPDATE intelligence_sessions SET status='failed', error='Interrupted at backup; rerun explicitly.'
 WHERE status='processing';
CREATE TEMP TABLE interrupted_turns ON COMMIT DROP AS
 SELECT id FROM chat_turns WHERE status IN ('running','cancel_requested');
DO $restore$
BEGIN
 IF to_regclass('public.ai_schedules') IS NOT NULL THEN
   -- The backup cannot establish whether further model calls happened at the source.
   UPDATE ai_schedules SET enabled=false, next_due_at=NULL
    WHERE enabled OR next_due_at IS NOT NULL;
   INSERT INTO interrupted_turns SELECT t.id FROM chat_turns t
    WHERE t.status='queued' AND EXISTS (SELECT 1 FROM scheduled_ai_runs r
                                         WHERE r.conversation_id=t.conversation_id);
   UPDATE scheduled_ai_attempts SET status='interrupted', finished_at=now(),
     error_code=CASE WHEN dispatched_at IS NULL THEN 'backup_interrupted'
                     ELSE 'model_outcome_unknown' END WHERE status IN ('queued','running');
   WITH interrupted AS (
     UPDATE scheduled_ai_runs r SET status='interrupted',
        error_code=coalesce((SELECT a.error_code FROM scheduled_ai_attempts a
                              WHERE a.run_id=r.id AND a.number=r.attempt), 'backup_interrupted')
      WHERE r.status IN ('queued','running') RETURNING r.id
   )
   INSERT INTO activity_events(run_id,category,status,stage,title,message,counts)
    SELECT id::text,'scheduled_ai','interrupted','result','Scheduled AI',
           'Scheduled AI run interrupted at restore.','{}'::jsonb FROM interrupted;
   PERFORM procrastinate_cancel_job_v1(id,false,false) FROM procrastinate_jobs
     WHERE status='todo' AND ((queue_name='scheduled-ai-execution' AND
       task_name IN ('run_scheduled_ai','run_scheduled_followup')) OR
       (queue_name='scheduled-ai-dispatch' AND task_name='schedule_ai_tick'));
 END IF;
END $restore$;
INSERT INTO chat_turn_events(turn_id, sequence, event, payload)
 SELECT id, event_sequence+1, 'message_failed',
 '{"error_code":"backup_interrupted","error":"Interrupted at backup; retry explicitly."}'::jsonb
 FROM chat_turns WHERE id IN (SELECT id FROM interrupted_turns);
UPDATE chat_messages SET status='failed', error='Interrupted at backup; retry explicitly.'
 WHERE id IN (SELECT assistant_message_id FROM chat_turns
              WHERE id IN (SELECT id FROM interrupted_turns));
UPDATE chat_conversations SET status='failed'
 WHERE id IN (SELECT conversation_id FROM chat_turns
              WHERE id IN (SELECT id FROM interrupted_turns));
UPDATE chat_turns SET status='failed', phase='failed', error_code='backup_interrupted',
 error='Interrupted at backup; retry explicitly.', finished_at=now(), updated_at=now(),
 event_sequence=event_sequence+1 WHERE id IN (SELECT id FROM interrupted_turns);
COMMIT;
"""


class BackupError(RuntimeError):
    pass


def run(argv, *, data=None, output=None):
    """Never print subprocess stderr/argv: both can contain private configuration."""
    try:
        kwargs = {"stdin": data} if hasattr(data, "read") else {"input": data}
        result = subprocess.run(
            argv, **kwargs, stdout=output or subprocess.PIPE, stderr=subprocess.PIPE, check=True
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise BackupError(
            f"Command failed ({Path(argv[0]).name}); private output suppressed"
        ) from exc
    return result.stdout


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_private(path, data):
    with path.open("xb") as stream:
        os.chmod(path, 0o600)
        stream.write(data)


def copy_private(source, target):
    """Copy payloads with bounded memory into an exclusively created private file."""
    with source.open("rb") as input_stream, target.open("xb") as output_stream:
        os.chmod(target, 0o600)
        shutil.copyfileobj(input_stream, output_stream, length=1024 * 1024)


def image_id(image):
    return run(["docker", "image", "inspect", image, "--format", "{{.Id}}"]).decode().strip()


def crypto(image, env, checksums, **extra):
    payload = {"env": env.read_text(), "checksums": checksums, **extra}
    try:
        result = run(
            [
                "docker",
                "run",
                "--rm",
                "--pull=never",
                "--network",
                "none",
                "-i",
                "--entrypoint",
                "/app/.venv/bin/python",
                image,
                "-c",
                CRYPTO,
            ],
            data=json.dumps(payload).encode(),
        )
    except BackupError as exc:
        raise BackupError(
            "Offline key/config validation failed: missing/mismatched key, "
            "runtime config mismatch, or unreadable encrypted material"
        ) from exc
    return json.loads(result)


class Compose:
    def __init__(self, project, files):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,62}", project):
            raise BackupError("Invalid explicit Compose project name")
        self.project = project
        self.prefix = ["docker", "compose", "-p", project]
        for path in files:
            self.prefix += ["-f", str(Path(path).resolve())]

    def call(self, *args, **kwargs):
        return run(self.prefix + list(args), **kwargs)

    def sql(self, database, sql, user="lucid"):
        return (
            self.call(
                "exec",
                "-T",
                "postgres",
                "psql",
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                user,
                "-d",
                database,
                "-At",
                data=sql.encode(),
            )
            .decode()
            .strip()
        )


def private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise BackupError("Operator env/archive must be a regular private file (0600)")
    if info.st_uid != os.getuid():
        raise BackupError("Run as the owner of the private file")
    return info


def pack(directory, archive):
    # Hard-link publication is atomic and refuses an existing output, including symlinks.
    fd, name = tempfile.mkstemp(prefix=".backup-", dir=archive.parent)
    os.close(fd)
    try:
        with tarfile.open(name, "w") as tar:
            for member in sorted(MEMBERS):
                tar.add(directory / member, arcname=member, recursive=False)
        os.link(name, archive)
    finally:
        os.unlink(name)


def unpack(archive, directory):
    private_file(archive)
    try:
        with tarfile.open(archive, "r:") as tar:
            members = tar.getmembers()
            if len(members) != len(MEMBERS) or {m.name for m in members} != MEMBERS:
                raise BackupError("Archive has missing, duplicate, or unexpected components")
            for member in members:
                if not member.isfile() or member.mode != 0o600 or member.size < 1:
                    raise BackupError("Archive component type/mode/size is unsafe")
                # Never use extract/extractall, even after checking names.
                with (
                    tar.extractfile(member) as source,
                    (directory / member.name).open("xb") as target,
                ):
                    os.chmod(target.name, 0o600)
                    shutil.copyfileobj(source, target)
        manifest = json.loads((directory / "manifest.json").read_text())
        if manifest["format"] != 1 or set(manifest["checksums"]) != PAYLOADS:
            raise BackupError("Unsupported manifest")
        if any(
            digest(directory / name) != checksum
            for name, checksum in manifest["checksums"].items()
        ):
            raise BackupError("Archive checksum mismatch")
        if manifest["owner"] != {"uid": os.getuid(), "gid": os.getgid()}:
            raise BackupError(
                "Restore requires the original operator UID/GID; remap offline first"
            )
        return manifest
    except (tarfile.TarError, ValueError, KeyError, TypeError) as exc:
        raise BackupError("Invalid backup archive or manifest") from exc


def backup(args):
    env = Path(args.env).resolve()
    info = private_file(env)
    if info.st_gid != os.getgid():
        raise BackupError(
            "Operator env group must match your primary GID; change its group with chgrp, "
            "or run with the file's group as your primary GID before backup"
        )
    archive = Path(args.archive).absolute()
    if archive.exists() or archive.is_symlink():
        raise BackupError("Backup output already exists")
    compose = Compose(args.project, args.compose_file)
    image = image_id(args.image)
    # Config is captured inertly for provenance, never used as a restore command.
    deployment = json.loads(compose.call("config", "--format", "json"))
    running = compose.call("ps", "--status", "running", "--services").decode().split()
    resume = [
        service
        for service in (
            "api",
            "worker",
            "plaid-sandbox",
            "plaid-production",
            "scheduled-ai",
            "interactive-chat",
        )
        if service in running
    ]
    if "postgres" not in running:
        raise BackupError("Source Postgres must already be running")
    with tempfile.TemporaryDirectory(prefix=".lucid-backup-", dir=archive.parent) as temp:
        work = Path(temp)
        write_private(work / "operator.env", env.read_bytes())
        write_private(work / "deployment.json", json.dumps(deployment).encode())
        try:
            scoped = [
                service
                for service in resume
                if service.startswith("plaid-") or service in {"scheduled-ai", "interactive-chat"}
            ]
            if scoped:
                compose.call("stop", "-t", "660", *scoped)
            ordinary = [service for service in resume if service not in scoped]
            if ordinary:
                compose.call("stop", "-t", "60", *ordinary)
            active = compose.sql(
                args.database,
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname=current_database() AND pid<>pg_backend_pid();",
                args.db_user,
            )
            if active != "0":
                raise BackupError("Other DB clients remain; quiesce all writers before backup")
            schema = compose.sql(
                args.database, "SELECT version_num FROM alembic_version;", args.db_user
            )
            pg_version = compose.sql(args.database, "SHOW server_version;", args.db_user)
            ciphertexts = compose.sql(
                args.database, "SELECT ciphertext FROM encrypted_secrets;", args.db_user
            ).splitlines()
            runtime_envs = []
            # Check actual containers, including stopped workers, rather than current file config.
            source_services = ["api", "worker"]
            source_services.extend(scoped)
            for service in source_services:
                container = compose.call("ps", "-a", "-q", service).decode().strip()
                if not container or "\n" in container:
                    raise BackupError("Source needs exactly one created API and worker container")
                actual = run(["docker", "inspect", container, "--format", "{{.Image}}"])
                if actual.decode().strip() != image:
                    raise BackupError("Selected image differs from source backend image")
                entries = json.loads(
                    run(["docker", "inspect", container, "--format", "{{json .Config.Env}}"])
                )
                runtime_envs.append(dict(entry.split("=", 1) for entry in entries))
            with (work / "database.dump").open("xb") as output:
                os.chmod(output.name, 0o600)
                compose.call(
                    "exec",
                    "-T",
                    "postgres",
                    "pg_dump",
                    "-U",
                    args.db_user,
                    "-d",
                    args.database,
                    "-Fc",
                    "--no-owner",
                    "--no-acl",
                    output=output,
                )
            checksums = {name: digest(work / name) for name in PAYLOADS}
            verified = crypto(
                image,
                work / "operator.env",
                checksums,
                ciphertexts=ciphertexts,
                runtime_envs=runtime_envs,
            )
            manifest = {
                "format": 1,
                "created_at": datetime.now(UTC).isoformat(),
                "checksums": checksums,
                "app_version": verified["app_version"],
                "proof": verified["proof"],
                "app_image_id": image,
                "schema": schema,
                "postgres_version": pg_version,
                "postgres_image_id": image_id(
                    compose.call("images", "-q", "postgres").decode().strip()
                ),
                "owner": {"uid": info.st_uid, "gid": info.st_gid},
                "queue_policy": "ordinary-pending-preserved; schedules-disarmed",
            }
            write_private(work / "manifest.json", json.dumps(manifest, indent=2).encode())
            pack(work, archive)
        finally:
            if resume:
                compose.call("start", *resume)
    print("Backup complete; private archive created (contains secrets).")


def require_fresh_project(project):
    for resource in ("container", "volume", "network"):
        # Include stopped containers and also unlabeled names; Compose can otherwise
        # adopt an existing volume whose name matches its generated volume name.
        prefix = ["docker", resource, "ls"] + (["-a"] if resource == "container" else [])
        for selector in (f"label=com.docker.compose.project={project}", f"name={project}"):
            if run(prefix + ["-q", "--filter", selector]).strip():
                raise BackupError(
                    "Target project/name already has resources; choose an unused project"
                )


def topology(image, database, postgres_image, environment=None):
    password = secrets.token_urlsafe(32)
    db_url = f"postgresql+psycopg://lucid:{password}@postgres:5432/{database}"
    # Source acceptance fixture may use env_file; actual restore uses only the
    # known Settings allowlist parsed offline, never arbitrary archived env keys.
    if environment is None:
        backend_env = {"env_file": ["./operator.env"]}
        configured = {}
    else:
        backend_env = {}
        # Compose interpolates JSON string values too. Escape literal dollar signs.
        configured = {k: v.replace("$", "$$") for k, v in environment.items()}
    backend = {
        "image": image,
        **backend_env,
        "environment": {**configured, "DATABASE_URL": db_url, "LUCID_API_HOST": "0.0.0.0"},
        "restart": "no",
    }
    return {
        "services": {
            "postgres": {
                "image": postgres_image,
                "environment": {
                    "POSTGRES_USER": "lucid",
                    "POSTGRES_PASSWORD": password,
                    "POSTGRES_DB": database,
                },
                "volumes": ["postgres-data:/var/lib/postgresql/data"],
                "healthcheck": {
                    "test": ["CMD-SHELL", f"pg_isready -U lucid -d {database}"],
                    "interval": "1s",
                    "timeout": "3s",
                    "retries": 60,
                },
            },
            "api": {**backend, "command": ["sh", "/app/scripts/docker/start-api.sh"]},
            "worker": {**backend, "command": ["sh", "/app/scripts/docker/start-worker.sh"]},
        },
        "volumes": {"postgres-data": {}},
        "networks": {"default": {"internal": True}},
    }


def restore(args):
    if not args.isolated_fresh_target:
        raise BackupError("Restore requires --isolated-fresh-target")
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,62}", args.database):
        raise BackupError("Invalid target database name")
    target = Path(args.target).absolute()
    if target.exists() or target.is_symlink():
        raise BackupError("Target directory must not exist")
    compose = Compose(args.project, [target / "compose.json"])
    image = image_id(args.image)  # Explicitly trusted local image, never archive-selected.
    with tempfile.TemporaryDirectory(prefix=".lucid-validate-", dir=target.parent) as temp:
        work = Path(temp)
        manifest = unpack(Path(args.archive), work)
        postgres_image = image_id(args.postgres_image)
        if postgres_image != manifest["postgres_image_id"]:
            raise BackupError("Baseline restore requires the backed-up Postgres image")
        if image != manifest["app_image_id"]:
            raise BackupError("Baseline restore requires the exact backed-up app image")
        validated = crypto(
            image, work / "operator.env", manifest["checksums"], proof=manifest["proof"]
        )
        require_fresh_project(args.project)
        target.mkdir(mode=0o700)  # Atomic fresh-directory claim; never reuse existing files.
        allocated = False
        try:
            for name in MEMBERS:
                copy_private(work / name, target / name)
            write_private(
                target / "compose.json",
                json.dumps(
                    topology(
                        image,
                        args.database,
                        postgres_image,
                        environment=validated.get("environment", {}),
                    )
                ).encode(),
            )
            allocated = True
            compose.call(
                "up",
                "-d",
                "--no-build",
                "--pull",
                "never",
                "--wait",
                "--wait-timeout",
                "90",
                "postgres",
            )
            with (target / "database.dump").open("rb") as dump:
                compose.call(
                    "exec",
                    "-T",
                    "postgres",
                    "pg_restore",
                    "-U",
                    "lucid",
                    "-d",
                    args.database,
                    "--single-transaction",
                    "--exit-on-error",
                    "--no-owner",
                    "--no-acl",
                    data=dump,
                )
            schema = compose.sql(args.database, "SELECT version_num FROM alembic_version;")
            if schema != manifest["schema"]:
                raise BackupError("Restored schema does not match manifest")
            ciphertexts = compose.sql(
                args.database, "SELECT ciphertext FROM encrypted_secrets;"
            ).splitlines()
            crypto(
                image,
                target / "operator.env",
                manifest["checksums"],
                proof=manifest["proof"],
                ciphertexts=ciphertexts,
            )
            compose.sql(args.database, RECONCILE)
        except BaseException:
            if allocated:
                try:
                    compose.call("down", "--volumes")
                except BackupError as exc:
                    raise BackupError(
                        "Restore failed; cleanup failed: retain target and remove "
                        "ONLY its project resources manually"
                    ) from exc
            shutil.rmtree(target)
            raise
    print("Restore complete in isolated project; API/worker remain stopped. Review before resume.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    create = sub.add_parser("backup")
    create.add_argument("--env", required=True)
    create.add_argument("--compose-file", action="append", required=True)
    create.add_argument("--db-user", default="lucid")
    recover = sub.add_parser("restore")
    recover.add_argument("--target", required=True)
    recover.add_argument("--postgres-image", default="pgvector/pgvector:pg17")
    recover.add_argument("--isolated-fresh-target", action="store_true")
    for command in (create, recover):
        command.add_argument("--archive", required=True)
        command.add_argument("--project", required=True)
        command.add_argument("--database", required=True)
        command.add_argument("--image", required=True)
    args = parser.parse_args()
    # Turn SIGTERM into an exception so finally/cleanup also run on normal termination.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        (backup if args.operation == "backup" else restore)(args)
    except (BackupError, OSError) as exc:
        print(f"Backup/restore failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
