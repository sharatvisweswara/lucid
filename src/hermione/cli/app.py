from pathlib import Path
from typing import Annotated

import click
import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from typer.core import TyperGroup

from hermione.cli.api_client import CLIAPIError, HermioneAPIClient
from hermione.cli.endpoint_config import (
    clear_backend_origin,
    load_backend_origin,
    resolve_cli_config_path,
    save_backend_origin,
)
from hermione.logging import setup_logging
from hermione.secrets import ENCRYPTION_KEY_ENV_VAR, ensure_encryption_key

app = typer.Typer(name="hermione", help="Hermione knowledge engine CLI.")
console = Console()

endpoint_app = typer.Typer(help="Configure which backend endpoint the CLI uses.")
ingest_app = typer.Typer(help="Ingest content into the knowledge base.")
docs_app = typer.Typer(help="Browse indexed documents.")
query_app = typer.Typer(help="Query the knowledge base.")
graph_app = typer.Typer(help="Explore entities and relationships.")


class _EntityGroup(TyperGroup):
    """Typer group that preserves ``graph entity <id>`` beside subcommands."""

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        command = super().get_command(ctx, cmd_name)
        if command is not None or not cmd_name.isascii() or not cmd_name.isdecimal():
            return command

        entity_id = int(cmd_name)

        def show_legacy_entity() -> None:
            if entity_id <= 0:
                console.print("[red]entity ID must be a positive integer ID.[/red]")
                raise typer.Exit(2) from None
            _show_graph_entity(entity_id)

        return click.Command(
            cmd_name,
            callback=show_legacy_entity,
            help=f"Show entity {entity_id} and its documents.",
        )


graph_entity_app = typer.Typer(
    cls=_EntityGroup,
    help="Show an entity with `entity <id>`, or curate entities by exact IDs.",
)
graph_alias_app = typer.Typer(help="Add, list, and remove entity aliases.")
feed_app = typer.Typer(help="Manage RSS feed subscriptions.")
triage_app = typer.Typer(help="Inspect and manage stream triage decisions.")
inbox_app = typer.Typer(help="Inspect Inbox items and schedule reminders.")
secrets_app = typer.Typer(help="Manage the backend encryption key and secret storage.")

app.add_typer(endpoint_app, name="endpoint")
app.add_typer(ingest_app, name="ingest")
app.add_typer(docs_app, name="docs")
app.add_typer(query_app, name="query")
app.add_typer(graph_app, name="graph")
graph_app.add_typer(graph_entity_app, name="entity")
graph_entity_app.add_typer(graph_alias_app, name="alias")
app.add_typer(feed_app, name="feed")
app.add_typer(triage_app, name="triage")
app.add_typer(inbox_app, name="inbox")
app.add_typer(secrets_app, name="secrets")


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


