import procrastinate

from hermione.config import settings

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(
        conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://"),
        # Open lazily so the API can expose liveness/diagnostics with Postgres
        # offline; actual queue operations still require a database connection.
        min_size=0,
        max_size=4,
    ),
    import_paths=[
        "hermione.workers.pipeline",
        "hermione.workers.streams",
        "hermione.workers.intelligence",
        "hermione.workers.chat",
        "hermione.workers.snooze",
        "hermione.workers.associations",
    ],
    worker_defaults={"delete_jobs": "always"},
)
