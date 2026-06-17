import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from hermione.cli.api_client import CLIAPIError, HermioneAPIClient
from hermione.cli.endpoint_config import (
    clear_backend_origin,
    load_backend_origin,
    resolve_cli_config_path,
    save_backend_origin,
)
from hermione.logging import setup_logging

app = typer.Typer(name="hermione", help="Hermione knowledge engine CLI.")
console = Console()

endpoint_app = typer.Typer(help="Configure which backend endpoint the CLI uses.")
ingest_app = typer.Typer(help="Ingest content into the knowledge base.")
docs_app = typer.Typer(help="Browse indexed documents.")
query_app = typer.Typer(help="Query the knowledge base.")
graph_app = typer.Typer(help="Explore entities and relationships.")
worker_app = typer.Typer(help="Manage background workers.")
db_app = typer.Typer(help="Database operations.")
feed_app = typer.Typer(help="Manage RSS feed subscriptions.")
triage_app = typer.Typer(help="Inspect and manage stream triage decisions.")

app.add_typer(endpoint_app, name="endpoint")
app.add_typer(ingest_app, name="ingest")
app.add_typer(docs_app, name="docs")
app.add_typer(query_app, name="query")
app.add_typer(graph_app, name="graph")
app.add_typer(worker_app, name="worker")
app.add_typer(db_app, name="db")
app.add_typer(feed_app, name="feed")
app.add_typer(triage_app, name="triage")


def _require_api_client() -> HermioneAPIClient:
    origin = load_backend_origin()
    if not origin:
        console.print(
            "[red]No backend endpoint configured.[/red]\n"
            "Run [bold]hermione endpoint set http://127.0.0.1:8000[/bold] first."
        )
        raise typer.Exit(1) from None
    return HermioneAPIClient(origin)


def _print_api_error(exc: CLIAPIError) -> None:
    console.print(f"[red]{exc.message}[/red]")


@endpoint_app.command("show")
def endpoint_show() -> None:
    """Show the backend origin currently configured for CLI commands."""
    origin = load_backend_origin()
    if not origin:
        console.print("[yellow]No backend endpoint configured.[/yellow]")
        return
    console.print(f"[green]{origin}[/green]")
    console.print(f"[dim]Config: {resolve_cli_config_path()}[/dim]")


@endpoint_app.command("clear")
def endpoint_clear() -> None:
    """Clear the saved backend origin."""
    path = clear_backend_origin()
    console.print("[green]Cleared backend endpoint.[/green]")
    console.print(f"[dim]Config: {path}[/dim]")


@endpoint_app.command("set")
def endpoint_set(origin: str) -> None:
    """Save and verify the backend origin used by CLI client commands."""
    try:
        with HermioneAPIClient(origin) as client:
            bootstrap = client.bootstrap()
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    path = save_backend_origin(origin)
    console.print(
        f"[green]Backend endpoint saved:[/green] {bootstrap['product_name']} "
        f"{bootstrap['backend_version']}"
    )
    console.print(f"[dim]Config: {path}[/dim]")


@endpoint_app.command("test")
def endpoint_test(
    origin: str = typer.Argument("", help="Optional backend origin to test."),
) -> None:
    """Test the saved backend origin or an explicit one without changing config."""
    target = origin or load_backend_origin()
    if not target:
        console.print("[red]No backend endpoint configured.[/red]")
        raise typer.Exit(1) from None
    try:
        with HermioneAPIClient(target) as client:
            bootstrap = client.bootstrap()
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(
        f"[green]OK[/green] {bootstrap['product_name']} "
        f"{bootstrap['backend_version']}"
    )


@ingest_app.command("file")
def ingest_file(path: str) -> None:
    """Ingest a file into the knowledge base."""
    console.print(f"Ingesting [bold]{path}[/bold] ...")
    try:
        with _require_api_client() as client:
            result = client.ingest_file(path)
    except (CLIAPIError, OSError) as exc:
        message = str(exc) if not isinstance(exc, CLIAPIError) else exc.message
        console.print(f"[red]{message}[/red]")
        raise typer.Exit(1) from None
    console.print(f"Document [green]{result['id']}[/green] queued with status {result['status']}.")


@ingest_app.command("url")
def ingest_url(url: str) -> None:
    """Ingest a URL into the knowledge base."""
    console.print(f"Ingesting [bold]{url}[/bold] ...")
    try:
        with _require_api_client() as client:
            result = client.ingest_url(url)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"Document [green]{result['id']}[/green] queued with status {result['status']}.")


