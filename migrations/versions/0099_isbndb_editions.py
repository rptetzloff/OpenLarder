"""The other printed editions ISBNdb lists for a book, to suggest adding.

*Ray, 2026-12-08* (isbndb_editions.py): its other ISBNs suggested as
editions, print only; no check against Open Library, which files too many
of them under another work. One accepted is an edition of ours.

- ``isbndb_records.other_isbns``: the ISBN-13s, kept with ISBNdb's record.
- The Suggestions queue takes ``isbndb_edition``, naming a source and an
  ISBN.

Downgrade deletes those suggestions (ISBNdb's ISBNs are in them) and the
column; editions added from them stay.

Revision ID: 0099
Revises: 0098
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0099"
down_revision: str | None = "0098"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title', 'isbndb_author')"
)
AFTER = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title', 'isbndb_author',"
    " 'isbndb_edition')"
)


def upgrade() -> None:
    op.add_column(
        "isbndb_records",
        sa.Column("other_isbns", ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    )
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM suggestions WHERE kind = 'isbndb_edition'")
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", BEFORE)
    op.drop_column("isbndb_records", "other_isbns")
