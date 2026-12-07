"""Suggestions of a subtitle's capitals.

The Suggestions queue takes one more kind (title_rules.py):
'subtitle_case', a book's subtitle that looks to be in sentence case. It
names a source, as 'title_case' does. *Ray, 2026-12-07: "Probably better
articles and such interior should remain lower."*

Downgrade deletes them, as 0071's deletes the title kinds: they're what a
rule made, and the rule makes them again.

Revision ID: 0093
Revises: 0092
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0093"
down_revision: str | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment')"
)
AFTER = (
    "kind IN ('merge', 'parent', 'line_fix', 'tag', 'allergen', 'title_case',"
    " 'title_apostrophe', 'equipment', 'subtitle_case')"
)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM suggestions WHERE kind = 'subtitle_case'")
    op.drop_constraint(op.f("ck_suggestions_kind_known"), "suggestions", type_="check")
    op.create_check_constraint(op.f("ck_suggestions_kind_known"), "suggestions", BEFORE)
