#!/usr/bin/env python3
"""Build a reviewable install tar from already built images; never publish."""

import argparse
import hashlib
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

POSTGRES = (
    "pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd"
)
ROOT = Path(__file__).resolve().parent.parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", required=True)
    p.add_argument("--backend", required=True)
    p.add_argument("--web", required=True)
    p.add_argument("--platform", choices=["linux/amd64", "linux/arm64"], required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--backup-script", type=Path, default=ROOT / "scripts/backup_restore/backup_restore.py"
    )
    p.add_argument("--backup-guide", type=Path, default=ROOT / "docs/guides/backup-restore.md")
    p.add_argument("--mcp-launcher", type=Path, default=ROOT / "scripts/mcp-stdio.sh")
    args = p.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?", args.version):
        p.error("version must be vMAJOR.MINOR.PATCH with an optional prerelease suffix")
    for image in (args.backend, args.web):
        if not re.fullmatch(r"[a-z0-9][a-z0-9./_-]*@sha256:[a-f0-9]{64}", image):
            p.error("images must use immutable repository@sha256 references")
    # Fail before producing an incomplete artifact if D4/D5 were not integrated.
    for path in (args.backup_script, args.backup_guide, args.mcp_launcher):
        if not path.is_file():
            p.error(f"Required integrated artifact missing: {path}")
    if not args.mcp_launcher.stat().st_mode & 0o111:
        p.error("MCP launcher must have executable permission")
    if args.output.exists():
        p.error("output already exists; select a fresh artifact path")
    with tempfile.TemporaryDirectory() as tmp:
        name = f"lucid-{args.version}-{args.platform.replace('/', '-')}"
        folder = Path(tmp) / name
        folder.mkdir()
        for filename in (
            "compose.yaml",
            "compose.plaid-sandbox.yaml",
            "compose.plaid-production.yaml",
            "lucid",
            "provision.py",
            "operator.env.example",
        ):
            shutil.copy2(ROOT / "deploy" / filename, folder / filename)
        shutil.copy2(ROOT / ".env.example", folder / "configuration-inventory.env.example")
        shutil.copy2(ROOT / "docs/guides/server-release.md", folder / "server-release.md")
        shutil.copy2(ROOT / "docs/guides/plaid-source.md", folder / "plaid-source.md")
        shutil.copy2(ROOT / "docs/guides/scheduled-ai-jobs.md", folder / "scheduled-ai-jobs.md")
        shutil.copy2(args.backup_script, folder / "backup_restore.py")
        shutil.copy2(args.backup_guide, folder / "backup-restore.md")
        shutil.copy2(args.mcp_launcher, folder / "mcp-stdio.sh")
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        (folder / "release.env").write_text(
            f"# {args.version}; source revision {revision}\n"
            "LUCID_PROJECT=lucid\n"
            f"LUCID_PLATFORM={args.platform}\n"
            f"LUCID_BACKEND_IMAGE={args.backend}\nLUCID_WEB_IMAGE={args.web}\n"
            f"LUCID_POSTGRES_IMAGE={POSTGRES}\n"
            "LUCID_API_PORT=8000\nLUCID_WEB_PORT=4173\n"
        )
        files = sorted(folder.iterdir())
        (folder / "SHA256SUMS").write_text(
            "".join(
                f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in files
            )
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(args.output, "x:gz") as archive:
            archive.add(folder, arcname=name)
    print(args.output)


if __name__ == "__main__":
    main()
