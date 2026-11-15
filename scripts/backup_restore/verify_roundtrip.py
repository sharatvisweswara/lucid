#!/usr/bin/env python3
"""Disposable D4 baseline acceptance. No published ports, providers, or source polling."""

import argparse
import io
import json
import os
import secrets
import shutil
import tarfile
import tempfile
from pathlib import Path

import backup_restore as br


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    image = br.image_id(args.image)
    suffix = secrets.token_hex(5)
    source_name = f"hermione-d4-source-{suffix}"
    target_name = f"hermione-d4-target-{suffix}"
    database = "source_hermione_d4_test"
    fixture = Path(__file__).with_name("roundtrip_fixture.py").read_bytes()
    with tempfile.TemporaryDirectory(prefix="hermione-d4-test-") as temp:
        root = Path(temp)
        source_dir = root / "source"
        source_dir.mkdir(mode=0o700)
        key = br.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--pull=never",
                "--entrypoint",
                "/app/.venv/bin/python",
                image,
                "-c",
                "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())",
            ]
        )
        br.write_private(
            source_dir / "operator.env",
            b"HERMIONE_ENCRYPTION_KEY=" + key + b"EMBEDDING_BASE_URL=http://127.0.0.1:9/v1\n"
            b"LLM_OLLAMA_BASE_URL=http://127.0.0.1:9/v1\n",
        )
        config = br.topology(image, database, "pgvector/pgvector:pg17")
        # Use actual long-lived source API and a source worker that listens only on an empty queue.
        config["services"]["worker"]["command"] = [
            "/app/.venv/bin/python",
            "-c",
            "import asyncio; from hermione.workers import app; "
            'exec("async def run():\\n async with app.open_async():\\n  '
            "await app.run_worker_async(queues=['d4-idle'])\"); asyncio.run(run())",
        ]
        br.write_private(source_dir / "compose.json", json.dumps(config).encode())
        source = br.Compose(source_name, [source_dir / "compose.json"])
        target_dir = root / "restored"
        target = br.Compose(target_name, [target_dir / "compose.json"])
        archive = root / "private-backup.tar"
        try:
            source.call("up", "-d", "--no-build", "--pull", "never", "--wait", "postgres")
            source.call("run", "--rm", "--no-deps", "-T", "api", "/app/.venv/bin/hermione-migrate")
            source.call("up", "-d", "--no-build", "--pull", "never", "api", "worker")
            print(
                source.call(
                    "exec", "-T", "api", "/app/.venv/bin/python", "-", "seed", data=fixture
                )
                .decode()
                .strip(),
                flush=True,
            )
            original_env = (source_dir / "operator.env").read_bytes()
            wrong_source = original_env.decode().splitlines()
            wrong_source[0] = (
                "HERMIONE_ENCRYPTION_KEY=" + "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
            )
            (source_dir / "operator.env").write_text("\n".join(wrong_source) + "\n")
            try:
                try:
                    br.backup(
                        argparse.Namespace(
                            env=source_dir / "operator.env",
                            archive=archive,
                            project=source_name,
                            compose_file=[source_dir / "compose.json"],
                            db_user="hermione",
                            database=database,
                            image=image,
                        )
                    )
                except br.BackupError:
                    assert not archive.exists()
                    assert not list(root.glob(".hermione-backup-*"))
                    assert set(
                        source.call("ps", "--status", "running", "--services").decode().split()
                    ) == {"postgres", "api", "worker"}
                else:
                    raise AssertionError("Mismatched source key accepted")
            finally:
                (source_dir / "operator.env").write_bytes(original_env)
            print(
                "PASS backup source key mismatch rejected, private staging removed, "
                "original API/worker resumed.",
                flush=True,
            )
            br.backup(
                argparse.Namespace(
                    env=source_dir / "operator.env",
                    archive=archive,
                    project=source_name,
                    compose_file=[source_dir / "compose.json"],
                    db_user="hermione",
                    database=database,
                    image=image,
                )
            )
            assert set(
                source.call("ps", "--status", "running", "--services").decode().split()
            ) == {"postgres", "api", "worker"}
            print("PASS source API/worker resumed after backup.", flush=True)
            # Remove original source and key/config: restore must not depend on source state.
            source.call("down", "--volumes")
            shutil.rmtree(source_dir)
            for mode in ("wrong", "missing"):
                bad = root / f"{mode}.tar"
                with tarfile.open(archive) as tar:
                    contents = {m.name: tar.extractfile(m).read() for m in tar.getmembers()}
                env = contents["operator.env"].decode().splitlines()
                env = [line for line in env if not line.startswith("HERMIONE_ENCRYPTION_KEY=")]
                if mode == "wrong":
                    env.append(
                        "HERMIONE_ENCRYPTION_KEY=" + "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
                    )
                contents["operator.env"] = ("\n".join(env) + "\n").encode()
                manifest = json.loads(contents["manifest.json"])
                import hashlib

                manifest["checksums"]["operator.env"] = hashlib.sha256(
                    contents["operator.env"]
                ).hexdigest()
                contents["manifest.json"] = json.dumps(manifest).encode()
                with tarfile.open(bad, "w") as tar:
                    for name, value in contents.items():
                        info = tarfile.TarInfo(name)
                        info.mode = 0o600
                        info.size = len(value)
                        tar.addfile(info, io.BytesIO(value))
                bad.chmod(0o600)
                try:
                    br.restore(
                        argparse.Namespace(
                            archive=bad,
                            target=target_dir,
                            project=target_name,
                            database="target_hermione_d4_test",
                            image=image,
                            postgres_image="pgvector/pgvector:pg17",
                            isolated_fresh_target=True,
                        )
                    )
                except br.BackupError:
                    assert not target_dir.exists()
                    br.require_fresh_project(target_name)
                else:
                    raise AssertionError("Bad key accepted")
            print(
                "PASS missing/wrong keys rejected before target creation even with recomputed "
                "checksums.",
                flush=True,
            )
            # A validly bound but invalid dump exercises an actual pg_restore command failure.
            with tarfile.open(archive) as tar:
                contents = {m.name: tar.extractfile(m).read() for m in tar.getmembers()}
            contents["database.dump"] = b"not a PostgreSQL custom archive"
            manifest = json.loads(contents["manifest.json"])
            manifest["checksums"]["database.dump"] = hashlib.sha256(
                contents["database.dump"]
            ).hexdigest()
            test_env = root / "fixture.env"
            br.write_private(test_env, contents["operator.env"])
            manifest["proof"] = br.crypto(image, test_env, manifest["checksums"])["proof"]
            test_env.unlink()
            contents["manifest.json"] = json.dumps(manifest).encode()
            bad_dump = root / "invalid-dump.tar"
            with tarfile.open(bad_dump, "w") as tar:
                for name, value in contents.items():
                    info = tarfile.TarInfo(name)
                    info.mode = 0o600
                    info.size = len(value)
                    tar.addfile(info, io.BytesIO(value))
            bad_dump.chmod(0o600)
            try:
                br.restore(
                    argparse.Namespace(
                        archive=bad_dump,
                        target=target_dir,
                        project=target_name,
                        database="target_hermione_d4_test",
                        image=image,
                        postgres_image="pgvector/pgvector:pg17",
                        isolated_fresh_target=True,
                    )
                )
            except br.BackupError:
                assert not target_dir.exists()
                br.require_fresh_project(target_name)
            else:
                raise AssertionError("Invalid dump accepted")
            print(
                "PASS actual pg_restore command failure removed only its fresh target "
                "directory/project/volume; original backup retained.",
                flush=True,
            )
            br.restore(
                argparse.Namespace(
                    archive=archive,
                    target=target_dir,
                    project=target_name,
                    database="target_hermione_d4_test",
                    image=image,
                    postgres_image="pgvector/pgvector:pg17",
                    isolated_fresh_target=True,
                )
            )
            assert (
                target.call("ps", "--status", "running", "--services").decode().strip()
                == "postgres"
            )
            assert archive.stat().st_mode & 0o777 == 0o600
            assert target_dir.stat().st_mode & 0o777 == 0o700
            assert all(
                p.stat().st_uid == os.getuid() and p.stat().st_mode & 0o777 == 0o600
                for p in target_dir.iterdir()
            )
            for mode in ("verify", "consume"):
                print(
                    target.call(
                        "run",
                        "--rm",
                        "--no-deps",
                        "-T",
                        "worker",
                        "/app/.venv/bin/python",
                        "-",
                        mode,
                        data=fixture,
                    )
                    .decode()
                    .strip(),
                    flush=True,
                )
            manifest = json.loads((target_dir / "manifest.json").read_text())
            print(
                json.dumps(
                    {
                        "source_project": source_name,
                        "target_project": target_name,
                        "app_image_id": image,
                        "schema": manifest["schema"],
                        "app_version": manifest["app_version"],
                        "postgres_version": manifest["postgres_version"],
                        "archive_sha256": br.digest(archive),
                        "ports": "none",
                        "cleanup": "only these two unique projects",
                    }
                ),
                flush=True,
            )
        finally:
            if (source_dir / "compose.json").exists():
                source.call("down", "--volumes")
            if (target_dir / "compose.json").exists():
                target.call("down", "--volumes")
    print("PASS all disposable D4 resources removed; D3 release/upgrade acceptance remains open.")


if __name__ == "__main__":
    main()
