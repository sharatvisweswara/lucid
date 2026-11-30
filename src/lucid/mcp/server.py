import json
import re
import uuid
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from lucid.logging import setup_logging
from lucid.summary_text import clean_summary_text

mcp = FastMCP("lucid", instructions="Lucid personal knowledge engine.")

PositiveEntityId = Annotated[int, Field(strict=True, gt=0)]


@mcp.tool()
async def document_understanding(document_id: str) -> str:
    """Inspect classes, grouped objects and source support for one document.

    Extracted objects are attributed, unconfirmed source claims. This tool does
    not establish cross-document associations or confirm world facts.
    """
    from lucid.understanding.service import get_understanding

    try:
        identifier = uuid.UUID(document_id)
    except ValueError:
        return "An exact document UUID is required"
    result = await get_understanding(identifier)
    return json.dumps(result, ensure_ascii=False) if result is not None else "Document not found"


@mcp.tool()
async def confirmed_document_connections(document_id: str, cursor: str = "") -> str:
    """Read confirmed connections with personal/rule lineage and source passages.

    Suggestions, deferred/rejected connections and withdrawn confirmations are
    excluded. A cursor requests the next bounded page. This tool makes no decision.
    """
    from lucid.associations.reads import list_connections
    from lucid.db import async_session

    try:
        identifier = uuid.UUID(document_id)
        after = uuid.UUID(cursor) if cursor else None
    except ValueError:
        return "Exact document and cursor UUIDs are required"
    async with async_session() as session:
        result = await list_connections(
            session, document_id=identifier, confirmed_only=True, after=after
        )
    return json.dumps(result, ensure_ascii=False)


