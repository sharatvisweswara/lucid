"""Small HTTP client for Hermione's user-facing CLI commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from hermione.cli.endpoint_config import normalise_backend_origin


class CLIAPIError(RuntimeError):
    """Structured API error surfaced to CLI commands."""

    def __init__(self, code: str, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _parse_error(response: httpx.Response) -> CLIAPIError:
    try:
        body = response.json()
    except json.JSONDecodeError:
        return CLIAPIError(str(response.status_code), response.text or response.reason_phrase)
    error = body.get("error", {}) if isinstance(body, dict) else {}
    return CLIAPIError(
        str(error.get("code", response.status_code)),
        str(error.get("message", response.reason_phrase)),
        response.status_code,
    )


class HermioneAPIClient:
    """HTTP wrapper around Hermione's JSON API."""

    def __init__(self, backend_origin: str) -> None:
        self.backend_origin = normalise_backend_origin(backend_origin)
        self.base_url = f"{self.backend_origin}/api"
        self._client = httpx.Client(base_url=self.base_url, timeout=60.0)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HermioneAPIClient:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        # httpx serializes None-valued params as empty query strings
        # (``?status=``), which the backend would treat as an explicit
        # empty-string filter. Drop them so absent filters stay absent.
        if params is not None:
            params = {k: v for k, v in params.items() if v is not None}
        try:
            response = self._client.request(
                method,
                path,
                params=params,
                json=json_body,
                files=files,
                headers=headers,
            )
        except httpx.HTTPError as exc:
            raise CLIAPIError("network_error", str(exc)) from exc
        if not response.is_success:
            raise _parse_error(response)
        if response.status_code == 204:
            return None
        if not response.content:
            return None
        return response.json()

    def bootstrap(self) -> dict[str, Any]:
        return self._request("GET", "/bootstrap")

    def diagnostics(self) -> dict[str, Any]:
        """Preserve the structured readiness report even on HTTP 503."""
        try:
            response = self._client.get("/health/ready", timeout=6.0)
            if response.status_code not in {200, 503}:
                raise ValueError
            report = response.json()
            if not isinstance(report.get("ready"), bool) or not isinstance(
                report.get("components"), dict
            ):
                raise ValueError
            return report
        except (httpx.HTTPError, ValueError, AttributeError):
            # Never print arbitrary error bodies or exception text from proxies.
            raise CLIAPIError(
                "diagnostics_unavailable",
                "Diagnostics unavailable; check backend origin, network and server version.",
            ) from None

    def capabilities(self) -> dict[str, Any]:
        return self._request("GET", "/capabilities")

    def ingest_url(self, url: str) -> dict[str, Any]:
        return self._request("POST", "/ingest/url", json_body={"url": url})

    def ingest_note(self, text: str, title: str | None) -> dict[str, Any]:
        return self._request("POST", "/ingest/note", json_body={"text": text, "title": title})

    def ingest_file(self, path: str) -> dict[str, Any]:
        file_path = Path(path)
        contents = file_path.read_bytes()
        return self._request(
            "POST",
            "/ingest/file",
            files={"file": (file_path.name, contents, "application/octet-stream")},
        )

    def library(
        self,
        *,
        limit: int,
        status: str | None = None,
        source_type: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/library",
            params={"limit": limit, "status": status, "source_type": source_type},
        )

    def document(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/documents/{document_id}")

    def document_entities(self, document_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/documents/{document_id}/entities")

    def document_links(self, document_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/documents/{document_id}/links")

    def search(
        self,
        query: str,
        *,
        limit: int,
        source_type: str | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/search",
            json_body={
                "query": query,
                "limit": limit,
                "offset": offset,
                "source_type": source_type,
            },
        )

    def answer(
        self,
        question: str,
        *,
        limit: int,
        source_type: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/answer",
            json_body={"question": question, "limit": limit, "source_type": source_type},
        )

    def entities(
        self,
        *,
        query: str = "",
        entity_type: str = "",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/entities",
            params={"query": query, "type": entity_type, "limit": limit},
        )

    def entity(self, entity_id: int) -> dict[str, Any]:
        return self._request("GET", f"/entities/{entity_id}")

    def entity_aliases(self, entity_id: int) -> dict[str, Any]:
        """Return an entity detail response, including aliases and resolution metadata."""
        return self.entity(entity_id)

    def add_entity_alias(self, entity_id: int, name: str) -> dict[str, Any]:
        return self._request("POST", f"/entities/{entity_id}/aliases", json_body={"name": name})

    def remove_entity_alias(self, entity_id: int, alias_id: int) -> dict[str, Any]:
        return self._request("DELETE", f"/entities/{entity_id}/aliases/{alias_id}")

    def merge_entities(
        self,
        source_id: int,
        target_id: int,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key is not None else None
        return self._request(
            "POST",
            f"/entities/{source_id}/merge",
            json_body={"target_entity_id": target_id},
            headers=headers,
        )

    def streams(self) -> list[dict[str, Any]]:
        return self._request("GET", "/streams")

    def add_rss_stream(self, url: str) -> dict[str, Any]:
        return self._request("POST", "/streams", json_body={"kind": "rss", "url": url})

    def delete_stream(self, stream_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/streams/{stream_id}")

    def poll_stream(self, stream_id: str) -> dict[str, Any]:
        return self._request("POST", f"/streams/{stream_id}/poll")

    def reset_stream_cursor(self, stream_id: str) -> dict[str, Any]:
        return self._request("POST", f"/streams/{stream_id}/reset-cursor")

    def processing_queue(self) -> list[dict[str, Any]]:
        return self._request("GET", "/processing-queue")

    def inbox(self, *, segment: str = "all", limit: int = 50) -> dict[str, Any]:
        return self._request("GET", "/inbox", params={"segment": segment, "limit": limit})

    def snooze_inbox(self, document_id: str, until: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/inbox/{document_id}/snooze",
            json_body={"snoozed_until": until, "expected_snoozed_until": None},
        )

    def cancel_inbox_snooze(self, document_id: str, expected_until: str) -> dict[str, Any]:
        return self._request(
            "DELETE",
            f"/inbox/{document_id}/snooze",
            json_body={"expected_snoozed_until": expected_until},
        )

    def quarantine(self, *, stream: str | None = None, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", "/quarantine", params={"stream": stream, "limit": limit})

    def admit_quarantine(self, ledger_id: int) -> dict[str, Any]:
        return self._request("POST", f"/quarantine/{ledger_id}/admit")
