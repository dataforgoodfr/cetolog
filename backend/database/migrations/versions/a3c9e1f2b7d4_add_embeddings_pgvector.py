"""add embeddings table (pgvector) for matching

Revision ID: a3c9e1f2b7d4
Revises: 0879077b4f35
Create Date: 2026-12-17 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision: str = "a3c9e1f2b7d4"
down_revision: str | Sequence[str] | None = "0879077b4f35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Pas d'index : recherche exacte, assez rapide au volume actuel.
    # Si elle devient lente : un index HNSW (vector_cosine_ops), voir backend/api.
    op.create_table(
        "embeddings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("photo_id", sa.Integer(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("vector", Vector(688), nullable=False),
        sa.ForeignKeyConstraint(["photo_id"], ["photos.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("photo_id", "model"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("embeddings")
    # L'extension reste : d'autres objets peuvent en dépendre
