import procrastinate

from lucid.config import settings

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(
        conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://"),
        # Open lazily so the API can expose liveness/diagnostics with Postgres
        # offline; actual queue operations still require a database connection.
        min_size=0,
        max_size=4,
    ),
    import_paths=[
        "lucid.workers.pipeline",
        "lucid.workers.streams",
        "lucid.workers.intelligence",
        "lucid.workers.chat",
        "lucid.workers.snooze",
        "lucid.workers.schedules",
        "lucid.workers.associations",
    ],
    worker_defaults={"delete_jobs": "always"},
)
