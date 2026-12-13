"""Which books were added from ISBNdb's record of their ISBN.

*Ray, 2026-12-13*: adding a book by its ISBN asks ISBNdb first, and what it
has (title, subtitle, authors, publisher, year) becomes the book's own
(books.add_from_isbndb). ``sources.from_isbndb`` says so, so that those
books can be told from the rest: they and their recipes are left out of the
data dumps (dumps.py), and ``python -m openlarder.isbndb --forget`` counts
them. False for every book there is: none was added that way before.

Downgrade drops the column; the books stay, no longer told apart.

Revision ID: 0102
Revises: 0101
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0102"
down_revision: str | None = "0101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sources",
        sa.Column("from_isbndb", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("sources", "from_isbndb")
