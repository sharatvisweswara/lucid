"""Runs inside the selected backend image; never prints either secret."""

import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()
match = re.search(r"^HERMIONE_DB_PASSWORD=(.*)$", text, re.M)
password = match.group(1) if match else ""
if password and not re.fullmatch(r"[a-f0-9]{64}", password):
    raise SystemExit(
        "HERMIONE_DB_PASSWORD must be 64 lowercase hex characters; preserve it for existing data."
    )
if not password:
    line = "HERMIONE_DB_PASSWORD=" + secrets.token_hex(32)
    text = (
        re.sub(r"^HERMIONE_DB_PASSWORD=.*$", line, text, flags=re.M)
        if match
        else text + "\n" + line + "\n"
    )
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text)
    temporary.chmod(0o600)
    os.replace(temporary, path)
path.chmod(0o600)
subprocess.run(
    ["/app/.venv/bin/hermione", "secrets", "ensure-key", "--env-file", str(path)], check=True
)
