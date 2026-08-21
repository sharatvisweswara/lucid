"""Periodic release of due Inbox snoozes."""

from datetime import UTC, datetime

from hermione.docs.service import release_due_snoozes
from hermione.workers import app


@app.periodic(cron="* * * * *")
@app.task(name="release_due_snoozes", queue="default")
async def release_due_snoozes_job(timestamp: int) -> None:  # noqa: ARG001
    """Release due reminders once per minute; the service operation is idempotent."""
    await release_due_snoozes(datetime.now(UTC))
