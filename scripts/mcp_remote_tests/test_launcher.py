"""Standalone launcher checks: python -m unittest discover -s scripts/mcp_remote_tests.

Uses only a fake Docker executable and temporary bundles; no daemon or database.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "scripts/mcp-stdio.sh"


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lucid-mcp-launcher-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.bundle = self.base / "install with spaces"
        self.bundle.mkdir()
        self.launcher = self.bundle / "mcp-stdio.sh"
        shutil.copy2(LAUNCHER, self.launcher)
        (self.bundle / "release.env").write_text("LUCID_PROJECT=lucid-test\n")
        (self.bundle / "operator.env").write_text("# private configuration\n")
        (self.bundle / "compose.yaml").write_text("# not interpreted by fake Docker\n")
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.record = self.base / "invocation.json"
        docker = self.bin / "docker"
        docker.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "payload = sys.stdin.read()\n"
            "Path(os.environ['MCP_TEST_RECORD']).write_text(json.dumps(\n"
            "    {'argv': sys.argv[1:], 'stdin': payload}))\n"
            "sys.stdout.write(payload)\n"
            "sys.stderr.write('fixture Docker diagnostic\\n')\n"
            "sys.exit(int(os.environ.get('MCP_TEST_EXIT', '0')))\n"
        )
        docker.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "MCP_TEST_RECORD": str(self.record),
            "COMPOSE_PROJECT_NAME": "wrong-ambient-project",
            "COMPOSE_FILE": "/wrong/ambient/compose.yaml",
            "LUCID_PROJECT": "wrong-ambient-lucid-project",
            "CDPATH": "/wrong/ambient/cdpath",
        }

    def run_launcher(self, *args, payload="", **env):
        return subprocess.run(
            [str(self.launcher), *args],
            input=payload,
            text=True,
            capture_output=True,
            cwd=self.base,
            env={**self.env, **env},
            timeout=5,
        )

    def test_fixed_argv_pins_project_and_preserves_protocol_streams(self):
        payload = '{"jsonrpc":"2.0","id":1,"method":"ping"}\n'
        result = self.run_launcher(payload=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, payload)
        self.assertEqual(result.stderr, "fixture Docker diagnostic\n")
        self.assertEqual(
            json.loads(self.record.read_text()),
            {
                "argv": [
                    "compose",
                    "--project-directory",
                    str(self.bundle.resolve()),
                    "--env-file",
                    str(self.bundle.resolve() / "release.env"),
                    "--env-file",
                    str(self.bundle.resolve() / "operator.env"),
                    "--file",
                    str(self.bundle.resolve() / "compose.yaml"),
                    "--project-name",
                    "lucid-test",
                    "exec",
                    "-T",
                    "--interactive",
                    "api",
                    "/app/.venv/bin/lucid-mcp",
                ],
                "stdin": payload,
            },
        )

    def test_refuses_every_argument_without_docker(self):
        for arg in ("--help", "api", "", "$(touch unexpected)"):
            with self.subTest(arg=arg):
                result = self.run_launcher(arg)
                self.assertEqual(result.returncode, 64)
                self.assertEqual(result.stdout, "")
                self.assertIn("takes no arguments", result.stderr)
                self.assertFalse(self.record.exists())

    def test_missing_bundle_files_fail_before_docker(self):
        for filename in ("release.env", "operator.env", "compose.yaml"):
            with self.subTest(filename=filename):
                path = self.bundle / filename
                contents = path.read_text()
                path.unlink()
                result = self.run_launcher()
                path.write_text(contents)
                self.assertEqual(result.returncode, 64)
                self.assertEqual(result.stdout, "")
                self.assertIn(filename, result.stderr)
                self.assertFalse(self.record.exists())

    def test_project_is_literal_unique_and_validated_without_sourcing(self):
        marker = self.base / "must-not-exist"
        invalid = (
            "",
            "LUCID_PROJECT=\n",
            "LUCID_PROJECT=Uppercase\n",
            "LUCID_PROJECT=-leading\n",
            "LUCID_PROJECT=has space\n",
            "LUCID_PROJECT='quoted'\n",
            "export LUCID_PROJECT=other\n",
            "LUCID_PROJECT=one\nLUCID_PROJECT=two\n",
            "LUCID_PROJECT=one\nLUCID_PROJECT=\n",
            f"LUCID_PROJECT=$(touch {marker})\n",
        )
        for contents in invalid:
            with self.subTest(contents=contents):
                (self.bundle / "release.env").write_text(contents)
                result = self.run_launcher()
                self.assertEqual(result.returncode, 64)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.record.exists())
                self.assertFalse(marker.exists())
        # Unrelated release lines are data too, never shell programs.
        (self.bundle / "release.env").write_text(
            f"UNRELATED=$(touch {marker})\nLUCID_PROJECT=lucid-test"
        )
        self.assertEqual(self.run_launcher().returncode, 0)
        self.assertFalse(marker.exists())

    def test_docker_failure_is_forwarded_without_stdout_noise(self):
        result = self.run_launcher(MCP_TEST_EXIT="73")
        self.assertEqual(result.returncode, 73)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "fixture Docker diagnostic\n")


if __name__ == "__main__":
    unittest.main()
