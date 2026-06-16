import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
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
feed_app = typer.Typer(help="Manage RSS feed subscriptions.")
mailbox_app = typer.Typer(help="Manage email (IMAP) stream subscriptions.")
github_app = typer.Typer(help="Manage GitHub repository/org stream subscriptions.")
jira_app = typer.Typer(help="Manage Jira project stream subscriptions.")
triage_app = typer.Typer(help="Inspect and manage stream triage decisions.")

app.add_typer(ingest_app, name="ingest")
app.add_typer(docs_app, name="docs")
app.add_typer(query_app, name="query")
app.add_typer(graph_app, name="graph")
app.add_typer(worker_app, name="worker")
app.add_typer(db_app, name="db")
app.add_typer(feed_app, name="feed")
app.add_typer(mailbox_app, name="mailbox")
app.add_typer(github_app, name="github")
app.add_typer(jira_app, name="jira")
app.add_typer(triage_app, name="triage")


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


@ingest_app.command("eml")
def ingest_eml(
    paths: Annotated[list[str], typer.Argument(help="One or more .eml files to ingest.")],
) -> None:
    """Ingest local .eml files without configuring an email account."""
    from hermione.ingest.service import ingest_eml_file

    async def _ingest_all():
        rows = []
        show_ids = []
        had_failure = False
        for path in paths:
            try:
                result = await ingest_eml_file(path)
                doc_id = str(result.doc_id)
                rows.append(
                    (
                        path,
                        doc_id,
                        result.status.value,
                        str(len(result.attachment_ids)),
                    )
                )
                had_failure = had_failure or result.failed
                if not result.failed:
                    show_ids.append(doc_id)
            except Exception as exc:
                rows.append((path, "-", f"failed: {exc}", "-"))
                had_failure = True
        return rows, show_ids, had_failure

    rows, show_ids, had_failure = asyncio.run(_ingest_all())

    table = Table(show_header=True)
    table.add_column("File", style="bold")
    table.add_column("Document", style="dim")
    table.add_column("Status", style="cyan")
    table.add_column("Attachments", justify="right")
    for path, doc_id, status, attachments in rows:
        table.add_row(path, doc_id, status, attachments)
    console.print(table)

    for doc_id in show_ids:
        docs_show(doc_id)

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
    from hermione.docs.service import list_documents
    from hermione.models.knowledge import DocumentStatus

    status_filter = None
    if status:
        try:
            status_filter = DocumentStatus[status]
        except KeyError:
            console.print(
                f"[red]Unknown status '{status}'. "
                "Valid values: pending, processing, ready, failed.[/red]"
            )
            raise typer.Exit(1) from None

    rows = asyncio.run(
        list_documents(limit=limit, status=status_filter, source_type=source or None)
    )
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


