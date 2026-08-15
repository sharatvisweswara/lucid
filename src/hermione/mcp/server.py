import re
import uuid

from mcp.server.fastmcp import FastMCP

from hermione.logging import setup_logging

mcp = FastMCP("hermione", instructions="Hermione personal knowledge engine.")


@mcp.tool()
async def ingest_url(url: str) -> str:
    """Ingest a URL into the knowledge base. Returns the document ID."""
    from hermione.ingest.service import ingest_url as _ingest

    result = await _ingest(url)
    if result.failed:
        return f"Failed to process URL (document {result.doc_id})"
    return f"Ingested URL as document {result.doc_id}"


@mcp.tool()
async def ingest_note(text: str, title: str = "") -> str:
    """Ingest a short note into the knowledge base. Returns the document ID."""
    from hermione.ingest.service import ingest_note as _ingest

    result = await _ingest(text, title=title or None)
    if result.failed:
        return f"Failed to process note (document {result.doc_id})"
    return f"Ingested note as document {result.doc_id}"


@mcp.tool()
async def list_documents(limit: int = 50, status: str = "") -> str:
    """List documents in the knowledge base.

    status filters by processing state: pending, processing, ready, failed.
    Omit to return all documents.
    """
    from hermione.docs.service import list_documents as _list
    from hermione.models.knowledge import DocumentStatus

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
    from hermione.query.service import search as _search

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
        if r.summary:
            block += f"\n{r.summary}\n"
        block += f"\n**Best match:** {r.best_chunk}\n"
        parts.append(block)

    return "\n---\n".join(parts)


@mcp.tool()
async def retrieve_chunks(query: str, limit: int = 20, source_type: str = "") -> str:
    """Retrieve individual text chunks for RAG context. Returns raw chunk content."""
    from hermione.query.service import search_chunks as _search_chunks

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
    from hermione.query.service import answer as _answer

    result = await _answer(question, source_type=source_type or None)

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
    from hermione.graph.service import get_entities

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
        if e.description:
            line += f": {e.description}"
        lines.append(line)
    return "\n".join(lines)


@mcp.tool()
async def entity_documents(entity_id: int) -> str:
    """Get all documents that mention a given entity (by entity ID)."""
    from hermione.graph.service import get_entity_documents

    docs = await get_entity_documents(entity_id)
    if not docs:
        return f"No documents found for entity {entity_id}."

    lines: list[str] = []
    for d in docs:
        lines.append(f"- **{d.title}** (id={d.document_id}, mentions={d.mention_count})")
    return f"Documents mentioning entity {entity_id}:\n" + "\n".join(lines)


@mcp.tool()
async def document_entities(document_id: str) -> str:
    """Get all entities extracted from a document (by document ID)."""

    from hermione.graph.service import get_document_entities

    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        return f"Invalid document ID: {document_id}"

    entities = await get_document_entities(doc_uuid)
    if not entities:
        return f"No entities found for document {document_id}."

    lines: list[str] = []
    for e in entities:
        line = f"- **{e.name}** ({e.entity_type}, id={e.entity_id})"
        if e.description:
            line += f": {e.description}"
        lines.append(line)
    return f"Entities in document {document_id}:\n" + "\n".join(lines)


@mcp.tool()
async def document_links(document_id: str) -> str:
    """Get typed relationships between a document and other documents."""

    from hermione.graph.service import get_document_links

    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        return f"Invalid document ID: {document_id}"

    links = await get_document_links(doc_uuid)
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
    import feedparser
    from sqlalchemy.exc import IntegrityError

    from hermione.ingest.streams.rss import _assert_public
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import create_stream

    try:
        _assert_public(url)
    except ValueError:
        return "URL must resolve to a public address."

    try:
        import asyncio as _asyncio

        parsed = await _asyncio.get_event_loop().run_in_executor(
            None, lambda: feedparser.parse(url)
        )
        feed_title = _safe_title(title or getattr(parsed.feed, "title", "") or url)
    except Exception:
        feed_title = _safe_title(title or url)

    try:
        stream = await create_stream(kind=StreamKind.rss, url=url, title=feed_title)
    except IntegrityError:
        return f"Feed already subscribed: {_safe_title(url)}"

    return f"Subscribed to feed {feed_title!r} (id={stream.id})."


@mcp.tool()
async def list_feeds() -> str:
    """List all RSS feed subscriptions."""
    from hermione.streams.service import get_streams

    streams = await get_streams()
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
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams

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

    from hermione.streams.service import delete_stream, get_streams

    try:
        sid = _uuid.UUID(stream_id)
    except ValueError:
        return f"Invalid stream ID: {stream_id}"

    streams = await get_streams()
    if not any(s.id == sid for s in streams):
        return f"No feed found with ID {stream_id}."

    await delete_stream(sid)
    return f"Removed feed {stream_id}. Existing documents are retained but unlinked."


def main():
    """Hermione MCP server entry point."""
    setup_logging()
    mcp.run()


if __name__ == "__main__":
    main()
