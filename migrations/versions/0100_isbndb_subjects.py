"""The subjects ISBNdb files a book under, to suggest a cuisine or a diet.

*Ray, 2026-12-08* (isbndb_subjects.py): its subjects "as tag ideas". One
accepted is a tag of ours on the book.

- ``isbndb_records.subjects``: the subjects, kept with ISBNdb's record.
- The Suggestions queue takes ``isbndb_tag``, naming a source and a tag.

Downgrade deletes those suggestions (ISBNdb's subjects are in them) and
the column; tags added from them stay.

Revision ID: 0100
Revises: 0099
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0100"
down_revision: str | None = "0099"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title', 'isbndb_author',"
    " 'isbndb_edition')"
)
AFTER = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case', 'isbndb_title', 'isbndb_author',"
    " 'isbndb_edition', 'isbndb_tag')"
)


def upgrade() -> None:
    op.add_column(
        "isbndb_records",
        sa.Column("subjects", ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    )
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM suggestions WHERE kind = 'isbndb_tag'")
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", BEFORE)
    op.drop_column("isbndb_records", "subjects")