@docs_app.command("show")
def docs_show(document_id: str) -> None:
    """Show a document's metadata, summary, abstract, body, and entities."""
    import uuid as _uuid

    from hermione.docs.service import get_document
    from hermione.graph.service import get_document_entities

    try:
        doc_uuid = _uuid.UUID(document_id)
    except ValueError:
        console.print("[red]Invalid document ID format.[/red]")
        raise typer.Exit(1) from None

    doc = asyncio.run(get_document(doc_uuid))
    if doc is None:
        console.print(f"[yellow]No document found for {document_id}.[/yellow]")
        raise typer.Exit(1) from None

    meta = Table(title="Document", show_header=False)
    meta.add_column("Field", style="bold")
    meta.add_column("Value")
    meta.add_row("ID", str(doc.document_id))
    meta.add_row("Title", doc.title)
    meta.add_row("Status", doc.status)
    meta.add_row("Source", doc.source_kind)
    meta.add_row("Content type", doc.content_type)
    meta.add_row("Created", doc.created_at.isoformat())
    meta.add_row("Updated", doc.updated_at.isoformat())
    if doc.external_id:
        meta.add_row("External ID", doc.external_id)
    if doc.url:
        meta.add_row("URL", doc.url)
    if doc.error_message:
        meta.add_row("Error", doc.error_message)
    console.print(meta)

    _print_doc_section("Summary", doc.summary)
    _print_doc_section("Abstract", doc.abstract)
    _print_doc_section("Body", doc.normalized_content)

    entities = asyncio.run(get_document_entities(doc_uuid))
    if entities:
        table = Table(title="Entities", show_header=True)
        table.add_column("ID", style="dim", width=6)
        table.add_column("Name", style="bold")
        table.add_column("Type", style="cyan")
        table.add_column("Mentions", justify="right")
        table.add_column("Description")
        for entity in entities:
            table.add_row(
                str(entity.entity_id),
                entity.name,
                entity.entity_type,
                str(entity.document_count),
                entity.description or "",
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

    async def _run() -> None:
        # Procrastinate requires the app to be opened (connection pool acquired)
        # before the worker loop can run.
        async with worker_app_instance.open_async():
            await worker_app_instance.run_worker_async()

    asyncio.run(_run())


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
def feed_add(
    url: str,
    backfill: int = typer.Option(
        -1,
        help=(
            "Number of recent entries to ingest now. "
            "Defaults to stream_backfill_count from config. Pass 0 to skip."
        ),
    ),
) -> None:
    """Subscribe to an RSS feed."""
    import asyncio as _asyncio

    import feedparser
    from sqlalchemy.exc import IntegrityError

    from hermione.config import settings
    from hermione.ingest.streams.rss import _assert_public
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import create_stream, ingest_stream_item

    effective_backfill = backfill if backfill >= 0 else settings.stream_backfill_count

    async def _add():
        try:
            _assert_public(url)
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1) from None

        try:
            parsed = await _asyncio.get_event_loop().run_in_executor(
                None, lambda: feedparser.parse(url)
            )
        except Exception as exc:
            console.print(f"[red]Failed to fetch feed: {exc}[/red]")
            raise typer.Exit(1) from None

        title = (getattr(parsed.feed, "title", "") or url).strip() or url
        entries = list(parsed.entries or [])

        try:
            stream = await create_stream(kind=StreamKind.rss, url=url, title=title)
            console.print(f"[green]Subscribed to feed:[/green] {title}")
            console.print(f"  ID: {stream.id}")
        except IntegrityError:
            console.print(f"[yellow]Feed already exists:[/yellow] {url}")
            return

        if effective_backfill > 0 and entries:
            to_ingest = entries[:effective_backfill]
            console.print(f"Backfilling {len(to_ingest)} entries ...")
            from hermione.ingest.streams.rss import acquire_rss_entry, rss_entry_external_id

            count = 0
            for entry in to_ingest:
                ext_id = rss_entry_external_id(entry)
                if ext_id is None:
                    continue
                try:
                    acquired = await acquire_rss_entry(entry, parsed.feed)
                    await ingest_stream_item(acquired, "rss", stream.id, ext_id)
                    count += 1
                except Exception as exc:
                    console.print(f"[yellow]  skipped entry {ext_id}: {exc}[/yellow]")
            console.print(f"[green]Backfilled {count} entries.[/green]")

    asyncio.run(_add())


@feed_app.command("list")
def feed_list() -> None:
    """List all RSS feed subscriptions."""
    from hermione.streams.service import get_streams

    async def _list():
        return await get_streams()

    streams = asyncio.run(_list())

    if not streams:
        console.print("[yellow]No feeds subscribed.[/yellow]")
        return

    for s in streams:
        last_polled = str(s.last_polled_at)[:19] if s.last_polled_at else "—"
        enabled = "enabled" if s.enabled else "disabled"
        console.print(f"[bold]{s.title or s.url}[/bold]")
        console.print(f"  id:          {s.id}")
        console.print(f"  url:         {s.url}")
        console.print(f"  status:      {enabled}, {s.consecutive_failures} failure(s)")
        console.print(f"  last polled: {last_polled}")
        console.print()


@feed_app.command("remove")
def feed_remove(stream_id: str) -> None:
    """Remove a feed subscription (existing documents are retained but unlinked)."""
    import uuid as _uuid

    from hermione.streams.service import delete_stream, get_streams

    async def _remove():
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None

        streams = await get_streams()
        if not any(s.id == sid for s in streams):
            console.print(f"[yellow]No stream found with ID {stream_id}.[/yellow]")
            return

        await delete_stream(sid)
        console.print(f"[green]Removed feed {stream_id}.[/green]")
        console.print("[dim]Existing documents from this feed are retained but unlinked.[/dim]")

    asyncio.run(_remove())


@feed_app.command("poll")
def feed_poll(
    stream_id: str = typer.Argument(
        "", help="Stream ID to poll (omit to poll all enabled feeds)."
    ),
) -> None:
    """Synchronously poll one or all RSS feeds."""
    import uuid as _uuid

    from hermione.streams.service import get_streams, poll_rss_stream

    async def _poll():
        if stream_id:
            try:
                sid = _uuid.UUID(stream_id)
            except ValueError:
                console.print("[red]Invalid stream ID format.[/red]")
                raise typer.Exit(1) from None
            streams = await get_streams()
            to_poll = [s for s in streams if s.id == sid]
            if not to_poll:
                console.print(f"[yellow]No stream found with ID {stream_id}.[/yellow]")
                return
        else:
            to_poll = await get_streams(enabled_only=True)

        for s in to_poll:
            console.print(f"Polling [bold]{s.title or s.url}[/bold] ...")
            try:
                await poll_rss_stream(s)
                console.print("  [green]Done.[/green]")
            except Exception as exc:
                console.print(f"  [red]Failed: {exc}[/red]")

    asyncio.run(_poll())


