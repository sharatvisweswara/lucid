import asyncio

import typer
from rich.console import Console
from rich.table import Table

from hermione.logging import setup_logging

app = typer.Typer(name="hermione", help="Hermione knowledge engine CLI.")
console = Console()

ingest_app = typer.Typer(help="Ingest content into the knowledge base.")
docs_app = typer.Typer(help="Browse indexed documents.")
query_app = typer.Typer(help="Query the knowledge base.")
graph_app = typer.Typer(help="Explore entities and relationships.")
worker_app = typer.Typer(help="Manage background workers.")
db_app = typer.Typer(help="Database operations.")

app.add_typer(ingest_app, name="ingest")
app.add_typer(docs_app, name="docs")
app.add_typer(query_app, name="query")
app.add_typer(graph_app, name="graph")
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
        raise typer.Exit(1) from None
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
        raise typer.Exit(1) from None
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
        raise typer.Exit(1) from None
    console.print(f"Document [green]{result.doc_id}[/green] ingested.")


@docs_app.command("list")
def docs_list(
    limit: int = typer.Option(50, help="Maximum number of documents to return."),
    status: str = typer.Option(
        "",
        help=(
            "Filter by processing status. "
            "pending: queued, not yet started. "
            "processing: pipeline actively running. "
            "ready: fully processed and queryable. "
            "failed: pipeline error."
        ),
    ),
) -> None:
    """List all indexed documents."""
    from hermione.docs.service import list_documents
    from hermione.models.knowledge import DocumentStatus

    status_filter = None
    if status:
        try:
            status_filter = DocumentStatus[status]
        except KeyError:
            console.print(f"[red]Unknown status '{status}'. Valid values: pending, processing, ready, failed.[/red]")
            raise typer.Exit(1) from None

    rows = asyncio.run(list_documents(limit=limit, status=status_filter))
    if not rows:
        console.print("[yellow]No documents found.[/yellow]")
        return

    table = Table(show_header=True)
    table.add_column("ID", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Status", style="cyan")
    for doc in rows:
        table.add_row(str(doc.document_id), doc.title, doc.status)
    console.print(table)


@docs_app.command("clean-titles")
def docs_clean_titles(
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview changes without writing them."),
) -> None:
    """Derive clean titles for all indexed documents using the LLM."""
    from hermione.docs.service import retitle_documents

    if dry_run:
        console.print("[dim]Dry run — no changes will be written.[/dim]")

    changes = asyncio.run(retitle_documents(dry_run=dry_run))

    if not changes:
        console.print("[green]All titles are already clean.[/green]")
        return

    for doc_id, old, new in changes:
        console.print(f"[dim]{doc_id}[/dim]")
        console.print(f"  [yellow]{old}[/yellow]")
        console.print(f"  [green bold]{new}[/green bold]")

    if not dry_run:
        console.print(f"\n[green]Updated {len(changes)} title(s).[/green]")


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


@graph_app.command("entities")
def graph_entities(
    query: str = typer.Option("", help="Filter by name (substring match)."),
    type_filter: str = typer.Option("", "--type", help="Filter by entity type."),
    limit: int = typer.Option(20, help="Maximum number of results."),
) -> None:
    """List extracted entities, sorted by document count."""
    from hermione.graph.service import get_entities

    results = asyncio.run(get_entities(query=query, entity_type=type_filter, limit=limit))
    if not results:
        console.print("[yellow]No entities found.[/yellow]")
        return

    table = Table(title="Entities", show_header=True)
    table.add_column("ID", style="dim", width=6)
    table.add_column("Name", style="bold")
    table.add_column("Type", style="cyan")
    table.add_column("Docs", justify="right")
    table.add_column("Description")
    for e in results:
        table.add_row(
            str(e.entity_id),
            e.name,
            e.entity_type,
            str(e.document_count),
            (e.description or "")[:60],
        )
    console.print(table)


@graph_app.command("entity")
def graph_entity(entity_id: int) -> None:
    """Show an entity and all documents that mention it."""
    from hermione.graph.service import get_entity_documents

    docs = asyncio.run(get_entity_documents(entity_id))

    if not docs:
        console.print(f"[yellow]No documents found for entity {entity_id}.[/yellow]")
        return

    table = Table(title=f"Entity {entity_id} — documents", show_header=True)
    table.add_column("Document ID", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Mentions", justify="right")
    for d in docs:
        table.add_row(str(d.document_id), d.title, str(d.mention_count))
    console.print(table)


@graph_app.command("doc-entities")
def graph_doc_entities(document_id: str) -> None:
    """Show entities extracted from a document."""
    import uuid as _uuid

    from hermione.graph.service import get_document_entities

    try:
        doc_uuid = _uuid.UUID(document_id)
    except ValueError:
        console.print("[red]Invalid document ID format.[/red]")
        raise typer.Exit(1) from None

    entities = asyncio.run(get_document_entities(doc_uuid))
    if not entities:
        console.print("[yellow]No entities found for this document.[/yellow]")
        return

    table = Table(title=f"Entities for {document_id[:8]}…", show_header=True)
    table.add_column("ID", style="dim", width=6)
    table.add_column("Name", style="bold")
    table.add_column("Type", style="cyan")
    table.add_column("Description")
    for e in entities:
        table.add_row(str(e.entity_id), e.name, e.entity_type, (e.description or "")[:60])
    console.print(table)


@graph_app.command("links")
def graph_links(document_id: str) -> None:
    """Show typed document-to-document relationships for a document."""
    import uuid as _uuid

    from hermione.graph.service import get_document_links

    try:
        doc_uuid = _uuid.UUID(document_id)
    except ValueError:
        console.print("[red]Invalid document ID format.[/red]")
        raise typer.Exit(1) from None

    links = asyncio.run(get_document_links(doc_uuid))
    if not links:
        console.print("[yellow]No links found for this document.[/yellow]")
        return

    table = Table(title=f"Links for {document_id[:8]}…", show_header=True)
    table.add_column("Direction", style="cyan")
    table.add_column("Type", style="bold")
    table.add_column("Score", justify="right")
    table.add_column("Other Document")
    table.add_column("Evidence")
    for lk in links:
        table.add_row(
            lk.direction,
            lk.link_type,
            f"{lk.score:.3f}" if lk.score is not None else "",
            lk.other_title[:50],
            (lk.evidence or "")[:60],
        )
    console.print(table)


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
            for name in ("url", "file", "note", "rss", "email"):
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
