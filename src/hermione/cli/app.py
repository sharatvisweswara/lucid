import typer

from hermione.logging import setup_logging

app = typer.Typer(name="hermione", help="Hermione knowledge engine CLI.")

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
    typer.echo(f"TODO: ingest {path}")


@ingest_app.command("url")
def ingest_url(url: str) -> None:
    """Ingest a URL into the knowledge base."""
    typer.echo(f"TODO: ingest {url}")


@ingest_app.command("note")
def ingest_note(text: str) -> None:
    """Ingest a short note into the knowledge base."""
    typer.echo("TODO: ingest note")


@query_app.command("search")
def query_search(query: str) -> None:
    """Search the knowledge base."""
    typer.echo(f"TODO: search for '{query}'")


@worker_app.command("run")
def worker_run() -> None:
    """Start background workers."""
    typer.echo("TODO: start workers")


@db_app.command("seed")
def db_seed() -> None:
    """Seed the database with initial source types."""
    typer.echo("TODO: seed sources")


def main():
    """Hermione CLI entry point."""
    setup_logging()
    app()
