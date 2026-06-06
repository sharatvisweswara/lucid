import asyncio

import typer
from rich.console import Console
from rich.table import Table

from hermione.logging import setup_logging

app = typer.Typer(name="hermione", help="Hermione knowledge engine CLI.")
console = Console()

ingest_app = typer.Typer(help="Ingest content into the knowledge base.")
query_app = typer.Typer(help="Query the knowledge base.")
worker_app = typer.Typer(help="Manage background workers.")
db_app = typer.Typer(help="Database operations.")

app.add_typer(ingest_app, name="ingest")
app.add_typer(query_app, name="query")
app.add_typer(worker_app, name="worker")
app.add_typer(db_app, name="db")


@ingest_app.command("file")
def ingest_file(path: str) -> None:
    """Ingest a file into the knowledge base."""
    from hermione.ingest.service import ingest_file as _ingest

    console.print(f"Ingesting [bold]{path}[/bold] ...")
    result = asyncio.run(_ingest(path))
    if result.failed:
        console.print(f"[red]Document {result.doc_id} failed to process.[/red]")
        raise typer.Exit(1)
    console.print(f"Document [green]{result.doc_id}[/green] ingested.")


@ingest_app.command("url")
def ingest_url(url: str) -> None:
    """Ingest a URL into the knowledge base."""
    from httpx import HTTPStatusError

    from hermione.ingest.service import ingest_url as _ingest

    console.print(f"Ingesting [bold]{url}[/bold] ...")
    try:
        result = asyncio.run(_ingest(url))
    except HTTPStatusError as exc:
        console.print(f"[red]Failed to fetch URL: {exc.response.status_code}[/red]")
        raise typer.Exit(1) from None
    if result.failed:
        console.print(f"[red]Document {result.doc_id} failed to process.[/red]")
        raise typer.Exit(1)
    console.print(f"Document [green]{result.doc_id}[/green] ingested.")


@ingest_app.command("note")
def ingest_note(
    text: str,
    title: str = typer.Option("", help="Optional title for the note."),
) -> None:
    """Ingest a short note into the knowledge base."""
    from hermione.ingest.service import ingest_note as _ingest

    console.print("Ingesting note ...")
    result = asyncio.run(_ingest(text, title=title or None))
    if result.failed:
        console.print(f"[red]Document {result.doc_id} failed to process.[/red]")
        raise typer.Exit(1)
    console.print(f"Document [green]{result.doc_id}[/green] ingested.")


@query_app.command("search")
def query_search(
    query: str,
    limit: int = typer.Option(5, help="Maximum number of results."),
    source: str = typer.Option("", help="Filter by source type (url, file, note)."),
) -> None:
    """Search the knowledge base."""
    from hermione.query.service import search

    results = asyncio.run(search(query, limit=limit, source_type=source or None))

    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    for i, r in enumerate(results, 1):
        table = Table(title=f"Result {i}", show_header=False, padding=(0, 1))
        table.add_column(style="bold cyan", width=12)
        table.add_column()
        table.add_row("Title", r.title)
        table.add_row("Score", f"{r.score:.4f}")
        table.add_row("Document", str(r.document_id))
        if r.source_meta:
            meta_str = ", ".join(f"{k}={v}" for k, v in r.source_meta.items())
            table.add_row("Source", meta_str)
        if r.summary:
            table.add_row("Summary", r.summary[:300] + ("..." if len(r.summary) > 300 else ""))
        table.add_row("Match", r.best_chunk[:300] + ("..." if len(r.best_chunk) > 300 else ""))
        console.print(table)
        console.print()


@query_app.command("answer")
def query_answer(
    question: str,
    limit: int = typer.Option(10, help="Maximum number of chunks to use as context."),
    source: str = typer.Option("", help="Filter by source type (url, file, note)."),
) -> None:
    """Ask a question and get an answer based on your knowledge base."""
    from hermione.query.service import answer

    result = asyncio.run(answer(question, limit=limit, source_type=source or None))

    console.print()
    console.print(result.text)
    console.print()

    if result.sources:
        titles = {s.title for s in result.sources}
        console.print(f"[dim]Sources: {', '.join(titles)}[/dim]")


@worker_app.command("run")
def worker_run() -> None:
    """Start background workers."""
    from hermione.workers import app as worker_app_instance

    console.print("Starting workers ...")
    asyncio.run(worker_app_instance.run_worker_async())


@db_app.command("seed")
def db_seed() -> None:
    """Seed the database with initial source types."""
    from sqlalchemy import select

    from hermione.db import async_session
    from hermione.models.knowledge import Source

    async def _seed():
        async with async_session() as session:
            for name in ("url", "file", "note"):
                exists = await session.execute(select(Source).where(Source.name == name))
                if not exists.scalar_one_or_none():
                    session.add(Source(name=name))
            await session.commit()

    asyncio.run(_seed())
    console.print("[green]Sources seeded.[/green]")


def main():
    """Hermione CLI entry point."""
    setup_logging()
    app()


if __name__ == "__main__":
    main()