@feed_app.command("reset-cursor")
def feed_reset_cursor(stream_id: str) -> None:
    """Reset ETag/Last-Modified cursor so the next poll re-fetches all entries."""
    import uuid as _uuid

    from hermione.streams.service import reset_stream_cursor

    async def _reset():
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None
        await reset_stream_cursor(sid)
        console.print(f"[green]Cursor reset for {stream_id}.[/green]")

    asyncio.run(_reset())


@mailbox_app.command("add")
def mailbox_add(
    username: str = typer.Argument(help="IMAP username (email address)."),
    host: str = typer.Argument(help="IMAP server hostname."),
    port: int = typer.Option(993, help="IMAP port (default 993 for IMAPS)."),
    mailboxes: str = typer.Option("INBOX", help="Comma-separated list of mailboxes to poll."),
    password: str = typer.Option(
        None,
        help=(
            "IMAP password. If omitted and a credential already exists in the OS keyring "
            "for this username/host, that credential is reused. Otherwise you will be prompted."
        ),
    ),
) -> None:
    """Subscribe to an IMAP email account.

    Keyring key: service=hermione:imap:<host>, username=<username>.
    If the keyring already holds a credential for that key, no password prompt is shown.
    The password is never written to the database or logs.
    """
    import keyring
    from sqlalchemy.exc import IntegrityError

    from hermione.ingest.streams.imap import _assert_public_host
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import create_stream

    try:
        _assert_public_host(host)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from None

    mailbox_list = [m.strip() for m in mailboxes.split(",") if m.strip()]
    secret_ref = f"hermione:imap:{host}"

    # Reuse existing keyring credential if present; only prompt when absent.
    if password is None:
        password = keyring.get_password(secret_ref, username)
        if password is None:
            password = typer.prompt(f"Password for {username}", hide_input=True)
            keyring.set_password(secret_ref, username, password)
            console.print("[dim]Password stored in OS keyring.[/dim]")
        else:
            console.print("[dim]Using existing credential from OS keyring.[/dim]")
    else:
        keyring.set_password(secret_ref, username, password)
        console.print("[dim]Password stored in OS keyring.[/dim]")

    config = {
        "host": host,
        "port": port,
        "username": username,
        "secret_ref": secret_ref,
        "mailboxes": mailbox_list,
    }

    url = f"imap://{host}"

    async def _add():
        try:
            stream = await create_stream(
                kind=StreamKind.email,
                url=url,
                title=f"{username} ({host})",
                config=config,
            )
            console.print(f"[green]Subscribed to mailbox:[/green] {username} on {host}")
            console.print(f"  Stream ID: {stream.id}")
            console.print(f"  Mailboxes: {', '.join(mailbox_list)}")
            console.print(
                "[dim]Password stored in OS keyring. Not written to database or logs.[/dim]"
            )
        except IntegrityError:
            console.print(
                f"[yellow]Email stream already exists for {username} on {host}.[/yellow]"
            )

    asyncio.run(_add())


@mailbox_app.command("list")
def mailbox_list_cmd() -> None:
    """List all email (IMAP) stream subscriptions."""
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams

    streams = asyncio.run(get_streams(kind=StreamKind.email))

    if not streams:
        console.print("[yellow]No email streams subscribed.[/yellow]")
        return

    for s in streams:
        cfg = s.config or {}
        last_polled = str(s.last_polled_at)[:19] if s.last_polled_at else "—"
        mailboxes_str = ", ".join(cfg.get("mailboxes", []))
        enabled = "enabled" if s.enabled else "disabled"
        console.print(f"[bold]{s.title or s.url}[/bold]")
        console.print(f"  id:          {s.id}")
        console.print(f"  host:        {cfg.get('host', s.url)}")
        console.print(f"  username:    {cfg.get('username', '—')}")
        console.print(f"  mailboxes:   {mailboxes_str or '—'}")
        console.print(f"  status:      {enabled}, {s.consecutive_failures} failure(s)")
        console.print(f"  last polled: {last_polled}")
        console.print()