def _exact_entity_id(value: object, label: str) -> str | None:
    """Return an actionable error unless an MCP caller supplied one exact entity ID."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return f"{label} must be an exact positive integer entity ID; names are not accepted."
    return None


def _curation_error_text(exc: Exception) -> str:
    code = getattr(exc, "code", "curation_error")
    return f"Entity curation failed [{code}]: {exc}"


@mcp.tool()
async def ingest_url(url: str) -> str:
    """Ingest a URL into the knowledge base. Returns the document ID."""
    from lucid.ingest.service import ingest_url as _ingest

    result = await _ingest(url)
    if result.failed:
        return f"Failed to process URL (document {result.doc_id})"
    return f"URL document {result.doc_id}: {result.status.value}."


@mcp.tool()
async def ingest_note(text: str, title: str = "") -> str:
    """Ingest a short note into the knowledge base. Returns the document ID."""
    from lucid.ingest.service import ingest_note as _ingest

    result = await _ingest(text, title=title or None)
    if result.failed:
        return f"Failed to process note (document {result.doc_id})"
    return f"Note document {result.doc_id}: {result.status.value}."


@mcp.tool()
async def list_documents(limit: int = 50, status: str = "") -> str:
    """List documents in the knowledge base.

    status filters by processing state: pending, processing, ready, failed.
    Omit to return all documents.
    """
    from lucid.docs.service import list_documents as _list
    from lucid.models.knowledge import DocumentStatus

    status_filter = None
    if status:
        try:
            status_filter = DocumentStatus[status]
        except KeyError:
            return f"Unknown status '{status}'. Valid values: pending, processing, ready, failed."

    docs = await _list(limit=limit, status=status_filter)
    if not docs:
        return "No documents found."

    lines = [f"- {d.document_id} — {d.title} ({d.status})" for d in docs]
    return "\n".join(lines)


@mcp.tool()
async def search(query: str, limit: int = 5, source_type: str = "") -> str:
    """Search the knowledge base. Returns matching documents with summaries."""
    from lucid.query.service import search as _search

    results = await _search(query, limit=limit, source_type=source_type or None)

    if not results:
        return "No results found."

    parts: list[str] = []
    for i, r in enumerate(results, 1):
        block = f"### Result {i}: {r.title}\n"
        block += f"**Score:** {r.score:.4f}\n"
        if r.source_meta:
            meta = ", ".join(f"{k}={v}" for k, v in r.source_meta.items())
            block += f"**Source:** {meta}\n"
        summary = clean_summary_text(r.summary)
        if summary:
            block += f"\n{summary}\n"
        block += f"\n**Best match:** {r.best_chunk}\n"
        parts.append(block)

    return "\n---\n".join(parts)


@mcp.tool()
async def retrieve_chunks(query: str, limit: int = 20, source_type: str = "") -> str:
    """Retrieve individual text chunks for RAG context. Returns raw chunk content."""
    from lucid.query.service import search_chunks as _search_chunks

    results = await _search_chunks(query, limit=limit, source_type=source_type or None)

    if not results:
        return "No results found."

    parts: list[str] = []
    for r in results:
        parts.append(f"[{r.title}] (score: {r.score:.4f})\n{r.content}")

    return "\n\n---\n\n".join(parts)


@mcp.tool()
async def answer(question: str, source_type: str = "") -> str:
    """Ask a question and get an answer grounded in the knowledge base."""
    from lucid.associations.cache import ConnectionContextChanged
    from lucid.query.service import answer as _answer

    try:
        result = await _answer(question, source_type=source_type or None)
    except ConnectionContextChanged as exc:
        return str(exc)

    text = result.text
    if result.sources:
        titles = {s.title for s in result.sources}
        text += f"\n\n**Sources:** {', '.join(titles)}"
    return text


@mcp.tool()
async def search_entities(query: str = "", entity_type: str = "", limit: int = 20) -> str:
    """Search for at most ``limit`` entities across all entity types.

    entity_type can be one of: person, organization, project, product,
    location, event.
    """
    from lucid.graph.service import get_entities

    safe_limit = max(limit, 0)
    groups = await get_entities(
        query=query,
        entity_type=entity_type,
        per_type_limit=safe_limit,
    )
    results = [entity for group in groups for entity in group.entities][:safe_limit]
    if not results:
        return "No entities found."

    lines: list[str] = []
    for e in results:
        line = f"- **{e.name}** ({e.entity_type}, id={e.entity_id}, docs={e.document_count})"
        if e.identity_scope != "global":
            line += " [source-scoped name; shared identity requires curation]"
        if e.description:
            line += f": {e.description}"
        lines.append(line)
    return "\n".join(lines)


@mcp.tool()
async def entity_documents(entity_id: PositiveEntityId) -> str:
    """Get all documents that mention a given entity (by entity ID)."""
    if error := _exact_entity_id(entity_id, "entity_id"):
        return error
    from lucid.graph.service import get_entity_detail

    detail = await get_entity_detail(entity_id)
    if detail is None:
        return f"Entity lookup failed [entity_not_found]: entity {entity_id} not found"
    if detail.resolved_from_entity_id is not None:
        prefix = (
            f"Requested entity {entity_id} resolved to canonical entity {detail.entity.entity_id} "
            f"({detail.entity.name}).\n"
        )
    else:
        prefix = ""
    if not detail.documents:
        return prefix + f"No documents found for canonical entity {detail.entity.entity_id}."

    lines: list[str] = []
    for d in detail.documents:
        lines.append(f"- **{d.title}** (id={d.document_id}, mentions={d.mention_count})")
    return (
        prefix
        + f"Documents mentioning canonical entity {detail.entity.entity_id}:\n"
        + "\n".join(lines)
    )


@mcp.tool()
async def merge_entities(
    source_id: PositiveEntityId,
    target_id: PositiveEntityId,
    confirm: bool = False,
    idempotency_key: str | None = None,
) -> str:
    """Merge one exact source entity ID into an exact canonical target ID.

    This moves source evidence. It refuses unless ``confirm=true``.
    """
    if not confirm:
        return "Refusing entity merge: rerun with confirm=true after reviewing the exact IDs."
    if error := _exact_entity_id(source_id, "source_id"):
        return error
    if error := _exact_entity_id(target_id, "target_id"):
        return error
    from lucid.graph.service import EntityCurationError
    from lucid.graph.service import merge_entities as _merge_entities

    try:
        result = await _merge_entities(source_id, target_id, idempotency_key)
    except EntityCurationError as exc:
        return _curation_error_text(exc)
    entity = result.canonical_entity
    if result.idempotent:
        return (
            f"source entity {source_id} already resolves to canonical entity {entity.entity_id} "
            f"({entity.name}); idempotent replay."
        )
    return (
        f"Merged source entity {result.source_entity_id} into canonical entity {entity.entity_id} "
        f"({entity.name}); affected documents={result.affected_document_count}."
    )


@mcp.tool()
async def add_entity_alias(entity_id: PositiveEntityId, name: str, confirm: bool = False) -> str:
    """Add an exact alternate spelling to an entity ID. Refuses unless ``confirm=true``."""
    if not confirm:
        return "Refusing alias addition: rerun with confirm=true after reviewing the exact ID."
    if error := _exact_entity_id(entity_id, "entity_id"):
        return error
    from lucid.graph.service import EntityCurationError
    from lucid.graph.service import add_entity_alias as _add_entity_alias

    try:
        alias = await _add_entity_alias(entity_id, name)
    except EntityCurationError as exc:
        return _curation_error_text(exc)
    return (
        f"Alias {alias.name!r} (id={alias.alias_id}) is present on canonical entity "
        f"{alias.canonical_entity_id}."
    )


@mcp.tool()
async def remove_entity_alias(
    entity_id: PositiveEntityId,
    alias_id: PositiveEntityId,
    confirm: bool = False,
) -> str:
    """Remove an alias by its exact entity and alias IDs. Refuses unless ``confirm=true``."""
    if not confirm:
        return "Refusing alias removal: rerun with confirm=true after reviewing the exact IDs."
    if error := _exact_entity_id(entity_id, "entity_id"):
        return error
    if error := _exact_entity_id(alias_id, "alias_id"):
        return error
    from lucid.graph.service import EntityCurationError
    from lucid.graph.service import remove_entity_alias as _remove_entity_alias

    try:
        alias = await _remove_entity_alias(entity_id, alias_id)
    except EntityCurationError as exc:
        return _curation_error_text(exc)
    return (
        f"Removed alias {alias.name!r} (id={alias.alias_id}) from canonical entity "
        f"{alias.canonical_entity_id}."
    )


@mcp.tool()
async def entity_aliases(entity_id: PositiveEntityId) -> str:
    """List aliases for an exact entity ID, resolving a retained old ID when needed."""
    if error := _exact_entity_id(entity_id, "entity_id"):
        return error
    from lucid.graph.service import get_entity_detail

    detail = await get_entity_detail(entity_id)
    if detail is None:
        return f"Entity curation failed [entity_not_found]: entity {entity_id} not found"
    entity = detail.entity
    prefix = ""
    if detail.resolved_from_entity_id is not None:
        prefix = (
            f"Requested entity {entity_id} resolved from entity {detail.resolved_from_entity_id} "
            f"to canonical entity {entity.entity_id} ({entity.name}).\n"
        )
    if not detail.aliases:
        return prefix + f"No aliases for canonical entity {entity.entity_id} ({entity.name})."
    lines = []
    for alias in detail.aliases:
        kind = "merged source" if alias.source_entity_id is not None else "manual alias"
        alias_id = f", id={alias.alias_id}" if alias.alias_id is not None else ""
        lines.append(f"- {alias.name!r} ({kind}{alias_id})")
    header = f"Aliases for canonical entity {entity.entity_id} ({entity.name}):\n"
    return prefix + header + "\n".join(lines)


async def _graph_status(document_id: uuid.UUID) -> str | None:
    from lucid.docs.service import get_document_status
    from lucid.models.knowledge import DocumentStatus

    status = await get_document_status(document_id)
    if status is None or status == DocumentStatus.ready:
        return None
    return f"Document understanding is incomplete ({status.value})."


@mcp.tool()
async def document_entities(document_id: str) -> str:
    """Get all entities extracted from a document (by document ID)."""

    from lucid.graph.service import get_document_entities

    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        return f"Invalid document ID: {document_id}"

    if message := await _graph_status(doc_uuid):
        return message
    entities = await get_document_entities(doc_uuid)
    if not entities:
        return f"No entities found for document {document_id}."

    lines: list[str] = []
    for e in entities:
        line = f"- **{e.name}** ({e.entity_type}, id={e.entity_id})"
        if e.identity_scope != "global":
            line += " [source-scoped name; shared identity requires curation]"
        if e.description:
            line += f": {e.description}"
        lines.append(line)
    return f"Entities in document {document_id}:\n" + "\n".join(lines)


@mcp.tool()
async def document_links(document_id: str) -> str:
    """Get typed relationships between a document and other documents."""

    from lucid.graph.service import get_document_links

    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        return f"Invalid document ID: {document_id}"

    if message := await _graph_status(doc_uuid):
        return message
    links = await get_document_links(doc_uuid, ready_only=True)
    if not links:
        return f"No links found for document {document_id}."

    lines: list[str] = []
    for lk in links:
        score_str = f" (score={lk.score:.3f})" if lk.score is not None else ""
        evidence_str = f" — {lk.evidence}" if lk.evidence else ""
        lines.append(
            f"- [{lk.direction}] **{lk.link_type}** → {lk.other_title}{score_str}{evidence_str}"
        )
    return f"Links for document {document_id}:\n" + "\n".join(lines)


_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")  # [text](url) → text
_URL_SCHEME = re.compile(r"\S+://\S*")
_MARKDOWN_META = re.compile(r"[*_`\[\]()#!]")


def _safe_title(title: str | None) -> str:
    """Sanitize feed title for inclusion in MCP responses (prompt-injection guard).

    Strips Markdown link syntax [text](url), bare URLs (scheme://...), and
    Markdown metacharacters so crafted feed titles can't inject commands.
    """
    if not title:
        return ""
    text = _MARKDOWN_LINK.sub(r"\1", title)
    text = _URL_SCHEME.sub("", text)
    text = _MARKDOWN_META.sub("", text)
    return text.strip()


@mcp.tool()
async def add_feed(url: str, title: str = "") -> str:
    """Subscribe to an RSS feed.

    The URL must resolve to a public address — private/loopback addresses are blocked.
    Returns a confirmation message with the feed ID, or an error string.
    """
    from sqlalchemy.exc import IntegrityError

    from lucid.models.knowledge import StreamKind
    from lucid.streams.queue import SyncQueueError
    from lucid.streams.setup import SourceValidationError, connect_source

    try:
        stream = await connect_source(kind=StreamKind.rss, url=url, title=title or None)
    except (SourceValidationError, SyncQueueError) as exc:
        return str(exc)
    except IntegrityError:
        return f"Feed already subscribed: {_safe_title(url)}"

    return (
        f"Subscribed to feed {_safe_title(stream.title or url)!r} (id={stream.id}); sync queued."
    )


@mcp.tool()
async def list_feeds() -> str:
    """List all RSS feed subscriptions."""
    from lucid.models.knowledge import StreamKind
    from lucid.streams.service import get_streams

    streams = await get_streams(kind=StreamKind.rss)
    if not streams:
        return "No feeds subscribed."

    lines = []
    for s in streams:
        enabled = "enabled" if s.enabled else "disabled"
        title = _safe_title(s.title) or s.url
        lines.append(f"- {s.id} — {title} ({enabled}, {s.consecutive_failures} failures)")
    return "\n".join(lines)


@mcp.tool()
async def list_mailboxes() -> str:
    """List all email (IMAP) stream subscriptions.

    Returns ID, host, mailboxes, and status for each configured account.
    Passwords are never returned — they stay encrypted at rest and are not
    accessible through this interface.
    """
    from lucid.models.knowledge import StreamKind
    from lucid.streams.service import get_streams

    streams = await get_streams(kind=StreamKind.email)
    if not streams:
        return "No email streams configured."

    lines = []
    for s in streams:
        cfg = s.config or {}
        host = cfg.get("host", s.url)
        mailboxes = ", ".join(cfg.get("mailboxes", []))
        username = cfg.get("username", "")
        enabled = "enabled" if s.enabled else "disabled"
        lines.append(
            f"- {s.id} — {username} on {host}"
            f" (mailboxes: {mailboxes}, {enabled}, {s.consecutive_failures} failures)"
        )
    return "\n".join(lines)


@mcp.tool()
async def remove_feed(stream_id: str) -> str:
    """Remove an RSS feed subscription. Existing documents are retained but unlinked."""
    import uuid as _uuid

    from lucid.models.knowledge import StreamKind
    from lucid.streams.service import delete_stream, get_streams

    try:
        sid = _uuid.UUID(stream_id)
    except ValueError:
        return f"Invalid stream ID: {stream_id}"

    streams = await get_streams(kind=StreamKind.rss)
    if not any(s.id == sid for s in streams):
        return f"No feed found with ID {stream_id}."

    await delete_stream(sid)
    return f"Removed feed {stream_id}. Existing documents are retained but unlinked."


def main():
    """Lucid MCP server entry point."""
    setup_logging()
    mcp.run()


if __name__ == "__main__":
    main()
