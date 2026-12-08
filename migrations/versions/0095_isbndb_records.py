"""ISBNdb's record of each edition, kept apart, and its cover as a choice.

*Ray, 2026-12-08* (isbndb.py): ISBNdb's details are shown on the site's
pages, never put in a dump or given to the API, and deleted when the
subscription ends, so they are a table of their own that nothing copies
from. An edition's cover may be chosen as ISBNdb's.

Downgrade deletes the records and puts an ISBNdb choice back to the usual.

Revision ID: 0095
Revises: 0094
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0095"
down_revision: str | None = "0094"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = "cover_choice IN ('open_library', 'hardcover', 'none')"
AFTER = "cover_choice IN ('isbndb', 'open_library', 'hardcover', 'none')"


def upgrade() -> None:
    op.create_table(
        "isbndb_records",
        sa.Column("edition_id", sa.UUID(), nullable=False),
        sa.Column("found", sa.Boolean(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("subtitle", sa.Text(), nullable=True),
        sa.Column("publisher", sa.Text(), nullable=True),
        sa.Column("published_year", sa.SmallInteger(), nullable=True),
        sa.Column("pages", sa.Integer(), nullable=True),
        sa.Column("binding", sa.Text(), nullable=True),
        sa.Column("authors", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column(
            "checked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "image_url LIKE 'https://images.isbndb.com/%'",
            name=op.f("ck_isbndb_records_image_url_theirs"),
        ),
        sa.CheckConstraint(
            "found OR title IS NULL", name=op.f("ck_isbndb_records_nothing_where_not_found")
        ),
        sa.ForeignKeyConstraint(
            ["edition_id"],
            ["editions.id"],
            name=op.f("fk_isbndb_records_edition_id_editions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("edition_id", name=op.f("pk_isbndb_records")),
    )
    op.drop_constraint(op.f("ck_editions_cover_choice_known"), "editions", type_="check")
    op.create_check_constraint(op.f("ck_editions_cover_choice_known"), "editions", AFTER)


def downgrade() -> None:
    op.execute("UPDATE editions SET cover_choice = NULL WHERE cover_choice = 'isbndb'")
    op.drop_constraint(op.f("ck_editions_cover_choice_known"), "editions", type_="check")
    op.create_check_constraint(op.f("ck_editions_cover_choice_known"), "editions", BEFORE)
    op.drop_table("isbndb_records")
