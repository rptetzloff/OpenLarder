"""ISBNdb's synopsis and language, kept with its record.

*Ray, 2026-12-08*: the publisher's description "Show it, pages only", and a
book not in English says which language it's in. Kept with ISBNdb's record,
so deleting the records takes them, and shown on the site's own pages only
(isbndb.py). Filled as each book is asked about again.

Revision ID: 0098
Revises: 0097
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0098"
down_revision: str | None = "0097"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("isbndb_records", sa.Column("synopsis", sa.Text(), nullable=True))
    op.add_column("isbndb_records", sa.Column("language", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("isbndb_records", "language")
    op.drop_column("isbndb_records", "synopsis")
