"""The personal larder (migrations 0046, 0047; routers/larder.py): each
person's lists of what they have, and the groups they share them with.
Their equipment lists are the same again (0084; routers/equipment_lists.py),
and their shelf and saved recipes are here too. Private; not catalog data."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from openlarder.models.base import Base, Timestamps, uuid_pk


class LarderList(Timestamps, Base):
    __tablename__ = "larder_lists"
    __table_args__ = (CheckConstraint("name <> ''", name="name_not_empty"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Theirs to name: "Pantry", "Spice drawer", "Chest freezer".
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Their order.
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class LarderItem(Timestamps, Base):
    __tablename__ = "larder_items"
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("state IN ('have', 'low', 'out')", name="state_known"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("larder_lists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Their own name for it ("Cholula Chipotle").
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # What it is (Chipotle Hot Sauce); none until matched. It counts as
    # everything above it too (hot sauce).
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingredients.id", ondelete="SET NULL"), index=True
    )
    # have, low (running low: still counts), or out (kept on the list, not
    # counted). No amounts.
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default="have")


class LarderListGroup(Base):
    """A list shared with a group: its view members see it, its edit and
    admin members change what's on it (migration 0047)."""

    __tablename__ = "larder_list_groups"
    __table_args__ = (PrimaryKeyConstraint("list_id", "group_id"),)

    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("larder_lists.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EquipmentList(Timestamps, Base):
    """A list of equipment someone has or wants, as a LarderList is of what
    they have to cook with (migration 0084; *Ray, 2026-11-16: "Named lists,
    like the larder"*)."""

    __tablename__ = "equipment_lists"
    __table_args__ = (CheckConstraint("name <> ''", name="name_not_empty"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Theirs to name: "Kitchen", "Cabin", "Camping box".
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Their order.
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class EquipmentListItem(Timestamps, Base):
    __tablename__ = "equipment_list_items"
    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("state IN ('have', 'want')", name="state_known"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("equipment_lists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Their own name for it ("Nana's Dutch oven").
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # What it is (Dutch oven); none until matched. It counts as everything
    # it counts as too (a stand mixer is a mixer).
    equipment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("equipment.id", ondelete="SET NULL"), index=True
    )
    # have, or want (kept on the list, not counted): as a book on a shelf.
    # *Ray, 2026-11-16.* A larder's "low" has no meaning for equipment.
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default="have")


class EquipmentListGroup(Base):
    """An equipment list shared with a group, as a larder list is: its view
    members see it, its edit and admin members change what's on it."""

    __tablename__ = "equipment_list_groups"
    __table_args__ = (PrimaryKeyConstraint("list_id", "group_id"),)

    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("equipment_lists.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Shelf(Timestamps, Base):
    """One of someone's shelves, named as they like: "Kitchen", "Loft"
    (migration 0089; *Ray, 2026-12-06: "separate shelf locations for
    books"*, chosen as larder lists are, each shared on its own). Search with
    your shelf keeps to the books you have on all of them, or the ones you
    choose. Private, like the larder."""

    __tablename__ = "shelves"
    __table_args__ = (CheckConstraint("name <> ''", name="name_not_empty"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Their order.
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class ShelfBook(Timestamps, Base):
    """A book on a shelf (migration 0062; by shelf since 0089): one its
    owner has, and which edition if they've said; or has ordered (0089);
    or wants (0078). A book may be on two shelves, a copy on each (*Ray,
    2026-12-06*)."""

    __tablename__ = "shelf_books"
    __table_args__ = (
        PrimaryKeyConstraint("shelf_id", "source_id"),
        CheckConstraint("state IN ('have', 'ordered', 'want')", name="state_known"),
        # Which edition is said once one is bought.
        CheckConstraint("state <> 'want' OR edition_id IS NULL", name="wanted_has_no_edition"),
    )

    shelf_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shelves.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The edition they have, for its page numbers; none if not said.
    edition_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("editions.id", ondelete="SET NULL"), index=True
    )
    # "have", "ordered" (*Ray, 2026-12-06*: between the two, and not one
    # you have in search until it's arrived), or "want" (*Ray, 2026-11-14*).
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default="have")


class ShelfGroup(Base):
    """A shelf shared with a group, as a larder list is (migration 0063; by
    shelf since 0089): view members see it, edit and admin members change
    what's on it."""

    __tablename__ = "shelf_groups"
    __table_args__ = (PrimaryKeyConstraint("shelf_id", "group_id"),)

    shelf_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shelves.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SavedRecipe(Timestamps, Base):
    """A recipe someone wants to cook, or has (migration 0067). Private,
    like the larder and the shelf."""

    __tablename__ = "saved_recipes"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "recipe_id"),
        CheckConstraint("state IN ('want', 'cooked')", name="state_known"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default="want")


class SavedGroup(Base):
    """Someone's saved recipes shared with a group, as their shelf is
    (migration 0067)."""

    __tablename__ = "saved_groups"
    __table_args__ = (PrimaryKeyConstraint("user_id", "group_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
