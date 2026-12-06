"""Cuisines members suggest for a book, for moderators to approve.

*Ray, 2026-12-06: "we also need the ability to enter country/cuisine tags
manually... I have a book that is moroccan for example". Asked: any member,
for any book; moderators approve them in Review; a country typed becomes
its cuisine ("india -> indian").*

Revision ID: 0088
Revises: 0087
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0088"
down_revision: str | None = "0087"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cuisine_suggestions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("typed", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "countries",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("typed <> ''", name=op.f("ck_cuisine_suggestions_typed_not_empty")),
        sa.CheckConstraint("name <> ''", name=op.f("ck_cuisine_suggestions_name_not_empty")),
        sa.CheckConstraint(
            "array_to_string(countries, ',') ~ '^([A-Z]{2}(,[A-Z]{2})*)?$'",
            name=op.f("ck_cuisine_suggestions_countries_are_codes"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_cuisine_suggestions_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_cuisine_suggestions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cuisine_suggestions")),
        sa.UniqueConstraint(
            "source_id", "name", name=op.f("uq_cuisine_suggestions_source_id_name")
        ),
    )
    op.create_index(op.f("ix_cuisine_suggestions_user_id"), "cuisine_suggestions", ["user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_cuisine_suggestions_user_id"), table_name="cuisine_suggestions")
    op.drop_table("cuisine_suggestions")
