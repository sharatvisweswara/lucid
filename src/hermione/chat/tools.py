"""Safe corpus tools exposed to the Agno chat agent."""

import logging
import uuid
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from hermione.docs.service import get_document
from hermione.graph.service import get_document_links
from hermione.query.service import search, search_chunks

_EXCERPT_LIMIT = 1200
_SUMMARY_LIMIT = 400
_MAX_CONTEXT_RESULTS = 8
_MAX_DOCUMENT_RESULTS = 5
_MAX_RELATED_RESULTS = 8

log = logging.getLogger(__name__)


def _cap_text(text: str | None, limit: int) -> str:
    if not text:
        return ""
    stripped = text.strip()
    if len(stripped) <= limit:
        return stripped
    return stripped[: limit - 1].rstrip() + "…"


@dataclass
class ToolEvidenceCollector:
    """Capture tool-returned document ids and a compact tool trace per run."""

    document_ids: list[uuid.UUID] = field(default_factory=list)
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    _seen_document_ids: set[uuid.UUID] = field(default_factory=set, init=False, repr=False)

    def record(self, tool_name: str, args: dict[str, Any], document_ids: list[uuid.UUID]) -> None:
        new_ids: list[str] = []
        for document_id in document_ids:
            if document_id not in self._seen_document_ids:
                self._seen_document_ids.add(document_id)
                self.document_ids.append(document_id)
            new_ids.append(str(document_id))
        self.tool_trace.append(
            {
                "tool_name": tool_name,
                "arguments": args,
                "returned_document_ids": new_ids,
            }
        )


