from mcp.server.fastmcp import FastMCP

from hermione.logging import setup_logging

mcp = FastMCP("hermione", instructions="Hermione personal knowledge engine.")


@mcp.tool()
async def ingest_url(url: str) -> str:
    """Ingest a URL into the knowledge base."""
    return f"TODO: ingest {url}"


@mcp.tool()
async def search(query: str) -> str:
    """Search the knowledge base."""
    return f"TODO: search for '{query}'"


def main():
    """Hermione MCP server entry point."""
    setup_logging()
    mcp.run()
