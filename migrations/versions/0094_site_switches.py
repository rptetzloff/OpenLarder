"""Switches for the public API and the data dumps.

*Ray, 2026-12-08: "we need the option to turn off the public dumps and api
easily".* Two rows, both on, as the site has been; an administrator turns
either off on Admin (switches.py). Seeded before the edit history's
trigger is made, as 0074 does for shops: seeds aren't edits.

Revision ID: 0094
Revises: 0093
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0094"
down_revision: str | None = "0093"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    switches = op.create_table(
        "site_switches",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.CheckConstraint("key IN ('api', 'dumps')", name=op.f("ck_site_switches_key_known")),
        sa.CheckConstraint("label <> ''", name=op.f("ck_site_switches_label_not_empty")),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_site_switches_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_site_switches")),
        sa.UniqueConstraint("key", name=op.f("uq_site_switches_key")),
    )
    op.bulk_insert(
        switches,
        [{"key": "api", "label": "Public API"}, {"key": "dumps", "label": "Data dumps"}],
    )
    op.execute(
        "CREATE TRIGGER record_revision AFTER INSERT OR UPDATE OR DELETE ON site_switches"
        " FOR EACH ROW EXECUTE FUNCTION record_revision('none')"
    )


def downgrade() -> None:
    op.drop_table("site_switches")
