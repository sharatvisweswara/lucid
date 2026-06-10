"""summaries: rename content to abstract, add summary column

Revision ID: f3a9c1d2e8b5
Revises: 92b868e677e0
Create Date: 2026-06-10 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3a9c1d2e8b5"
down_revision: Union[str, None] = "92b868e677e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _first_sentence(text: str) -> str:
    """Extract the first sentence from a markdown summary string."""
    # Strip leading markdown bullets / hashes before scanning.
    stripped = text.lstrip("#- \t\n")
    for sep in (". ", ".\n", "! ", "!\n", "? ", "?\n"):
        idx = stripped.find(sep)
        if idx != -1:
            return stripped[: idx + 1].strip()
    # No sentence boundary found — take the first line or truncate.
    first_line = stripped.split("\n")[0].strip()
    return first_line[:300] if first_line else stripped[:300]


def upgrade() -> None:
    # Rename content → abstract and relax the NOT NULL constraint so that
    # medium-length documents can have a summary without an abstract.
    op.alter_column("summaries", "content", new_column_name="abstract", existing_nullable=False, nullable=True)
    op.add_column("summaries", sa.Column("summary", sa.Text(), nullable=True))

    # Backfill: derive summary from the first sentence of abstract.
    # In --sql (offline) mode op.get_bind() returns a MockConnection whose
    # execute() returns None rather than a result set, so guard on rows.
    conn = op.get_bind()
    rows = conn.execute(sa.text("select id, abstract from summaries where abstract is not null"))
    if rows is not None:
        for row_id, abstract in rows:
            short = _first_sentence(abstract)
            conn.execute(
                sa.text("update summaries set summary = :s where id = :id"),
                {"s": short, "id": row_id},
            )


def downgrade() -> None:
    op.drop_column("summaries", "summary")
    op.alter_column("summaries", "abstract", new_column_name="content", existing_nullable=True, nullable=False)
