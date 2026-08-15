"""Tests for the CLI HTTP client's request handling."""

import httpx
import pytest

from hermione.cli.api_client import CLIAPIError, HermioneAPIClient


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
    client._client = httpx.Client(base_url=client.base_url, transport=httpx.MockTransport(handler))
    with client:
        client.library(limit=50, status=None, source_type=None)

    assert captured["query"] == "limit=50"


def test_entity_curation_requests_use_existing_api_contracts():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"operation": "merge", "entity": {}})

    client = HermioneAPIClient("http://backend.test")
    client._client = httpx.Client(base_url=client.base_url, transport=httpx.MockTransport(handler))
    with client:
        client.entities(query="Open", entity_type="organization", limit=7)
        client.add_entity_alias(7, "Open AI")
        client.remove_entity_alias(7, 11)
        client.merge_entities(7, 9, "merge-open-ai")
        client.merge_entities(7, 9)

    assert [(request.method, request.url.path) for request in captured] == [
        ("GET", "/api/entities"),
        ("POST", "/api/entities/7/aliases"),
        ("DELETE", "/api/entities/7/aliases/11"),
        ("POST", "/api/entities/7/merge"),
        ("POST", "/api/entities/7/merge"),
    ]
    assert dict(captured[0].url.params) == {
        "query": "Open",
        "type": "organization",
        "limit": "7",
    }
    assert captured[1].content == b'{"name":"Open AI"}'
    assert captured[3].content == b'{"target_entity_id":9}'
    assert captured[3].headers["Idempotency-Key"] == "merge-open-ai"
    assert "Idempotency-Key" not in captured[4].headers


def test_entity_curation_preserves_api_error_envelope():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={"error": {"code": "alias_conflict", "message": "alias is owned"}},
        )

    client = HermioneAPIClient("http://backend.test")
    client._client = httpx.Client(base_url=client.base_url, transport=httpx.MockTransport(handler))
    with client, pytest.raises(CLIAPIError) as error:
        client.add_entity_alias(7, "Open AI")

    assert error.value.code == "alias_conflict"
    assert error.value.message == "alias is owned"
    assert error.value.status_code == 409
