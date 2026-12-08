"""Authors from ISBNdb a moderator accepted showing after a book's credits.

*Ray, 2026-12-08* (isbndb_authors.py): an author ISBNdb names that our
credits don't is suggested to a moderator; one accepted is shown on the
site's pages only ("Pages only, like titles"), never added to our credits.

- ``isbndb_records.authors_accepted``: the names accepted, kept with
  ISBNdb's record so that deleting the records takes them too.
- The Suggestions queue takes ``isbndb_author``, naming a source and a name.

Downgrade deletes those suggestions (ISBNdb's names are in them) and the
column.

Revision ID: 0097
Revises: 0096
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title')"
)
AFTER = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title', 'isbndb_author')"
)


def upgrade() -> None:
    op.add_column(
        "isbndb_records",
        sa.Column(
            "authors_accepted",
            ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM suggestions WHERE kind = 'isbndb_author'")
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", BEFORE)
    op.drop_column("isbndb_records", "authors_accepted")
