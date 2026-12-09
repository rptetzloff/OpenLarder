"""The color of each cover served here, by its address (cover_colors.py).

*Ray's redesign spec, 2026-12-08*, its 2.4: a cover's color, taken once
from its image, for the book's spine and the bar beside its recipes.

Downgrade drops the table; the colors are taken again from the images.

Revision ID: 0101
Revises: 0100
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0101"
down_revision: str | None = "0100"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cover_colors",
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("color", sa.Text(), nullable=False),
        sa.Column(
            "taken_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint("path LIKE '/covers/%'", name=op.f("ck_cover_colors_path_ours")),
        sa.CheckConstraint("color ~ '^#[0-9a-f]{6}$'", name=op.f("ck_cover_colors_color_hex")),
        sa.PrimaryKeyConstraint("path", name=op.f("pk_cover_colors")),
    )


def downgrade() -> None:
    op.drop_table("cover_colors")
