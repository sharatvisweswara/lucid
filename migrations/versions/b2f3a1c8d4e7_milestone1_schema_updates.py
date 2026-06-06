"""milestone 1 schema updates

Revision ID: b2f3a1c8d4e7
Revises: 41a4ba9c56d9
Create Date: 2026-06-05 23:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b2f3a1c8d4e7"
down_revision: Union[str, None] = "41a4ba9c56d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_status_enum = sa.Enum("pending", "processing", "ready", "failed", name="documentstatus")


def upgrade() -> None:
    _status_enum.create(op.get_bind(), checkfirst=True)

    op.alter_column("documents", "content", new_column_name="raw_content", nullable=True)
    op.add_column(
        "documents",
        sa.Column("normalized_content", sa.Text(), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column(
            "status",
            _status_enum,
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "documents",
        sa.Column("error_message", sa.Text(), nullable=True),
    )

    # remove fixed-dimension constraint so any embedding model can be used
    op.execute("alter table chunks alter column embedding type vector using embedding::vector")

    op.execute(
        "create index ix_chunks_fts on chunks "
        "using gin(to_tsvector('english', content))"
    )


def downgrade() -> None:
    op.execute("drop index if exists ix_chunks_fts")
    op.execute(
        "alter table chunks alter column embedding type vector(1536) "
        "using embedding::vector(1536)"
    )
    op.drop_column("documents", "error_message")
    op.drop_column("documents", "status")
    op.drop_column("documents", "normalized_content")
    op.alter_column("documents", "raw_content", new_column_name="content", nullable=False)

    _status_enum.drop(op.get_bind(), checkfirst=True)
