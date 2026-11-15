"""The existing remote CLI preserves component errors and failure exit status."""

import json

import httpx
import pytest
from typer.testing import CliRunner

from hermione.cli.api_client import CLIAPIError, HermioneAPIClient
from hermione.cli.app import app


@pytest.mark.parametrize("ready", [True, False])
def test_diagnostics_report_preserves_503_and_cli_exit(monkeypatch, ready):
    payload = {
        "ready": ready,
        "components": {
            "worker": {"status": "ok" if ready else "error", "message": "Start hermione-worker."}
        },
    }
    original = httpx.Client

    def handler(request):
        assert request.url.path == "/api/health/ready"
        assert request.extensions["timeout"]["read"] == 6
        return httpx.Response(200 if ready else 503, json=payload)

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    result = CliRunner().invoke(app, ["endpoint", "diagnostics", "http://fixture.test"])
    assert result.exit_code == (0 if ready else 1)
    assert json.loads(result.output) == payload


@pytest.mark.parametrize("status,body", [(500, "secret-provider-body"), (503, "secret-token")])
def test_diagnostics_invalid_proxy_response_is_redacted(status, body):
    with HermioneAPIClient("http://fixture.test") as client:
        client._client.close()
        client._client = httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(status, text=body)),
            base_url="http://fixture.test/api",
        )
        with pytest.raises(CLIAPIError) as error:
            client.diagnostics()
        assert "secret" not in str(error.value)
        assert "server version" in str(error.value)


def test_diagnostics_uses_saved_origin(monkeypatch):
    monkeypatch.setattr("hermione.cli.app.load_backend_origin", lambda: None)
    result = CliRunner().invoke(app, ["endpoint", "diagnostics"])
    assert result.exit_code == 1
    assert "No backend endpoint configured" in result.output
