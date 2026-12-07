"""Hardcover's cover of each edition, and a moderator's choice of cover.

*Ray, 2026-12-06: "way better covers generally"*, shown Hardcover's beside
Open Library's for the public dump's books (hardcover.py).

Revision ID: 0091
Revises: 0090
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0091"
down_revision: str | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("editions", sa.Column("hardcover_cover_url", sa.Text(), nullable=True))
    op.add_column(
        "editions",
        sa.Column("hardcover_checked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("editions", sa.Column("cover_choice", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_editions_hardcover_cover_url_theirs"),
        "editions",
        "hardcover_cover_url LIKE 'https://assets.hardcover.app/%'",
    )
    op.create_check_constraint(
        op.f("ck_editions_cover_choice_known"),
        "editions",
        "cover_choice IN ('open_library', 'hardcover', 'none')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_editions_cover_choice_known"), "editions", type_="check")
    op.drop_constraint(op.f("ck_editions_hardcover_cover_url_theirs"), "editions", type_="check")
    op.drop_column("editions", "cover_choice")
    op.drop_column("editions", "hardcover_checked_at")
    op.drop_column("editions", "hardcover_cover_url")
