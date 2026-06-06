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


def main():
    """Hermione MCP server entry point."""
    setup_logging()
    mcp.run()


if __name__ == "__main__":
    main()