@ingest_app.command("note")
def ingest_note(
    text: str,
    title: str = typer.Option("", help="Optional title for the note."),
) -> None:
    """Ingest a short note into the knowledge base."""
    console.print("Ingesting note ...")
    try:
        with _require_api_client() as client:
            result = client.ingest_note(text, title or None)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"Document [green]{result['id']}[/green] queued with status {result['status']}.")


@ingest_app.command("eml")
def ingest_eml(
    paths: Annotated[list[str], typer.Argument(help="One or more .eml files to ingest.")],
) -> None:
    """Upload one or more .eml files to the backend for ingestion."""
    rows = []
    had_failure = False
    with _require_api_client() as client:
        for path in paths:
            try:
                result = client.ingest_file(path)
                rows.append((path, str(result["id"]), result["status"]))
            except (CLIAPIError, OSError) as exc:
                rows.append((path, "-", str(exc)))
                had_failure = True

    table = Table(show_header=True)
    table.add_column("File", style="bold")
    table.add_column("Document", style="dim")
    table.add_column("Status", style="cyan")
    for path, doc_id, status in rows:
        table.add_row(path, doc_id, status)
    console.print(table)

    if had_failure:
        raise typer.Exit(1) from None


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
    source: str = typer.Option(
        "",
        help="Filter by source type: url, file, note, rss, email.",
    ),
) -> None:
    """List all indexed documents."""
    try:
        with _require_api_client() as client:
            payload = client.library(
                limit=limit,
                status=status or None,
                source_type=source or None,
            )
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    rows = payload["items"]
    if not rows:
        console.print("[yellow]No documents found.[/yellow]")
        return

    table = Table(show_header=True)
    table.add_column("ID", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Status", style="cyan")
    for doc in rows:
        table.add_row(str(doc["id"]), doc["title"], doc["status"])
    console.print(table)


@docs_app.command("show")
def docs_show(document_id: str) -> None:
    """Show a document's metadata, summary, abstract, body, and entities."""
    try:
        with _require_api_client() as client:
            doc = client.document(document_id)
            entities = client.document_entities(document_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    meta = Table(title="Document", show_header=False)
    meta.add_column("Field", style="bold")
    meta.add_column("Value")
    meta.add_row("ID", str(doc["id"]))
    meta.add_row("Title", doc["title"])
    meta.add_row("Status", doc["status"])
    meta.add_row("Source", doc["source_name"])
    meta.add_row("Content type", doc["content_type"])
    meta.add_row("Created", doc["created_at"])
    meta.add_row("Updated", doc["updated_at"])
    if doc.get("external_id"):
        meta.add_row("External ID", doc["external_id"])
    if doc.get("url"):
        meta.add_row("URL", doc["url"])
    if doc.get("error_message"):
        meta.add_row("Error", doc["error_message"])
    console.print(meta)

    summary = doc.get("summary") or {}
    _print_doc_section("Summary", summary.get("summary"))
    _print_doc_section("Abstract", summary.get("abstract"))
    _print_doc_section("Body", doc.get("normalized_content"))

    if entities:
        table = Table(title="Entities", show_header=True)
        table.add_column("ID", style="dim", width=6)
        table.add_column("Name", style="bold")
        table.add_column("Type", style="cyan")
        table.add_column("Mentions", justify="right")
        table.add_column("Description")
        for entity in entities:
            table.add_row(
                str(entity["entity_id"]),
                entity["name"],
                entity["entity_type"],
                str(entity["document_count"]),
                entity.get("description") or "",
            )
        console.print(table)
    else:
        console.print(Panel("[dim]None[/dim]", title="Entities"))


def _print_doc_section(title: str, value: str | None) -> None:
    content = value.strip() if value else ""
    renderable = Markdown(content) if content else "[dim]None[/dim]"
    console.print(Panel(renderable, title=title))


@docs_app.command("clean-titles")
def docs_clean_titles(
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview changes without writing them."),
) -> None:
    """This maintenance command is admin-only and not exposed over the split API."""
    _ = dry_run
    console.print(
        "[red]`hermione docs clean-titles` is admin-only in the clean split.[/red]\n"
        "Run it inside the backend environment or expose a dedicated admin endpoint later."
    )
    raise typer.Exit(1) from None


@query_app.command("search")
def query_search(
    query: str,
    limit: int = typer.Option(5, help="Maximum number of results."),
    source: str = typer.Option("", help="Filter by source type (url, file, note)."),
) -> None:
    """Search the knowledge base."""
    try:
        with _require_api_client() as client:
            results = client.search(query, limit=limit, source_type=source or None)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    for i, r in enumerate(results, 1):
        table = Table(title=f"Result {i}", show_header=False, padding=(0, 1))
        table.add_column(style="bold cyan", width=12)
        table.add_column()
        table.add_row("Title", r["title"])
        table.add_row("Score", f"{r['score']:.4f}")
        table.add_row("Document", str(r["document_id"]))
        if r.get("source_meta"):
            meta_str = ", ".join(f"{k}={v}" for k, v in r["source_meta"].items())
            table.add_row("Source", meta_str)
        if r.get("summary"):
            table.add_row(
                "Summary",
                r["summary"][:300] + ("..." if len(r["summary"]) > 300 else ""),
            )
        table.add_row(
            "Match",
            r["best_chunk"][:300] + ("..." if len(r["best_chunk"]) > 300 else ""),
        )
        console.print(table)
        console.print()


@query_app.command("answer")
def query_answer(
    question: str,
    limit: int = typer.Option(10, help="Maximum number of chunks to use as context."),
    source: str = typer.Option("", help="Filter by source type (url, file, note)."),
) -> None:
    """Ask a question and get an answer based on your knowledge base."""
    try:
        with _require_api_client() as client:
            result = client.answer(question, limit=limit, source_type=source or None)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    console.print()
    console.print(result["answer"])
    console.print()

    if result.get("citations"):
        titles = {citation["title"] for citation in result["citations"]}
        console.print(f"[dim]Sources: {', '.join(titles)}[/dim]")


@graph_app.command("entities")
def graph_entities(
    query: str = typer.Option("", help="Filter by name (substring match)."),
    type_filter: str = typer.Option("", "--type", help="Filter by entity type."),
    limit: int = typer.Option(20, help="Maximum number of results."),
) -> None:
    """List extracted entities, sorted by document count."""
    try:
        with _require_api_client() as client:
            groups = client.entities(query=query, entity_type=type_filter)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    results = [entity for group in groups for entity in group["entities"]][:limit]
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
            str(e["entity_id"]),
            e["name"],
            e["entity_type"],
            str(e["document_count"]),
            (e.get("description") or "")[:60],
        )
    console.print(table)


@graph_app.command("entity")
def graph_entity(entity_id: int) -> None:
    """Show an entity and all documents that mention it."""
    try:
        with _require_api_client() as client:
            detail = client.entity(entity_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    docs = detail["documents"]
    if not docs:
        console.print(f"[yellow]No documents found for entity {entity_id}.[/yellow]")
        return

    table = Table(title=f"Entity {entity_id} — documents", show_header=True)
    table.add_column("Document ID", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Mentions", justify="right")
    for d in docs:
        table.add_row(str(d["document_id"]), d["title"], str(d["mention_count"]))
    console.print(table)


@graph_app.command("doc-entities")
def graph_doc_entities(document_id: str) -> None:
    """Show entities extracted from a document."""
    try:
        with _require_api_client() as client:
            entities = client.document_entities(document_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    if not entities:
        console.print("[yellow]No entities found for this document.[/yellow]")
        return

    table = Table(title=f"Entities for {document_id[:8]}…", show_header=True)
    table.add_column("ID", style="dim", width=6)
    table.add_column("Name", style="bold")
    table.add_column("Type", style="cyan")
    table.add_column("Description")
    for e in entities:
        table.add_row(
            str(e["entity_id"]),
            e["name"],
            e["entity_type"],
            (e.get("description") or "")[:60],
        )
    console.print(table)


@graph_app.command("links")
def graph_links(document_id: str) -> None:
    """Show typed document-to-document relationships for a document."""
    try:
        with _require_api_client() as client:
            links = client.document_links(document_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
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
            lk["direction"],
            lk["link_type"],
            f"{lk['score']:.3f}" if lk.get("score") is not None else "",
            lk["other_title"][:50],
            (lk.get("evidence") or "")[:60],
        )
    console.print(table)


@worker_app.command("run")
def worker_run() -> None:
    """Start background workers."""
    from hermione.workers import app as worker_app_instance

    console.print("Starting workers ...")

    async def _run() -> None:
        # Procrastinate requires the app to be opened (connection pool acquired)
        # before the worker loop can run.
        async with worker_app_instance.open_async():
            await worker_app_instance.run_worker_async()

    asyncio.run(_run())


@db_app.command("apply-queue-schema")
def db_apply_queue_schema() -> None:
    """Apply procrastinate's task-queue schema if absent (idempotent backend-admin op)."""
    import psycopg

    from hermione.config import settings
    from hermione.workers import app as worker_app_instance

    raw = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(raw) as conn:
        existing = conn.execute("select to_regclass('procrastinate_jobs')").fetchone()[0]
    if existing is not None:
        console.print("[dim]Task-queue schema already present.[/dim]")
        return

    async def _apply() -> None:
        async with worker_app_instance.open_async():
            await worker_app_instance.schema_manager.apply_schema_async()

    asyncio.run(_apply())
    console.print("[green]Task-queue schema applied.[/green]")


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


@feed_app.command("add")
def feed_add(url: str) -> None:
    """Subscribe to an RSS feed."""
    try:
        with _require_api_client() as client:
            stream = client.add_rss_stream(url)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"[green]Subscribed to feed:[/green] {stream.get('title') or stream['url']}")
    console.print(f"  ID: {stream['id']}")


@feed_app.command("list")
def feed_list() -> None:
    """List all RSS feed subscriptions."""
    try:
        with _require_api_client() as client:
            streams = client.streams()
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    if not streams:
        console.print("[yellow]No feeds subscribed.[/yellow]")
        return

    for s in streams:
        last_polled = str(s["last_polled_at"])[:19] if s.get("last_polled_at") else "—"
        enabled = "enabled" if s["enabled"] else "disabled"
        console.print(f"[bold]{s.get('title') or s['url']}[/bold]")
        console.print(f"  id:          {s['id']}")
        console.print(f"  url:         {s['url']}")
        console.print(f"  status:      {enabled}, {s['consecutive_failures']} failure(s)")
        console.print(f"  last polled: {last_polled}")
        console.print()


@feed_app.command("remove")
def feed_remove(stream_id: str) -> None:
    """Remove a feed subscription (existing documents are retained but unlinked)."""
    try:
        with _require_api_client() as client:
            client.delete_stream(stream_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"[green]Removed feed {stream_id}.[/green]")
    console.print("[dim]Existing documents from this feed are retained but unlinked.[/dim]")


@feed_app.command("poll")
def feed_poll(
    stream_id: str = typer.Argument(
        "", help="Stream ID to poll (omit to poll all enabled feeds)."
    ),
) -> None:
    """Synchronously poll one or all RSS feeds."""
    try:
        with _require_api_client() as client:
            if stream_id:
                stream = client.poll_stream(stream_id)
                console.print(f"Polled [bold]{stream.get('title') or stream['url']}[/bold].")
                return
            for stream in client.streams():
                if not stream["enabled"]:
                    continue
                console.print(f"Polling [bold]{stream.get('title') or stream['url']}[/bold] ...")
                client.poll_stream(stream["id"])
                console.print("  [green]Done.[/green]")
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None


@feed_app.command("reset-cursor")
def feed_reset_cursor(stream_id: str) -> None:
    """Reset ETag/Last-Modified cursor so the next poll re-fetches all entries."""
    try:
        with _require_api_client() as client:
            client.reset_stream_cursor(stream_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"[green]Cursor reset for {stream_id}.[/green]")


@triage_app.command("list")
def triage_list(
    stream_id: str = typer.Option("", help="Filter by stream ID (UUID)."),
    limit: int = typer.Option(50, help="Maximum number of rows to return."),
) -> None:
    """List quarantined items available for review in the split deployment."""
    try:
        with _require_api_client() as client:
            payload = client.quarantine(stream=stream_id or None, limit=limit)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    rows = payload["items"]
    if not rows:
        console.print("[yellow]No quarantined items found.[/yellow]")
        return

    table = Table(show_header=True)
    table.add_column("Ledger", style="dim", width=8)
    table.add_column("Stream", style="dim")
    table.add_column("Disposition", style="cyan")
    table.add_column("Rule")
    table.add_column("Labels")
    table.add_column("Decided At")
    table.add_column("Subject")

    _disp_colors = {"indexed": "green", "quarantined": "yellow", "rejected": "red"}

    for row in rows:
        color = _disp_colors["quarantined"]
        disp_str = f"[{color}]quarantined[/{color}]"
        labels_str = ", ".join(row.get("labels") or []) if row.get("labels") else "—"
        decided_str = str(row["decided_at"])[:19]
        stream_label = (row.get("stream_title") or str(row["stream_id"]))[:24]
        subject = row.get("subject") or row["external_id"]
        subject = subject[:60]
        table.add_row(
            str(row["ledger_id"]),
            stream_label,
            disp_str,
            row["decided_by_rule"],
            labels_str,
            decided_str,
            subject,
        )

    console.print(table)


@triage_app.command("admit")
def triage_admit(ledger_id: int) -> None:
    """Admit a quarantined item: fetch from IMAP and run full ingestion pipeline."""
    console.print(f"Admitting ledger entry [bold]{ledger_id}[/bold] ...")
    try:
        with _require_api_client() as client:
            result = client.admit_quarantine(ledger_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"[green]Admitted → document {result['document_id']}[/green]")


def main():
    """Hermione CLI entry point."""
    setup_logging()
    app()


if __name__ == "__main__":
    main()