def build_tools(collector: ToolEvidenceCollector) -> list:
    """Create the safe read-only tool set for one agent run."""

    async def check_context(document_ids):
        from hermione.config import settings
        from hermione.ingest.policy import require_document_context

        await require_document_context(document_ids, settings.chat_llm_provider_config)

    async def retrieve_context(
        query: str,
        limit: int | None = _MAX_CONTEXT_RESULTS,
    ) -> list[dict[str, Any]]:
        """Retrieve the most relevant document chunks for a corpus question."""

        started_at = perf_counter()
        requested_limit = _MAX_CONTEXT_RESULTS if limit is None else limit
        cleaned_limit = max(1, min(requested_limit, _MAX_CONTEXT_RESULTS))
        log.info("chat tool retrieve_context start query=%r limit=%d", query, cleaned_limit)
        rows = await search_chunks(query, limit=cleaned_limit)
        await check_context([row.document_id for row in rows])
        collector.record(
            "retrieve_context",
            {"query": query, "limit": cleaned_limit},
            [row.document_id for row in rows],
        )
        log.info(
            "chat tool retrieve_context done results=%d elapsed=%.2fs",
            len(rows),
            perf_counter() - started_at,
        )
        return [
            {
                "chunk_id": row.chunk_id,
                "document_id": str(row.document_id),
                "title": row.title,
                "score": row.score,
                "section_path": row.section_path,
                "page": row.page,
                "content": _cap_text(row.content, _EXCERPT_LIMIT),
            }
            for row in rows
        ]

    async def search_documents(
        query: str,
        limit: int | None = _MAX_DOCUMENT_RESULTS,
    ) -> list[dict[str, Any]]:
        """Search for documents related to a topic in the stored corpus."""

        started_at = perf_counter()
        requested_limit = _MAX_DOCUMENT_RESULTS if limit is None else limit
        cleaned_limit = max(1, min(requested_limit, _MAX_DOCUMENT_RESULTS))
        log.info("chat tool search_documents start query=%r limit=%d", query, cleaned_limit)
        rows = await search(query, limit=cleaned_limit, expand=True)
        await check_context([row.document_id for row in rows])
        collector.record(
            "search_documents",
            {"query": query, "limit": cleaned_limit},
            [row.document_id for row in rows],
        )
        log.info(
            "chat tool search_documents done results=%d elapsed=%.2fs",
            len(rows),
            perf_counter() - started_at,
        )
        return [
            {
                "document_id": str(row.document_id),
                "title": row.title,
                "score": row.score,
                "summary": _cap_text(row.summary, _SUMMARY_LIMIT),
                "source_meta": row.source_meta,
            }
            for row in rows
        ]

    async def open_document(document_id: str) -> dict[str, Any]:
        """Open one document for a short summary and excerpt."""

        started_at = perf_counter()
        log.info("chat tool open_document start document_id=%s", document_id)
        try:
            parsed = uuid.UUID(document_id)
        except ValueError:
            collector.record("open_document", {"document_id": document_id}, [])
            log.warning(
                "chat tool open_document invalid document_id=%s elapsed=%.2fs",
                document_id,
                perf_counter() - started_at,
            )
            return {"ok": False, "error": f"Invalid document id: {document_id}"}

        row = await get_document(parsed)
        if row is None:
            collector.record("open_document", {"document_id": document_id}, [])
            log.info(
                "chat tool open_document not_found document_id=%s elapsed=%.2fs",
                document_id,
                perf_counter() - started_at,
            )
            return {"ok": False, "error": f"Document not found: {document_id}"}

        await check_context([parsed])
        collector.record("open_document", {"document_id": document_id}, [parsed])
        log.info(
            "chat tool open_document done title=%r elapsed=%.2fs",
            row.title,
            perf_counter() - started_at,
        )
        return {
            "ok": True,
            "document_id": str(row.document_id),
            "title": row.title,
            "summary": _cap_text(row.summary or row.abstract, _SUMMARY_LIMIT),
            "source_kind": row.source_kind,
            "source_meta": row.source_meta,
            "url": row.url,
            "content": _cap_text(row.normalized_content, _EXCERPT_LIMIT),
        }

    async def related_documents(document_id: str) -> list[dict[str, Any]]:
        """List documents related to a given document."""

        started_at = perf_counter()
        log.info("chat tool related_documents start document_id=%s", document_id)
        try:
            parsed = uuid.UUID(document_id)
        except ValueError:
            collector.record("related_documents", {"document_id": document_id}, [])
            log.warning(
                "chat tool related_documents invalid document_id=%s elapsed=%.2fs",
                document_id,
                perf_counter() - started_at,
            )
            return [{"ok": False, "error": f"Invalid document id: {document_id}"}]

        rows = await get_document_links(parsed)
        limited = rows[:_MAX_RELATED_RESULTS]
        await check_context([parsed, *(row.other_document_id for row in limited)])
        collector.record(
            "related_documents",
            {"document_id": document_id},
            [row.other_document_id for row in limited],
        )
        log.info(
            "chat tool related_documents done results=%d elapsed=%.2fs",
            len(limited),
            perf_counter() - started_at,
        )
        return [
            {
                "document_id": str(row.other_document_id),
                "title": row.other_title,
                "link_type": row.link_type,
                "direction": row.direction,
                "score": row.score,
                "evidence": _cap_text(row.evidence, _SUMMARY_LIMIT),
            }
            for row in limited
        ]

    async def confirmed_connections(document_id: str, cursor: str = "") -> dict[str, Any]:
        """Read current confirmed connections with source and personal/rule decision lineage.

        Unreviewed suggestions, rejected pairs and withdrawn confirmations are excluded.
        Use the returned cursor for another bounded page; no inference is performed.
        """
        from hermione.associations.reads import list_connections
        from hermione.db import async_session

        try:
            parsed = uuid.UUID(document_id)
            after = uuid.UUID(cursor) if cursor else None
        except ValueError:
            return {"ok": False, "error": "Exact document and cursor UUIDs are required"}
        async with async_session() as session:
            result = await list_connections(
                session, document_id=parsed, confirmed_only=True, after=after
            )
        await check_context(
            [
                parsed,
                *(item["document_id"] for row in result["items"] for item in row["participants"]),
            ]
        )
        collector.record(
            "confirmed_connections",
            {"document_id": document_id},
            [
                uuid.UUID(item["document_id"])
                for row in result["items"]
                for item in row["participants"]
            ],
        )
        return result

    return [
        retrieve_context,
        search_documents,
        open_document,
        related_documents,
        confirmed_connections,
    ]
