"""search relevance full-text indexes

Revision ID: 5d7b8e9c1a2f
Revises: e5f9c2a3b7d1
Create Date: 2026-06-12 00:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "5d7b8e9c1a2f"
down_revision: str | None = "e5f9c2a3b7d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "create index if not exists ix_documents_title_fts "
        "on documents using gin (to_tsvector('english', title))"
    )
    op.execute(
        "create index if not exists ix_chunks_section_fts "
        "on chunks using gin (to_tsvector('english', coalesce(section_path, '')))"
    )


def downgrade() -> None:
    op.execute("drop index if exists ix_chunks_section_fts")
    op.execute("drop index if exists ix_documents_title_fts")