@mailbox_app.command("remove")
def mailbox_remove(stream_id: str) -> None:
    """Remove an email stream subscription (existing documents are retained)."""
    import uuid as _uuid

    from hermione.streams.service import delete_stream, get_streams

    async def _remove():
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None

        streams = await get_streams()
        if not any(s.id == sid for s in streams):
            console.print(f"[yellow]No stream found with ID {stream_id}.[/yellow]")
            return

        await delete_stream(sid)
        console.print(f"[green]Removed email stream {stream_id}.[/green]")
        console.print("[dim]Existing documents are retained but unlinked.[/dim]")

    asyncio.run(_remove())


@mailbox_app.command("poll")
def mailbox_poll(
    stream_id: str = typer.Argument(
        "", help="Stream ID to poll (omit to poll all enabled mailboxes)."
    ),
) -> None:
    """Synchronously poll one or all email streams."""
    import uuid as _uuid

    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams, poll_email_stream

    async def _poll():
        if stream_id:
            try:
                sid = _uuid.UUID(stream_id)
            except ValueError:
                console.print("[red]Invalid stream ID format.[/red]")
                raise typer.Exit(1) from None
            streams = await get_streams(kind=StreamKind.email)
            to_poll = [s for s in streams if s.id == sid]
            if not to_poll:
                console.print(f"[yellow]No email stream found with ID {stream_id}.[/yellow]")
                return
        else:
            to_poll = await get_streams(kind=StreamKind.email, enabled_only=True)

        for s in to_poll:
            console.print(f"Polling [bold]{s.title or s.url}[/bold] ...")
            try:
                await poll_email_stream(s)
                console.print("  [green]Done.[/green]")
            except Exception as exc:
                console.print(f"  [red]Failed: {exc}[/red]")

    asyncio.run(_poll())


@mailbox_app.command("reset-cursor")
def mailbox_reset_cursor(stream_id: str) -> None:
    """Reset the UID cursor so the next poll re-fetches all messages."""
    import uuid as _uuid

    from hermione.streams.service import reset_stream_cursor

    async def _reset():
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None
        await reset_stream_cursor(sid)
        console.print(f"[green]Cursor reset for {stream_id}.[/green]")

    asyncio.run(_reset())


@github_app.command("add")
def github_add(
    owner_repo: str = typer.Argument(
        help="Repository in 'owner/repo' format (e.g. acme/backend).",
    ),
    token: str = typer.Option(
        None,
        help=(
            "GitHub personal access token. If omitted and a credential already exists in the "
            "OS keyring for this repo, that credential is reused. Otherwise you will be prompted."
        ),
    ),
) -> None:
    """Subscribe to a GitHub repository.

    Keyring key: service=hermione:github:<owner>:<repo>, username='token'.
    The PAT is never written to the database or logs.
    """
    import keyring
    from sqlalchemy.exc import IntegrityError

    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import create_stream

    safe_key = owner_repo.replace("/", ":")
    secret_ref = f"hermione:github:{safe_key}"
    url = f"https://github.com/{owner_repo}"

    if token is None:
        token = keyring.get_password(secret_ref, "token")
        if token is None:
            token = typer.prompt("GitHub personal access token", hide_input=True)
            keyring.set_password(secret_ref, "token", token)
            console.print("[dim]Token stored in OS keyring.[/dim]")
        else:
            console.print("[dim]Using existing credential from OS keyring.[/dim]")
    else:
        keyring.set_password(secret_ref, "token", token)
        console.print("[dim]Token stored in OS keyring.[/dim]")

    config = {
        "repos": [owner_repo],
        "secret_ref": secret_ref,
    }

    async def _add():
        try:
            stream = await create_stream(
                kind=StreamKind.github,
                url=url,
                title=owner_repo,
                config=config,
            )
            console.print(f"[green]Subscribed to GitHub repo:[/green] {owner_repo}")
            console.print(f"  Stream ID: {stream.id}")
            console.print("[dim]Token stored in OS keyring. Not in database or logs.[/dim]")
        except IntegrityError:
            console.print(f"[yellow]GitHub stream already exists for {owner_repo}.[/yellow]")

    asyncio.run(_add())


@github_app.command("list")
def github_list() -> None:
    """List all GitHub stream subscriptions."""
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams

    streams = asyncio.run(get_streams(kind=StreamKind.github))

    if not streams:
        console.print("[yellow]No GitHub streams subscribed.[/yellow]")
        return

    for s in streams:
        cfg = s.config or {}
        last_polled = str(s.last_polled_at)[:19] if s.last_polled_at else "—"
        repos_str = ", ".join(cfg.get("repos", []))
        enabled = "enabled" if s.enabled else "disabled"
        console.print(f"[bold]{s.title or s.url}[/bold]")
        console.print(f"  id:          {s.id}")
        console.print(f"  repos:       {repos_str or '—'}")
        console.print(f"  status:      {enabled}, {s.consecutive_failures} failure(s)")
        console.print(f"  last polled: {last_polled}")
        console.print()


