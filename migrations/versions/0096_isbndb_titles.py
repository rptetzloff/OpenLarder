"""Whose title a book's page shows: ours, or ISBNdb's.

*Ray, 2026-12-08* (isbndb_titles.py): ISBNdb's title, subtitle, publisher
and year are shown on the site's pages, except where a person set ours by
hand, and a title that isn't plainly ours waits for a moderator.

- ``sources.title_by_person``, ``editions.publisher_by_person`` and
  ``editions.published_year_by_person``: a person set it. False for every
  book there is: from the reset on, only an edit sets them (*"we're going
  to wipe all data soon anyway"*).
- ``isbndb_records.title_accepted``: a moderator accepted ISBNdb's title.
- The Suggestions queue takes ``isbndb_title``, naming a source.

Downgrade deletes those suggestions (ISBNdb's titles are in them) and the
columns.

Revision ID: 0096
Revises: 0095
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0096"
down_revision: str | None = "0095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case')"
)
AFTER = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title')"
)
FLAGS = (
    ("sources", "title_by_person"),
    ("editions", "publisher_by_person"),
    ("editions", "published_year_by_person"),
    ("isbndb_records", "title_accepted"),
)


def upgrade() -> None:
    for table, column in FLAGS:
        op.add_column(
            table, sa.Column(column, sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM suggestions WHERE kind = 'isbndb_title'")
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", BEFORE)
    for table, column in reversed(FLAGS):
        op.drop_column(table, column)
