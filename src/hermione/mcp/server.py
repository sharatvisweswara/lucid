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
    """Search for entities in the knowledge base.

    entity_type can be one of: person, organization, project, product,
    topic, concept, location, event.
    """
    from hermione.graph.service import get_entities

    results = await get_entities(query=query, entity_type=entity_type, limit=limit)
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
    import uuid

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
    import uuid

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


def main():
    """Hermione MCP server entry point."""
    setup_logging()
    mcp.run()


if __name__ == "__main__":
    main()