@github_app.command("remove")
def github_remove(stream_id: str) -> None:
    """Remove a GitHub stream subscription (existing documents are retained)."""
    import uuid as _uuid

    from hermione.streams.service import delete_stream, get_streams

    async def _remove():
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None

        streams = await get_streams()
        if not any(s.id == sid for s in streams):
            console.print(f"[yellow]No stream found with ID {stream_id}.[/yellow]")
            return

        await delete_stream(sid)
        console.print(f"[green]Removed GitHub stream {stream_id}.[/green]")
        console.print("[dim]Existing documents are retained but unlinked.[/dim]")

    asyncio.run(_remove())


@github_app.command("poll")
def github_poll(
    stream_id: str = typer.Argument(
        "", help="Stream ID to poll (omit to poll all enabled GitHub streams)."
    ),
) -> None:
    """Synchronously poll one or all GitHub streams."""
    import uuid as _uuid

    from hermione.ingest.streams.github import poll_github_stream
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams

    async def _poll():
        if stream_id:
            try:
                sid = _uuid.UUID(stream_id)
            except ValueError:
                console.print("[red]Invalid stream ID format.[/red]")
                raise typer.Exit(1) from None
            streams = await get_streams(kind=StreamKind.github)
            to_poll = [s for s in streams if s.id == sid]
            if not to_poll:
                console.print(f"[yellow]No GitHub stream found with ID {stream_id}.[/yellow]")
                return
        else:
            to_poll = await get_streams(kind=StreamKind.github, enabled_only=True)

        for s in to_poll:
            console.print(f"Polling [bold]{s.title or s.url}[/bold] ...")
            try:
                await poll_github_stream(s)
                console.print("  [green]Done.[/green]")
            except Exception as exc:
                console.print(f"  [red]Failed: {exc}[/red]")

    asyncio.run(_poll())


@jira_app.command("add")
def jira_add(
    site_url: str = typer.Argument(
        help="Jira site URL (e.g. https://myteam.atlassian.net).",
    ),
    project: str = typer.Argument(
        help="Jira project key (e.g. ENG).",
    ),
    jql: str = typer.Option(
        "",
        help="Optional JQL filter. Overrides the default 'project = PROJECT' query.",
    ),
    email: str = typer.Option(
        "",
        help="Jira account email address. Required for API token authentication.",
    ),
    token: str = typer.Option(
        None,
        help=(
            "Jira API token. If omitted and a credential already exists in the OS keyring "
            "for this site, that credential is reused. Otherwise you will be prompted."
        ),
    ),
) -> None:
    """Subscribe to a Jira project.

    Keyring key: service=hermione:jira:<site_host>, username='token'.
    The API token is never written to the database or logs.
    """
    from urllib.parse import urlparse

    import keyring
    from sqlalchemy.exc import IntegrityError

    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import create_stream

    try:
        site_host = urlparse(site_url).hostname or site_url
    except Exception:
        site_host = site_url

    secret_ref = f"hermione:jira:{site_host}"

    if not email:
        email = typer.prompt("Jira account email")

    if token is None:
        token = keyring.get_password(secret_ref, "token")
        if token is None:
            token = typer.prompt("Jira API token", hide_input=True)
            keyring.set_password(secret_ref, "token", token)
            console.print("[dim]Token stored in OS keyring.[/dim]")
        else:
            console.print("[dim]Using existing credential from OS keyring.[/dim]")
    else:
        keyring.set_password(secret_ref, "token", token)
        console.print("[dim]Token stored in OS keyring.[/dim]")

    config: dict = {
        "site_url": site_url,
        "email": email,
        "project": project,
        "secret_ref": secret_ref,
    }
    if jql:
        config["jql"] = jql

    url = f"{site_url.rstrip('/')}/{project}"
    title = f"{project} ({site_host})"

    async def _add():
        try:
            stream = await create_stream(
                kind=StreamKind.jira,
                url=url,
                title=title,
                config=config,
            )
            console.print(f"[green]Subscribed to Jira project:[/green] {project} on {site_url}")
            console.print(f"  Stream ID: {stream.id}")
            if jql:
                console.print(f"  JQL:       {jql}")
            console.print("[dim]Token stored in OS keyring. Not in database or logs.[/dim]")
        except IntegrityError:
            console.print(
                f"[yellow]Jira stream already exists for {project} on {site_url}.[/yellow]"
            )

    asyncio.run(_add())


