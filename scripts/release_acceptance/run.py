#!/usr/bin/env python3
"""Bounded local acceptance of already-built images; never build, pull or publish.

Supply an extracted, trusted source-free bundle. Local Docker image IDs are
recorded as IDs, never represented as registry manifest digests. A fresh private
copy is used; original bundle/operator state is never changed.
"""

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from fixtures import HTML, NOTE, text_pdf

HERE = Path(__file__).resolve().parent
DATABASE = "hermione_m4_release_test"
PG = "pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd"


def request(url, payload=None, timeout=10, content_type="application/json"):
    data = json.dumps(payload).encode() if isinstance(payload, dict) else payload
    req = urllib.request.Request(url, data=data)
    if data is not None:
        req.add_header("Content-Type", content_type)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw) if "json" in response.headers.get("Content-Type", "") else raw


def wait_for(fn, seconds=90):
    deadline = time.monotonic() + seconds
    while True:
        try:
            value = fn()
            if value:
                return value
        except (OSError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise TimeoutError(f"condition did not pass within {seconds}s")
        time.sleep(2)


class Acceptance:
    def __init__(self, args):
        self.args = args
        self.project = f"hermione-m4-accept-{int(time.time())}-{secrets.token_hex(3)}"
        self.tmp = Path(tempfile.mkdtemp(prefix="hermione-m4-accept-")).resolve()
        self.install = self.tmp / "install"
        self.install.mkdir(mode=0o700)
        self.report = {
            "kind": "local-full-build-acceptance",
            "project": self.project,
            "database": DATABASE,
            "checks": {},
            "outcome": "running",
        }
        self.stage = "initialization"
        self.restore_project = self.project + "-restore"
        self.restore_dir = self.tmp / "restored"

    def save(self):
        self.args.report.write_text(json.dumps(self.report, indent=2) + "\n")

    def check(self, name, value=True):
        self.report["checks"][name] = value
        self.save()
        print(f"PASS {name}", flush=True)

    def run(self, argv, timeout=120, data=None, cwd=None, extra_env=None):
        result = subprocess.run(
            argv,
            input=data,
            text=True,
            capture_output=True,
            cwd=cwd or (self.install if self.install.exists() else self.tmp),
            timeout=timeout,
            env={**os.environ, **(extra_env or {})},
        )
        if result.returncode:
            # Docker output/configuration may contain secrets. Keep subprocess
            # failure details private and remove them with the operator files.
            (self.tmp / "last-failure.log").write_text(result.stdout + result.stderr)
            raise RuntimeError(f"{argv[0]} exited {result.returncode} at {self.stage}")
        return result.stdout

    def compose(self, *args, **kwargs):
        return self.run(
            [
                "docker",
                "compose",
                "--env-file",
                "release.env",
                "--env-file",
                "operator.env",
                "-f",
                "compose.yaml",
                *args,
            ],
            **kwargs,
        )

    def operator(self, action, timeout=180):
        return self.run(["./hermione", action], timeout=timeout)

    def container_check(self, mode, service="worker", restored=False, args=()):
        script = (HERE / "container_checks.py").read_text()
        if restored:
            command = [
                "docker",
                "compose",
                "-p",
                self.restore_project,
                "-f",
                str(self.restore_dir / "compose.json"),
                "run",
                "--rm",
                "--no-deps",
                "-T",
                service,
                "/app/.venv/bin/python",
                "-",
                mode,
                *args,
            ]
            output = self.run(command, data=script)
        else:
            output = self.compose(
                "exec", "-T", service, "/app/.venv/bin/python", "-", mode, *args, data=script
            )
        return json.loads(output)

    def prepare(self):
        self.stage = "image inventory and source-free preparation"
        components = json.loads(
            self.run(["docker", "version", "--format", "{{json .Server.Components}} "])
        )
        self.report["runtime"] = {
            "docker_cli": self.run(["docker", "--version"]).strip(),
            "compose": self.run(["docker", "compose", "version", "--short"]).strip(),
            "engine_components": [
                {"name": c["Name"], "version": c["Version"]} for c in components
            ],
            "vm_cpus_memory": self.run(
                [
                    "docker",
                    "info",
                    "--format",
                    "CPUs={{.NCPU}} memory_bytes={{.MemTotal}} "
                    "platform={{.OSType}}/{{.Architecture}}",
                ]
            ).strip(),
        }
        names = [
            "compose.yaml",
            "hermione",
            "provision.py",
            "operator.env.example",
            "backup_restore.py",
        ]
        for name in names:
            shutil.copy2(self.args.bundle / name, self.install / name)
        images = {}
        for role, image in [
            ("backend", self.args.backend),
            ("web", self.args.web),
            ("postgres", PG),
        ]:
            info = json.loads(self.run(["docker", "image", "inspect", image]))[0]
            assert info["Os"] + "/" + info["Architecture"] == "linux/arm64"
            if role != "postgres":
                assert image == info["Id"], "pass exact sha256 local IDs, not mutable tags"
            images[role] = {
                "id": info["Id"],
                "repo_digests": info.get("RepoDigests", []),
                "platform": "linux/arm64",
            }
        self.report["images"] = images
        self.report["source_revision"] = self.args.source_revision
        self.report["web_source_revision"] = (
            self.args.web_source_revision or self.args.source_revision
        )
        self.report["bundle_payload_sha256"] = {
            name: hashlib.sha256((self.install / name).read_bytes()).hexdigest() for name in names
        }
        (self.install / "release.env").write_text(
            f"HERMIONE_PROJECT={self.project}\nHERMIONE_PLATFORM=linux/arm64\n"
            f"HERMIONE_BACKEND_IMAGE={self.args.backend}\nHERMIONE_WEB_IMAGE={self.args.web}\n"
            f"HERMIONE_POSTGRES_IMAGE={PG}\nHERMIONE_API_PORT=0\nHERMIONE_WEB_PORT=0\n"
        )
        self.operator("setup")
        env = self.install / "operator.env"
        contents = env.read_text().replace(
            "EMBEDDING_MODEL=nomic-embed-text\n", "EMBEDDING_MODEL=nomic-embed-text:latest\n"
        )
        # Offline parser execution after separately approved cache provisioning.
        contents += (
            "\nHF_HUB_OFFLINE=1\nTRANSFORMERS_OFFLINE=1\nOMP_NUM_THREADS=2\n"
            "DOCLING_ARTIFACTS_PATH=/var/cache/hermione/docling/models\n"
        )
        env.write_text(contents)
        self.operator("setup")
        assert env.read_text() == contents
        assert stat.S_IMODE(env.stat().st_mode) == 0o600
        self.operator_hash = hashlib.sha256(env.read_bytes()).hexdigest()
        # Only our temporary copy changes the DB name. No root/deploy files edited.
        compose_text = (self.install / "compose.yaml").read_text()
        compose_text = compose_text.replace(
            "@postgres:5432/hermione", f"@postgres:5432/{DATABASE}"
        )
        compose_text = compose_text.replace("POSTGRES_DB: hermione", f"POSTGRES_DB: {DATABASE}")
        compose_text = compose_text.replace(
            "pg_isready -U hermione -d hermione", f"pg_isready -U hermione -d {DATABASE}"
        )
        (self.install / "compose.yaml").write_text(compose_text)
        # Resolve privately then write JSON: source-free fixture HTTP service uses
        # the existing backend interpreter, no repository mount or fake model API.
        config = json.loads(self.compose("config", "--format", "json"))
        server = (
            "import base64; from http.server import BaseHTTPRequestHandler,HTTPServer; "
            f"body=base64.b64decode('{base64.b64encode(HTML).decode()}'); "
            "H=type('H',(BaseHTTPRequestHandler,),{'do_GET':lambda s:"
            "(s.send_response(200),s.send_header('Content-Type','text/html'),"
            "s.send_header('Content-Length',str(len(body))),s.end_headers(),"
            "s.wfile.write(body)),'log_message':lambda *a:None});"
            "HTTPServer(('0.0.0.0',8080),H).serve_forever()"
        )
        config["services"]["fixture"] = {
            "image": self.args.backend,
            "pull_policy": "never",
            "command": ["/app/.venv/bin/python", "-c", server],
            "networks": ["default"],
        }
        for service in config["services"].values():
            service["pull_policy"] = "never"
        (self.install / "compose.yaml").write_text(json.dumps(config))
        for name in ("postgres", "migrate", "worker", "fixture"):
            assert not config["services"][name].get("ports")
        for name in ("api", "web"):
            assert all(p["host_ip"] == "127.0.0.1" for p in config["services"][name]["ports"])
        assert all("build" not in s for s in config["services"].values())
        assert (
            config["services"]["api"]["depends_on"]["migrate"]["condition"]
            == "service_completed_successfully"
        )
        self.check("source_free_private_topology_and_setup")

    def ready(self):
        return wait_for(lambda: request(self.api + "/api/health/ready").get("ready"), 120)

    def corpus(self):
        rows = self.container_check("corpus")
        assert {r["id"] for r in rows} == set(self.ids)
        for row in rows:
            assert row["status"] == "ready", row
            assert row["normalized_chars"] and row["marker"], row
            assert row["chunks"] > 0 and row["vectors_768"] == row["chunks"], row
            assert row["summary_chars"] > 0, row
            if row["content_type"] == "text/x-note":
                assert row["raw_bytes"] is None  # documented note storage contract
            else:
                assert row["raw_bytes"] > 0
            if row["content_type"] == "application/pdf":
                assert row["canonical"]
                assert row["raw_md5"] == hashlib.md5(text_pdf()).hexdigest()
        return rows

    def retrieve(self, label):
        self.stage = label + " search"
        result = request(
            self.api + "/api/search", {"query": "copper kestrel violet cabinet", "limit": 10}, 120
        )
        self.report.setdefault("retrieval_attempts", {})[label] = {"search": result}
        self.save()
        # Hybrid retrieval applies relative relevance thresholds. A broad query
        # need not return every ingested document; exercise each source separately
        # as well, preserving the actual broad ranking in evidence.
        assert result["results"]
        assert {r["document_id"] for r in result["results"]} <= set(self.ids)
        scoped = {}
        for source_type, document_id in self.source_ids.items():
            page = request(
                self.api + "/api/search",
                {
                    "query": "copper kestrel violet cabinet",
                    "limit": 10,
                    "source_type": source_type,
                },
                120,
            )
            assert document_id in {r["document_id"] for r in page["results"]}, page
            scoped[source_type] = page
        self.report["retrieval_attempts"][label]["scoped_searches"] = scoped
        self.save()
        self.stage = label + " answer"
        response = request(
            self.api + "/api/answer",
            {
                "question": (
                    "Where is the copper kestrel emergency telescope key and what is "
                    "the cabinet code? Cite the sources."
                ),
                "limit": 5,
            },
            240,
        )
        self.report["retrieval_attempts"][label]["answer"] = response
        self.save()
        assert "7319" in response["answer"] and "violet" in response["answer"].lower(), response
        assert response["citations"]
        assert all(
            c["document_id"] in self.ids and c["chunk_id"] and c["text"]
            for c in response["citations"]
        )
        # This API's contract supplies structured citation objects and source
        # chunk anchors. Its generation prompt has no numbered-citation contract.
        assert any(
            "7319" in c["text"] and "violet cabinet" in c["text"].lower()
            for c in response["citations"]
        )
        self.check(
            label,
            {
                "retrieved_ids": [r["document_id"] for r in result["results"]],
                "answer": response["answer"],
                "citations": response["citations"],
            },
        )

    def execute(self):
        self.prepare()
        self.stage = "ordered first install and model inventory"
        self.compose("up", "-d", "--no-build", "fixture")
        self.operator("start", 240)
        migration = json.loads(
            self.run(["docker", "inspect", self.compose("ps", "-a", "-q", "migrate").strip()])
        )[0]
        assert migration["State"]["ExitCode"] == 0
        backend_containers = {}
        for service in ("api", "worker"):
            details = json.loads(
                self.run(["docker", "inspect", self.compose("ps", "-q", service).strip()])
            )[0]
            assert details["Image"] == self.args.backend
            assert details["State"]["StartedAt"] >= migration["State"]["FinishedAt"]
            backend_containers[service] = details["Id"]
        assert backend_containers["api"] != backend_containers["worker"]
        self.check("separate_exact_image_api_worker_started_after_migration", backend_containers)
        api_address = self.compose("port", "api", "8000").strip()
        web_address = self.compose("port", "web", "4173").strip()
        assert api_address.startswith("127.0.0.1:") and web_address.startswith("127.0.0.1:")
        self.api = "http://" + api_address
        self.ready()
        assert request(self.api + "/api/health/live") == {"status": "alive"}
        assert b'<div id="root"' in request("http://" + web_address + "/library")
        self.operator("check-models")
        self.check("ordered_migration_liveness_readiness_and_web")
        script = "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:11434/api/tags',timeout=5).read().decode())"
        models = json.loads(
            self.compose("exec", "-T", "worker", "/app/.venv/bin/python", "-c", script)
        )
        wanted = {"llama3.2:3b", "nomic-embed-text:latest"}
        inventory = [m for m in models["models"] if m["name"] in wanted]
        assert {m["name"] for m in inventory} == wanted
        self.check("container_host_ollama_inventory_probe_only", inventory)
        if self.args.parser_cache:
            self.stage = "copy approved parser cache into own fresh volume"
            container = self.compose("ps", "-q", "worker").strip()
            self.run(
                [
                    "docker",
                    "cp",
                    str(self.args.parser_cache) + "/.",
                    container + ":/var/cache/hermione",
                ],
                timeout=180,
            )
        self.stage = "sequential note URL PDF actual ingestion"
        self.ids = []
        note = request(
            self.api + "/api/ingest/note",
            {"text": NOTE, "title": "M4 copper kestrel key record"},
            240,
        )
        assert note["status"] == "ready", note
        self.ids.append(note["id"])
        self.check("actual_note_inference", note)
        url = request(self.api + "/api/ingest/url", {"url": "http://fixture:8080/field-schedule"})
        assert url["status"] == "pending"
        self.ids.append(url["id"])

        def finished(doc_id):
            rows = self.container_check("corpus")
            row = next(r for r in rows if r["id"] == doc_id)
            if row["status"] == "failed":
                raise RuntimeError(f"document processing failed: {row['error_message']}")
            return row["status"] == "ready"

        wait_for(lambda: finished(url["id"]), 300)
        self.check("actual_local_url_inference", url)
        boundary = "hermione-m4-acceptance-upload"
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                'filename="copper-kestrel.pdf"\r\n'
                "Content-Type: application/pdf\r\n\r\n"
            ).encode()
            + text_pdf()
            + f"\r\n--{boundary}--\r\n".encode()
        )
        pdf = request(
            self.api + "/api/ingest/file", body, 20, f"multipart/form-data; boundary={boundary}"
        )
        assert pdf["status"] == "pending"
        self.ids.append(pdf["id"])
        self.source_ids = {"note": note["id"], "url": url["id"], "file": pdf["id"]}
        wait_for(lambda: finished(pdf["id"]), 420)
        self.check("actual_pdf_parser_and_inference", pdf)
        snapshot = self.corpus()
        self.check("raw_normalized_canonical_chunks_vectors_summaries", snapshot)
        self.stage = "separate worker credential retention"
        credential = self.container_check("credential-create", "api")
        assert self.container_check("credential-use") == credential
        self.check("separate_worker_fixture_credential", credential)
        self.retrieve("actual_cited_retrieval_and_answer")
        self.stage = "stop start persistence"
        self.operator("stop")
        self.operator("start", 240)
        self.ready()
        assert (
            hashlib.sha256((self.install / "operator.env").read_bytes()).hexdigest()
            == self.operator_hash
        )
        assert self.corpus() == snapshot
        assert self.container_check("credential-use") == credential
        self.check("restart_retained_library_ids_key_and_worker_credential")
        self.retrieve("restart_actual_cited_retrieval_and_answer")
        if self.args.restore:
            self.restore_vector = self.container_check("query-vector")
            self.backup_restore(snapshot, credential)
        self.report["outcome"] = "passed"

    def backup_restore(self, snapshot, credential):
        self.stage = "unchanged D4 backup and source-deleted isolated restore"
        archive = self.tmp / "library.tar"
        utility = self.install / "backup_restore.py"
        env = {"COMPOSE_ENV_FILES": f"{self.install}/release.env,{self.install}/operator.env"}
        self.run(
            [
                sys.executable,
                str(utility),
                "backup",
                "--project",
                self.project,
                "--compose-file",
                str(self.install / "compose.yaml"),
                "--env",
                str(self.install / "operator.env"),
                "--database",
                DATABASE,
                "--image",
                self.args.backend,
                "--archive",
                str(archive),
            ],
            timeout=240,
            extra_env=env,
        )
        self.compose("down", "--volumes", "--remove-orphans", timeout=120)
        # Remove original operator/config and copy utility outside source install.
        copy = self.tmp / "backup_restore.py"
        shutil.copy2(utility, copy)
        shutil.rmtree(self.install)
        self.run(
            [
                sys.executable,
                str(copy),
                "restore",
                "--archive",
                str(archive),
                "--project",
                self.restore_project,
                "--database",
                DATABASE,
                "--image",
                self.args.backend,
                "--postgres-image",
                PG,
                "--target",
                str(self.restore_dir),
                "--isolated-fresh-target",
            ],
            timeout=240,
            cwd=self.tmp,
        )
        assert self.container_check("corpus", restored=True) == snapshot
        assert self.container_check("credential-use", restored=True) == credential
        # The unchanged restore intentionally isolates the network from host Ollama.
        # Check retained vectors/citation anchors with recorded real query vector,
        # never represent an offline deterministic-vector check as fresh inference.
        self.check("exact_image_source_deleted_restore_corpus_and_separate_worker_credential")
        replay = self.container_check(
            "restore-retrieval",
            restored=True,
            args=(base64.b64encode(json.dumps(self.restore_vector).encode()).decode(),),
        )
        assert set(replay["ids"]) == set(self.ids)
        self.check(
            "restore_hybrid_retrieval_and_citations_replayed_actual_source_query_vector", replay
        )

    def cleanup(self):
        commands = []
        if (self.install / "operator.env").exists():
            commands.append(
                (
                    [
                        "docker",
                        "compose",
                        "--env-file",
                        "release.env",
                        "--env-file",
                        "operator.env",
                        "-f",
                        "compose.yaml",
                        "down",
                        "--volumes",
                        "--remove-orphans",
                    ],
                    self.install,
                )
            )
        if (self.restore_dir / "compose.json").exists():
            commands.append(
                (
                    [
                        "docker",
                        "compose",
                        "-p",
                        self.restore_project,
                        "-f",
                        str(self.restore_dir / "compose.json"),
                        "down",
                        "--volumes",
                        "--remove-orphans",
                    ],
                    self.tmp,
                )
            )
        results = []
        for argv, cwd in commands:
            try:
                result = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=120)
                results.append(result.returncode == 0)
            except (OSError, subprocess.TimeoutExpired):
                results.append(False)
        self.report["cleanup_succeeded"] = all(results)
        if all(results):
            shutil.rmtree(self.tmp)
        else:
            self.report["private_cleanup_directory"] = str(self.tmp)
        self.save()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--backend", required=True, help="exact already local full-build image ID")
    p.add_argument("--web", required=True, help="exact already local full-build image ID")
    p.add_argument("--source-revision", required=True)
    p.add_argument("--web-source-revision", help="record separately when only web changed")
    p.add_argument("--report", type=Path, required=True)
    p.add_argument(
        "--parser-cache",
        type=Path,
        required=True,
        help="explicitly provisioned cache root; copied read-only",
    )
    p.add_argument("--restore", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("acceptance assertions require Python without optimization")
    args.bundle = args.bundle.resolve()
    args.report = args.report.resolve()
    if args.report.exists():
        p.error("report must be a new file")
    args.parser_cache = args.parser_cache.resolve()
    if not (args.parser_cache / "docling/models").is_dir():
        p.error("parser cache must contain explicitly provisioned docling/models")
    os.umask(0o077)
    runner = Acceptance(args)
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: sys.exit(130))
    try:
        runner.execute()
    except Exception as exc:
        runner.report.update(
            outcome="failed", failed_stage=runner.stage, error=f"{type(exc).__name__}: {exc}"
        )
        print(f"FAIL {runner.stage}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        runner.cleanup()
    return 0 if runner.report["cleanup_succeeded"] else 1


if __name__ == "__main__":
    sys.exit(main())