@inbox_app.command("list")
def inbox_list(
    segment: str = typer.Option("all", help="Inbox segment: all, archived, or snoozed."),
    limit: int = typer.Option(50, help="Maximum number of items to return."),
) -> None:
    """List Inbox items, including scheduled reminder times when present."""
    if segment not in {"all", "archived", "snoozed"}:
        console.print("[red]segment must be all, archived, or snoozed.[/red]")
        raise typer.Exit(2) from None
    try:
        with _require_api_client() as client:
            payload = client.inbox(segment=segment, limit=limit)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    items = payload["items"]
    if not items:
        console.print("[yellow]No Inbox items found.[/yellow]")
        return
    table = Table(show_header=True)
    table.add_column("ID", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Labels")
    table.add_column("Snoozed until")
    for item in items:
        document = item["document"]
        table.add_row(
            str(document["id"]),
            document["title"],
            ", ".join(item.get("triage_labels") or []),
            item.get("snoozed_until") or "",
        )
    console.print(table)


@inbox_app.command("snooze")
def inbox_snooze(
    document_id: str,
    until: str = typer.Option(..., help="Future RFC 3339 timestamp with explicit offset."),
) -> None:
    """Snooze an active Inbox item until an absolute timestamp."""
    try:
        with _require_api_client() as client:
            result = client.snooze_inbox(document_id, until)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(f"[green]Snoozed until {result['snoozed_until']}.[/green]")


@inbox_app.command("unsnooze")
def inbox_unsnooze(
    document_id: str,
    expected_until: str = typer.Option(..., help="The schedule timestamp returned by inbox list."),
) -> None:
    """Cancel exactly the schedule last observed for an Inbox item."""
    try:
        with _require_api_client() as client:
            client.cancel_inbox_snooze(document_id, expected_until)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print("[green]Reminder cancelled; item is back in Focus.[/green]")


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
    console.print(f"[green]OK[/green] {bootstrap['product_name']} {bootstrap['backend_version']}")


@endpoint_app.command("diagnostics")
def endpoint_diagnostics(
    origin: str = typer.Argument("", help="Optional backend origin; otherwise use saved origin."),
) -> None:
    """Report component readiness; exit 1 if any required component is unavailable."""
    import json

    target = origin or load_backend_origin()
    if not target:
        console.print(
            "No backend endpoint configured; run hermione endpoint set first.", markup=False
        )
        raise typer.Exit(1)
    try:
        with HermioneAPIClient(target) as client:
            report = client.diagnostics()
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    console.print(json.dumps(report, indent=2), markup=False, highlight=False)
    if not report["ready"]:
        raise typer.Exit(1)


@secrets_app.command("ensure-key")
def secrets_ensure_key(
    env_file: Annotated[
        Path | None, typer.Option(help="Private backend env file to provision.")
    ] = None,
) -> None:
    """Ensure the backend encryption key exists in the configured env file."""
    try:
        _key, path, created = ensure_encryption_key(env_file)
    except (RuntimeError, OSError) as exc:
        console.print(str(exc), markup=False)
        raise typer.Exit(1) from None
    if created:
        console.print(f"[green]{ENCRYPTION_KEY_ENV_VAR} added.[/green]")
    else:
        console.print(f"[green]{ENCRYPTION_KEY_ENV_VAR} already configured.[/green]")
    console.print(f"[dim]Env file: {path}[/dim]")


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


@query_app.command("search")
def query_search(
    query: str,
    limit: int = typer.Option(5, help="Maximum number of results."),
    source: str = typer.Option("", help="Filter by source type (url, file, note)."),
) -> None:
    """Search the knowledge base."""
    try:
        with _require_api_client() as client:
            response = client.search(query, limit=limit, source_type=source or None)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    results = response["results"]
    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    console.print(
        f"[dim]{response['total_count']} result"
        f"{'' if response['total_count'] == 1 else 's'}"
        f" • {response['search_latency_ms']} ms[/dim]"
    )
    console.print()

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
    limit: int = typer.Option(20, min=0, help="Maximum number of results."),
) -> None:
    """List extracted entities, sorted by document count."""
    try:
        with _require_api_client() as client:
            groups = client.entities(query=query, entity_type=type_filter, limit=limit)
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


def _print_entity_resolution(detail: dict[str, object], requested_id: int) -> None:
    entity = detail["entity"]
    assert isinstance(entity, dict)
    canonical_id = entity["entity_id"]
    if detail.get("resolved_from_entity_id") is not None:
        console.print(
            f"[yellow]Requested entity {requested_id} resolved to canonical entity "
            f"{canonical_id} ({entity['name']}).[/yellow]"
        )