@jira_app.command("list")
def jira_list() -> None:
    """List all Jira stream subscriptions."""
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams

    streams = asyncio.run(get_streams(kind=StreamKind.jira))

    if not streams:
        console.print("[yellow]No Jira streams subscribed.[/yellow]")
        return

    for s in streams:
        cfg = s.config or {}
        last_polled = str(s.last_polled_at)[:19] if s.last_polled_at else "—"
        enabled = "enabled" if s.enabled else "disabled"
        console.print(f"[bold]{s.title or s.url}[/bold]")
        console.print(f"  id:          {s.id}")
        console.print(f"  site:        {cfg.get('site_url', s.url)}")
        console.print(f"  project:     {cfg.get('project', '—')}")
        if cfg.get("jql"):
            console.print(f"  jql:         {cfg['jql']}")
        console.print(f"  status:      {enabled}, {s.consecutive_failures} failure(s)")
        console.print(f"  last polled: {last_polled}")
        console.print()


@jira_app.command("remove")
def jira_remove(stream_id: str) -> None:
    """Remove a Jira stream subscription (existing documents are retained)."""
    import uuid as _uuid

    from hermione.streams.service import delete_stream, get_streams

    async def _remove():
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None

        streams = await get_streams()
        if not any(s.id == sid for s in streams):
            console.print(f"[yellow]No stream found with ID {stream_id}.[/yellow]")
            return

        await delete_stream(sid)
        console.print(f"[green]Removed Jira stream {stream_id}.[/green]")
        console.print("[dim]Existing documents are retained but unlinked.[/dim]")

    asyncio.run(_remove())


@jira_app.command("poll")
def jira_poll(
    stream_id: str = typer.Argument(
        "", help="Stream ID to poll (omit to poll all enabled Jira streams)."
    ),
) -> None:
    """Synchronously poll one or all Jira streams."""
    import uuid as _uuid

    from hermione.ingest.streams.jira import poll_jira_stream
    from hermione.models.knowledge import StreamKind
    from hermione.streams.service import get_streams

    async def _poll():
        if stream_id:
            try:
                sid = _uuid.UUID(stream_id)
            except ValueError:
                console.print("[red]Invalid stream ID format.[/red]")
                raise typer.Exit(1) from None
            streams = await get_streams(kind=StreamKind.jira)
            to_poll = [s for s in streams if s.id == sid]
            if not to_poll:
                console.print(f"[yellow]No Jira stream found with ID {stream_id}.[/yellow]")
                return
        else:
            to_poll = await get_streams(kind=StreamKind.jira, enabled_only=True)

        for s in to_poll:
            console.print(f"Polling [bold]{s.title or s.url}[/bold] ...")
            try:
                await poll_jira_stream(s)
                console.print("  [green]Done.[/green]")
            except Exception as exc:
                console.print(f"  [red]Failed: {exc}[/red]")

    asyncio.run(_poll())


@triage_app.command("list")
def triage_list(
    disposition: str = typer.Option(
        "",
        help="Filter by disposition: indexed, quarantined, rejected.",
    ),
    stream_id: str = typer.Option("", help="Filter by stream ID (UUID)."),
    limit: int = typer.Option(50, help="Maximum number of rows to return."),
) -> None:
    """List triage ledger entries."""
    import uuid as _uuid

    from hermione.models.knowledge import TriageDisposition
    from hermione.triage.service import get_ledger_entries

    disp_filter = None
    if disposition:
        try:
            disp_filter = TriageDisposition[disposition]
        except KeyError:
            console.print(
                f"[red]Unknown disposition '{disposition}'."
                " Valid values: indexed, quarantined, rejected.[/red]"
            )
            raise typer.Exit(1) from None

    sid = None
    if stream_id:
        try:
            sid = _uuid.UUID(stream_id)
        except ValueError:
            console.print("[red]Invalid stream ID format.[/red]")
            raise typer.Exit(1) from None

    rows = asyncio.run(get_ledger_entries(stream_id=sid, disposition=disp_filter, limit=limit))
    if not rows:
        console.print("[yellow]No ledger entries found.[/yellow]")
        return

    table = Table(show_header=True)
    table.add_column("ID", style="dim", width=8)
    table.add_column("Stream", style="dim")
    table.add_column("Disposition", style="cyan")
    table.add_column("Rule")
    table.add_column("Labels")
    table.add_column("Decided At")
    table.add_column("Subject")

    _disp_colors = {"indexed": "green", "quarantined": "yellow", "rejected": "red"}

    for row in rows:
        color = _disp_colors.get(row.disposition, "white")
        disp_str = f"[{color}]{row.disposition}[/{color}]"
        labels_str = ", ".join(row.labels) if row.labels else "—"
        decided_str = str(row.decided_at)[:19]
        stream_label = (row.stream_title or str(row.stream_id))[:24]
        subject = (row.message_ref or {}).get("subject") or row.external_id
        subject = subject[:60]
        table.add_row(
            str(row.id),
            stream_label,
            disp_str,
            row.decided_by_rule,
            labels_str,
            decided_str,
            subject,
        )

    console.print(table)


