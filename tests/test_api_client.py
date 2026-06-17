"""Tests for the CLI HTTP client's request handling."""

import httpx

from hermione.cli.api_client import HermioneAPIClient


def test_none_params_are_dropped_not_sent_as_empty():
    """None-valued query params are omitted, not serialized as ``key=``.

    httpx renders ``None`` params as empty strings, which the backend would read
    as an explicit empty-string filter (matching nothing). The client must drop
    them so an absent filter stays absent.
    """
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["query"] = request.url.query.decode()
        return httpx.Response(200, json={"items": []})

    client = HermioneAPIClient("http://backend.test")
    client._client = httpx.Client(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    with client:
        client.library(limit=50, status=None, source_type=None)

    assert captured["query"] == "limit=50"
