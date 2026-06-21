"""encrypted secret store for stream credentials

Revision ID: f1c3d4e5b6a7
Revises: 92b868e677e0
Create Date: 2026-06-18 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f1c3d4e5b6a7"
down_revision: Union[str, None] = "92b868e677e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "encrypted_secrets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column("streams", sa.Column("secret_id", sa.UUID(), nullable=True))
    op.create_unique_constraint("uq_streams_secret_id", "streams", ["secret_id"])
    op.create_foreign_key(
        "fk_streams_secret_id_encrypted_secrets",
        "streams",
        "encrypted_secrets",
        ["secret_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_streams_secret_id_encrypted_secrets", "streams", type_="foreignkey")
    op.drop_constraint("uq_streams_secret_id", "streams", type_="unique")
    op.drop_column("streams", "secret_id")
    op.drop_table("encrypted_secrets")