@triage_app.command("admit")
def triage_admit(ledger_id: int) -> None:
    """Admit a quarantined item: fetch from IMAP and run full ingestion pipeline."""
    from hermione.triage.service import admit_quarantined

    console.print(f"Admitting ledger entry [bold]{ledger_id}[/bold] ...")
    try:
        doc_id = asyncio.run(admit_quarantined(ledger_id))
        console.print(f"[green]Admitted → document {doc_id}[/green]")
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from None


# ---------------------------------------------------------------------------
# Instance lifecycle: up / reset
# ---------------------------------------------------------------------------


@app.command("up")
def instance_up(
    instance: str = typer.Option("default", "--instance", "-i", help="Instance name."),
    ui: bool = typer.Option(
        False, "--ui", help="Also start the web UI (Vite) and open it in a browser."
    ),
    reload: bool = typer.Option(
        False, "--reload", help="Restart the API and worker on source changes (dev)."
    ),
) -> None:
    """Start a named Hermione instance (embedded Postgres, API server, and worker)."""
    import contextlib
    import os
    import signal
    import subprocess
    import webbrowser
    from pathlib import Path

    from hermione.launcher import (
        add_quiet_progress_env,
        allocate_free_port,
        build_api_command,
        build_database_url,
        build_instance_env,
        build_worker_command,
        check_ollama,
        ensure_database,
        ensure_procrastinate_schema,
        ensure_web_deps,
        public_loopback_url,
        resolve_data_root,
        resolve_pgdata,
        run_migrations,
        start_postgres,
        stop_postgres,
        wait_for_port,
        write_instance_env,
    )

    # Step 1 — data root
    data_root = resolve_data_root(instance)
    pgdata = resolve_pgdata(data_root)
    console.print(f"[dim]Data root: {data_root}[/dim]")

    # Step 2 — ports
    api_port = allocate_free_port()
    ui_port = allocate_free_port() if ui else None
    console.print(f"[dim]PGDATA: {pgdata}  API port: {api_port}[/dim]")

    # Step 3 — Postgres
    console.print(f"Starting Postgres for instance [bold]{instance}[/bold] ...")
    postgres = None
    try:
        postgres = start_postgres(pgdata)
    except Exception as exc:
        console.print(f"[red]Embedded Postgres start failed: {exc}[/red]")
        raise typer.Exit(1) from None

    # Step 4 — create DB + migrate
    console.print("Preparing database ...")
    try:
        ensure_database(postgres)
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        stop_postgres(postgres)
        raise typer.Exit(1) from None

    db_url = build_database_url(postgres, "hermione")
    env_vars = build_instance_env(db_url=db_url, api_port=api_port)
    env_file = write_instance_env(data_root, env_vars)

    console.print("Running migrations ...")
    try:
        run_migrations(db_url, env_file)
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]Migrations failed: {exc}[/red]")
        stop_postgres(postgres)
        raise typer.Exit(1) from None

    console.print("Ensuring worker (procrastinate) schema ...")
    if ensure_procrastinate_schema(db_url):
        console.print("[green]Worker schema applied.[/green]")

    # Step 5 — Ollama preflight
    console.print("Checking Ollama ...")
    from hermione.config import settings

    result = check_ollama(
        embedding_model=settings.embedding_model,
        llm_model=settings.llm_model,
    )
    if not result.ok:
        console.print(f"[red]{result.message}[/red]")
        stop_postgres(postgres)
        raise typer.Exit(1) from None
    console.print("[green]Ollama OK.[/green]")

    # Step 6 — start child processes
    child_env = add_quiet_progress_env(os.environ.copy())
    child_env["HERMIONE_ENV_FILE"] = str(env_file)
    child_env["DATABASE_URL"] = db_url
    child_env["HERMIONE_API_PORT"] = str(api_port)
    child_env["CORS_ORIGINS"] = env_vars["CORS_ORIGINS"]

    # Each child runs in its own session (process group) via start_new_session
    # so teardown can signal the whole group — uv/npm and their grandchildren —
    # rather than just the immediate wrapper process.
    procs: list[subprocess.Popen] = []

    def _terminate_all() -> None:
        for proc in procs:
            with contextlib.suppress(Exception):
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        for proc in procs:
            with contextlib.suppress(Exception):
                proc.wait(timeout=10)
        for proc in procs:
            if proc.poll() is None:
                with contextlib.suppress(Exception):
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)

    reload_note = " (reload on)" if reload else ""
    console.print(f"Starting API on {public_loopback_url(api_port)}{reload_note} ...")
    api_proc = subprocess.Popen(
        build_api_command(api_port, reload=reload),
        env=child_env,
        start_new_session=True,
    )
    procs.append(api_proc)

    console.print(f"Starting worker{reload_note} ...")
    worker_proc = subprocess.Popen(
        build_worker_command(reload=reload),
        env=child_env,
        start_new_session=True,
    )
    procs.append(worker_proc)

    ui_line = ""
    if ui:
        web_dir = Path("web")
        console.print("Ensuring web UI dependencies ...")
        try:
            if ensure_web_deps(web_dir):
                console.print("[green]Installed web dependencies.[/green]")
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            console.print(f"[red]Could not prepare web UI: {exc}[/red]")
            _terminate_all()
            with contextlib.suppress(Exception):
                stop_postgres(postgres)
            raise typer.Exit(1) from None

        # Point the UI at the real instance API. Without VITE_DATA_CLIENT=http the
        # web app falls back to its mock data client and shows fixture data.
        ui_env = {
            **child_env,
            "VITE_API_PROXY_TARGET": f"http://127.0.0.1:{api_port}",
            "VITE_DATA_CLIENT": "http",
        }
        console.print(f"Starting web UI on {public_loopback_url(ui_port)} ...")
        ui_proc = subprocess.Popen(
            ["npm", "run", "dev", "--", "--port", str(ui_port), "--strictPort"],
            cwd=web_dir,
            env=ui_env,
            start_new_session=True,
        )
        procs.append(ui_proc)
        with contextlib.suppress(Exception):
            wait_for_port(ui_port, timeout=60.0)
            webbrowser.open(public_loopback_url(ui_port))
        ui_line = f"  UI:   {public_loopback_url(ui_port)}\n"

    console.print(
        f"\n[green bold]Hermione '{instance}' is running.[/green bold]\n"
        f"  API:  {public_loopback_url(api_port)}\n"
        f"{ui_line}"
        f"  DB:   {db_url}\n"
        f"  Env:  {env_file}\n"
        "\nPress Ctrl-C to stop."
    )

    # Step 7 — teardown on SIGINT/SIGTERM or unexpected API exit
    def _stop(signum, frame):  # noqa: ANN001
        console.print("\n[yellow]Shutting down ...[/yellow]")
        _terminate_all()
        with contextlib.suppress(Exception):
            stop_postgres(postgres)
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    # Block until the API process exits, then always clean up.
    # Without this finally, an unexpected API exit (crash or reload failure)
    # leaves the worker and embedded Postgres running as orphans.
    try:
        api_proc.wait()
    finally:
        _terminate_all()
        with contextlib.suppress(Exception):
            stop_postgres(postgres)