def _show_graph_entity(entity_id: int) -> None:
    """Show an entity and all documents that mention it."""
    try:
        with _require_api_client() as client:
            detail = client.entity(entity_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None

    _print_entity_resolution(detail, entity_id)
    entity = detail["entity"]
    canonical_id = entity["entity_id"]

    docs = detail["documents"]
    if not docs:
        console.print(f"[yellow]No documents found for entity {canonical_id}.[/yellow]")
        return

    table = Table(title=f"Entity {canonical_id} — documents", show_header=True)
    table.add_column("Document ID", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Mentions", justify="right")
    for d in docs:
        table.add_row(str(d["document_id"]), d["title"], str(d["mention_count"]))
    console.print(table)


@graph_entity_app.command("merge")
def graph_entity_merge(
    source_id: int = typer.Argument(..., min=1, help="Duplicate source entity ID."),
    target_id: int = typer.Argument(..., min=1, help="Canonical entity ID to keep."),
    yes: bool = typer.Option(False, "--yes", help="Confirm the destructive merge."),
    idempotency_key: str | None = typer.Option(
        None,
        "--idempotency-key",
        help="Optional key for safely retrying this exact merge request.",
    ),
) -> None:
    """Merge one exact source entity into the exact canonical entity to keep."""
    if not yes:
        console.print(
            "[red]Refusing to merge entities without --yes.[/red] "
            "Review the exact source and canonical target IDs, then rerun with --yes."
        )
        raise typer.Exit(1) from None
    try:
        with _require_api_client() as client:
            result = client.merge_entities(source_id, target_id, idempotency_key)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    entity = result["entity"]
    status = "already resolves to" if result.get("idempotent") else "merged into"
    console.print(
        f"[green]Source entity {result.get('source_entity_id', source_id)} {status} "
        f"canonical entity {entity['entity_id']} ({entity['name']}).[/green]"
    )
    if result.get("affected_document_count") is not None:
        console.print(f"[dim]Affected documents: {result['affected_document_count']}[/dim]")


@graph_alias_app.command("add")
def graph_entity_alias_add(
    entity_id: int = typer.Argument(..., min=1, help="Canonical entity ID."),
    name: str = typer.Argument(..., help="Alternate spelling to add."),
) -> None:
    """Add an alternate spelling without changing historical mentions."""
    try:
        with _require_api_client() as client:
            result = client.add_entity_alias(entity_id, name)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    entity = result["entity"]
    alias = result["alias"]
    console.print(
        f"[green]Alias {alias['name']!r} (id={alias['alias_id']}) added to "
        f"canonical entity {entity['entity_id']} ({entity['name']}).[/green]"
    )


@graph_alias_app.command("list")
def graph_entity_alias_list(
    entity_id: int = typer.Argument(..., min=1, help="Entity ID, including a retired ID."),
) -> None:
    """List manual aliases and retained merged-source spellings."""
    try:
        with _require_api_client() as client:
            detail = client.entity_aliases(entity_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    _print_entity_resolution(detail, entity_id)
    entity = detail["entity"]
    aliases = detail["aliases"]
    if not aliases:
        console.print(f"[yellow]No aliases for canonical entity {entity['entity_id']}.[/yellow]")
        return
    table = Table(title=f"Aliases for canonical entity {entity['entity_id']} — {entity['name']}")
    table.add_column("ID", style="dim")
    table.add_column("Name", style="bold")
    table.add_column("Kind")
    for alias in aliases:
        table.add_row(
            str(alias["alias_id"]) if alias.get("alias_id") is not None else "—",
            alias["name"],
            "merged source" if alias.get("source_entity_id") is not None else "manual",
        )
    console.print(table)


@graph_alias_app.command("remove")
def graph_entity_alias_remove(
    entity_id: int = typer.Argument(..., min=1, help="Canonical entity ID."),
    alias_id: int = typer.Argument(..., min=1, help="Manual alias ID."),
    yes: bool = typer.Option(False, "--yes", help="Confirm the destructive alias removal."),
) -> None:
    """Remove one manual alias by its exact entity and alias IDs."""
    if not yes:
        console.print(
            "[red]Refusing to remove an alias without --yes.[/red] "
            "Review the exact entity and alias IDs, then rerun with --yes."
        )
        raise typer.Exit(1) from None
    try:
        with _require_api_client() as client:
            result = client.remove_entity_alias(entity_id, alias_id)
    except CLIAPIError as exc:
        _print_api_error(exc)
        raise typer.Exit(1) from None
    entity = result["entity"]
    alias = result["alias"]
    console.print(
        f"[green]Alias {alias['name']!r} (id={alias['alias_id']}) removed from "
        f"canonical entity {entity['entity_id']} ({entity['name']}).[/green]"
    )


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
