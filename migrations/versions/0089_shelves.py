"""Shelves: several, named, each shared on its own; and books ordered.

*Ray, 2026-12-06: "separate shelf locations for books (I have a shelf in
kitchen and living room and loft, for example, and ordered but not
delivered)".* Asked, he chose shelves like larder lists, several named
ones each shared with groups on its own, over one shelf with a place on
each book; ordered as a state of its own between want and have; wanted and
ordered books on a shelf, as equipment's "want" is on a list; and a book on
two shelves if there's a copy in each.

So a shelf is a row of its own, and a book on one is keyed by the shelf,
not its owner. Everyone with a shelf now gets one called "My shelf"
(*Claude's choice*), holding what theirs did and shared as theirs was. An
ordered book may say its edition, since one is bought; a wanted one still
doesn't.

Revision ID: 0089
Revises: 0088
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0089"
down_revision: str | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shelves",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        *(
            sa.Column(
                name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
            )
            for name in ("created_at", "updated_at")
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_shelves_name_not_empty")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_shelves_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shelves")),
    )
    op.create_index(op.f("ix_shelves_owner_id"), "shelves", ["owner_id"])
    op.execute(
        "CREATE TRIGGER shelves_updated_at BEFORE UPDATE ON shelves "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        "INSERT INTO shelves (owner_id, name)"
        " SELECT user_id, 'My shelf' FROM shelf_books"
        " UNION SELECT user_id, 'My shelf' FROM shelf_groups"
    )

    # A book on a shelf, by the shelf.
    op.add_column("shelf_books", sa.Column("shelf_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE shelf_books SET shelf_id = shelves.id FROM shelves"
        " WHERE shelves.owner_id = shelf_books.user_id"
    )
    op.alter_column("shelf_books", "shelf_id", nullable=False)
    op.drop_constraint(op.f("pk_shelf_books"), "shelf_books", type_="primary")
    op.drop_column("shelf_books", "user_id")
    op.create_primary_key(op.f("pk_shelf_books"), "shelf_books", ["shelf_id", "source_id"])
    op.create_foreign_key(
        op.f("fk_shelf_books_shelf_id_shelves"),
        "shelf_books",
        "shelves",
        ["shelf_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(op.f("ck_shelf_books_wanted_has_no_edition"), "shelf_books", type_="check")
    op.drop_constraint(op.f("ck_shelf_books_state_known"), "shelf_books", type_="check")
    op.create_check_constraint(
        op.f("ck_shelf_books_state_known"),
        "shelf_books",
        "state IN ('have', 'ordered', 'want')",
    )
    op.create_check_constraint(
        op.f("ck_shelf_books_wanted_has_no_edition"),
        "shelf_books",
        "state <> 'want' OR edition_id IS NULL",
    )

    # A shelf shared, by the shelf.
    op.add_column("shelf_groups", sa.Column("shelf_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE shelf_groups SET shelf_id = shelves.id FROM shelves"
        " WHERE shelves.owner_id = shelf_groups.user_id"
    )
    op.alter_column("shelf_groups", "shelf_id", nullable=False)
    op.drop_constraint(op.f("pk_shelf_groups"), "shelf_groups", type_="primary")
    op.drop_column("shelf_groups", "user_id")
    op.create_primary_key(op.f("pk_shelf_groups"), "shelf_groups", ["shelf_id", "group_id"])
    op.create_foreign_key(
        op.f("fk_shelf_groups_shelf_id_shelves"),
        "shelf_groups",
        "shelves",
        ["shelf_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    # One shelf a person again. A book on several of theirs keeps the one
    # nearest had; ordered becomes wanted, without its edition, which is
    # the nearest the old shelf has.
    op.add_column("shelf_groups", sa.Column("user_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE shelf_groups SET user_id = shelves.owner_id FROM shelves"
        " WHERE shelves.id = shelf_groups.shelf_id"
    )
    op.execute(
        "DELETE FROM shelf_groups g USING shelf_groups h"
        " WHERE g.user_id = h.user_id AND g.group_id = h.group_id AND g.shelf_id > h.shelf_id"
    )
    op.drop_constraint(op.f("fk_shelf_groups_shelf_id_shelves"), "shelf_groups", type_="foreignkey")
    op.drop_constraint(op.f("pk_shelf_groups"), "shelf_groups", type_="primary")
    op.drop_column("shelf_groups", "shelf_id")
    op.alter_column("shelf_groups", "user_id", nullable=False)
    op.create_primary_key(op.f("pk_shelf_groups"), "shelf_groups", ["user_id", "group_id"])
    op.create_foreign_key(
        op.f("fk_shelf_groups_user_id_users"),
        "shelf_groups",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(op.f("ck_shelf_books_wanted_has_no_edition"), "shelf_books", type_="check")
    op.drop_constraint(op.f("ck_shelf_books_state_known"), "shelf_books", type_="check")
    op.execute("UPDATE shelf_books SET state = 'want', edition_id = NULL WHERE state = 'ordered'")
    op.add_column("shelf_books", sa.Column("user_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE shelf_books SET user_id = shelves.owner_id FROM shelves"
        " WHERE shelves.id = shelf_books.shelf_id"
    )
    op.execute(
        "DELETE FROM shelf_books b USING shelf_books c"
        " WHERE b.user_id = c.user_id AND b.source_id = c.source_id"
        " AND ((b.state = 'want' AND c.state = 'have')"
        "  OR (b.state = c.state AND b.shelf_id > c.shelf_id))"
    )
    op.drop_constraint(op.f("fk_shelf_books_shelf_id_shelves"), "shelf_books", type_="foreignkey")
    op.drop_constraint(op.f("pk_shelf_books"), "shelf_books", type_="primary")
    op.drop_column("shelf_books", "shelf_id")
    op.alter_column("shelf_books", "user_id", nullable=False)
    op.create_primary_key(op.f("pk_shelf_books"), "shelf_books", ["user_id", "source_id"])
    op.create_foreign_key(
        op.f("fk_shelf_books_user_id_users"),
        "shelf_books",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        op.f("ck_shelf_books_state_known"), "shelf_books", "state IN ('have', 'want')"
    )
    op.create_check_constraint(
        op.f("ck_shelf_books_wanted_has_no_edition"),
        "shelf_books",
        "state = 'have' OR edition_id IS NULL",
    )
    op.drop_table("shelves")