@app.command("desktop-backend")
def desktop_backend(
    instance: str = typer.Option("desktop", "--instance", "-i", help="Instance name."),
    reload: bool = typer.Option(
        False, "--reload", help="Restart the API and worker on source changes (dev)."
    ),
) -> None:
    """Run the backend sidecar used by the Tauri desktop shell."""
    from hermione.launcher import run_desktop_backend

    try:
        run_desktop_backend(instance=instance, reload=reload)
    except Exception as exc:
        console.print(f"[red]Desktop backend failed: {exc}[/red]")
        raise typer.Exit(1) from None


@app.command("reset")
def instance_reset(
    instance: str = typer.Option(
        ..., "--instance", "-i", help="Instance name to reset (required)."
    ),
) -> None:
    """Destroy the embedded Postgres data directory for a named instance."""
    from hermione.launcher import delete_pgdata, resolve_data_root, resolve_pgdata

    data_root = resolve_data_root(instance)
    pgdata = resolve_pgdata(data_root)
    confirmed = typer.confirm(
        f"This will permanently delete all data for instance '{instance}' "
        f"(PGDATA: {pgdata}). Continue?"
    )
    if not confirmed:
        console.print("[yellow]Aborted.[/yellow]")
        raise typer.Exit(0)

    console.print(f"Destroying instance [bold]{instance}[/bold] ...")
    delete_pgdata(pgdata)
    env_file = data_root / ".env"
    if env_file.exists():
        env_file.unlink()

    console.print(f"[green]Instance '{instance}' has been reset.[/green]")


def main():
    """Hermione CLI entry point."""
    setup_logging()
    app()


if __name__ == "__main__":
    main()
