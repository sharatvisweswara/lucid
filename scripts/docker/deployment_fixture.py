"""Local-only D1 acceptance fixture; never contacts a source or model provider.

Executed through stdin in the actual API/worker containers by verify-deployment.sh.
The fixed token below is deliberately synthetic and grants access only to /credential
on this disposable fixture. It must never be used as a real connector credential.
"""

import asyncio
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "d1-disposable-fixture-token"
REPO = "d1-fixture/credential"


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v1/models":
            body = {"data": [{"id": "nomic-embed-text:latest"}, {"id": "llama3.2:3b"}]}
        elif self.path == "/credential" and self.headers.get("Authorization") == f"Bearer {TOKEN}":
            body = {"ok": True}
        else:
            self.send_error(403)
            return
        encoded = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *_args):
        pass


def create():
    import httpx

    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=2, trust_env=False) as client:
        for _ in range(60):
            try:
                if client.get("/api/bootstrap").is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError("Fixture API did not start within 60 seconds")
        response = client.post("/api/streams/github", json={"owner_repo": REPO, "token": TOKEN})
        assert response.is_success, "Fixture connector creation failed"
        assert TOKEN not in response.text, "API response disclosed fixture credential"
        stream_id = response.json()["id"]
        # Start the scheduler only after this is disabled: no source polling.
        response = client.patch(f"/api/streams/{stream_id}", json={"enabled": False})
        assert response.is_success and not response.json()["enabled"]
    print("API created a credentialed connector; response contains no credential.")


async def use_credential(expect_failure=False):
    import httpx

    from hermione.db import async_session
    from hermione.models.knowledge import EncryptedSecret, StreamKind
    from hermione.secrets import ENCRYPTION_KEY_ENV_VAR, generate_encryption_key
    from hermione.streams.service import get_streams, resolve_stream_secret

    streams = await get_streams(kind=StreamKind.github)
    stream = next(s for s in streams if s.title == REPO)
    assert not stream.enabled
    async with async_session() as session:
        secret = await session.get(EncryptedSecret, stream.secret_id)
        assert secret and TOKEN not in secret.ciphertext
    if expect_failure:
        os.environ[ENCRYPTION_KEY_ENV_VAR] = generate_encryption_key()
        try:
            await resolve_stream_secret(stream, legacy_account="token")
        except RuntimeError as exc:
            assert "could not be decrypted" in str(exc)
            assert TOKEN not in str(exc)
        else:
            raise AssertionError("Wrong key unexpectedly decrypted credential")
        print("Wrong valid key rejected stored ciphertext without disclosing credentials.")
        return
    token = await resolve_stream_secret(stream, legacy_account="token")
    assert token == TOKEN
    async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
        response = await client.get(
            "http://fixture:8080/credential", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.is_success and response.json() == {"ok": True}
    print("Separate worker decrypted stored credential and authenticated to local fixture.")


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "serve":
        ThreadingHTTPServer(("0.0.0.0", 8080), FixtureHandler).serve_forever()
    elif mode == "create":
        create()
    elif mode in {"use", "wrong-key"}:
        asyncio.run(use_credential(expect_failure=mode == "wrong-key"))
    else:
        raise SystemExit("Unknown fixture operation")
