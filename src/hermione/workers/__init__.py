import procrastinate

from hermione.config import settings

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(
        conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://"),
    ),
    import_paths=[
        "hermione.workers.pipeline",
        "hermione.workers.streams",
        "hermione.workers.intelligence",
        "hermione.workers.chat",
        "hermione.workers.snooze",
    ],
    worker_defaults={"delete_jobs": "always"},
)
