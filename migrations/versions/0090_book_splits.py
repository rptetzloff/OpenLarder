"""A record of each split of editions off a book into one of their own.

*Ray, 2026-12-06: "split editions from books.... sometimes open library
does a horrible job with that".* Asked, he chose that a later ISBN of a
work that has been split asks whoever adds it which book it's of, so the
record keeps the Open Library work the book had (book_split.py).

Revision ID: 0090
Revises: 0089
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0090"
down_revision: str | None = "0089"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "book_splits",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("from_id", sa.UUID(), nullable=False),
        sa.Column("from_title", sa.Text(), nullable=False),
        sa.Column("to_id", sa.UUID(), nullable=False),
        sa.Column("open_library_work_id", sa.Text(), nullable=True),
        sa.Column("editions", postgresql.JSONB(), nullable=False),
        sa.Column("recipes", postgresql.JSONB(), nullable=False),
        sa.Column("split_by", sa.UUID(), nullable=True),
        sa.Column(
            "split_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint("from_title <> ''", name=op.f("ck_book_splits_from_title_not_empty")),
        sa.ForeignKeyConstraint(
            ["split_by"],
            ["users.id"],
            name=op.f("fk_book_splits_split_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_book_splits")),
    )
    op.create_index(op.f("ix_book_splits_from_id"), "book_splits", ["from_id"])
    op.create_index(op.f("ix_book_splits_to_id"), "book_splits", ["to_id"])
    op.create_index(
        op.f("ix_book_splits_open_library_work_id"), "book_splits", ["open_library_work_id"]
    )
    op.create_index("ix_book_splits_split_at", "book_splits", ["split_at"])


def downgrade() -> None:
    op.drop_table("book_splits")
