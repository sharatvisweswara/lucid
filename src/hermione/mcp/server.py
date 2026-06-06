from mcp.server.fastmcp import FastMCP

from hermione.logging import setup_logging

mcp = FastMCP("hermione", instructions="Hermione personal knowledge engine.")


@mcp.tool()
async def ingest_url(url: str) -> str:
    """Ingest a URL into the knowledge base. Returns the document ID."""
    from hermione.ingest.service import ingest_url as _ingest

    doc_id = await _ingest(url)
    return f"Ingested URL as document {doc_id}"


@mcp.tool()
async def ingest_note(text: str, title: str = "") -> str:
    """Ingest a short note into the knowledge base. Returns the document ID."""
    from hermione.ingest.service import ingest_note as _ingest

    doc_id = await _ingest(text, title=title or None)
    return f"Ingested note as document {doc_id}"


@mcp.tool()
async def search(query: str, limit: int = 5, source_type: str = "") -> str:
    """Search the knowledge base. Returns relevant chunks with source information."""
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
        block += f"\n{r.chunk_text}\n"
        if r.summary:
            block += f"\n**Summary:** {r.summary}\n"
        parts.append(block)

    return "\n---\n".join(parts)


def main():
    """Hermione MCP server entry point."""
    setup_logging()
    mcp.run()


if __name__ == "__main__":
    main()
