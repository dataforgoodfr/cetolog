"""add sessions and matches, link photos to the bucket

Revision ID: c5d2f8a1e6b3
Revises: a3c9e1f2b7d4
Create Date: 2026-12-29 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "c5d2f8a1e6b3"
down_revision: str | Sequence[str] | None = "a3c9e1f2b7d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("site", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("date", "number"),
    )

    op.add_column("photos", sa.Column("storage_key", sa.Text(), nullable=True))
    op.add_column(
        "photos",
        sa.Column(
            "is_reference", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.add_column("photos", sa.Column("session_id", sa.Integer(), nullable=True))
    op.add_column("photos", sa.Column("local_number", sa.Integer(), nullable=True))

    # Jusqu'ici, la base ne contient que le catalogue
    op.execute("UPDATE photos SET is_reference = true")
    op.execute("UPDATE photos SET side = right(side, 1) WHERE side IN ('DD', 'DG')")
    # Un seul nom diffère du bucket, où TUTR05558 a été corrigé en TUTR0558
    op.execute(
        "UPDATE photos SET storage_key = 'catalogue/' || delivery || '/' "
        "|| replace(original_filename, 'TUTR05558', 'TUTR0558') "
        "WHERE delivery LIKE 'catalogue_%'"
    )

    op.create_unique_constraint("photos_storage_key_key", "photos", ["storage_key"])
    op.create_foreign_key(
        "photos_session_id_fkey", "photos", "sessions", ["session_id"], ["id"]
    )
    op.create_index("ix_photos_session", "photos", ["session_id", "local_number"])

    op.create_table(
        "matches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("local_number", sa.Integer(), nullable=False),
        sa.Column("candidates", JSONB(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("recipe_version", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column("decision", sa.Text(), nullable=True),
        sa.Column("individual_id", sa.Integer(), nullable=True),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "decision IN ('match', 'new', 'doubt')", name="ck_matches_decision"
        ),
        sa.CheckConstraint(
            "decision IS NULL OR (decision = 'doubt') = (individual_id IS NULL)",
            name="ck_matches_individual",
        ),
        sa.ForeignKeyConstraint(["individual_id"], ["individuals.id"]),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_matches_dauphin", "matches", ["session_id", "local_number", "id"]
    )


def downgrade() -> None:
    """Downgrade schema. `side` reste en D/G."""
    op.drop_table("matches")
    op.drop_index("ix_photos_session", table_name="photos")
    op.drop_constraint("photos_session_id_fkey", "photos", type_="foreignkey")
    op.drop_constraint("photos_storage_key_key", "photos", type_="unique")
    for colonne in ("local_number", "session_id", "is_reference", "storage_key"):
        op.drop_column("photos", colonne)
    op.drop_table("sessions")
