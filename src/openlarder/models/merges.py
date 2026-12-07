"""A record of each merge of two books (book_merge.py), so an administrator
can take one apart again. *Ray, 2026-11-11: a check on moderators.*

The edit history records most of a merge, but not all: requests and
proposals aren't in it, and a tag moved between books is recorded without
saying which tag. So the merge keeps what it moved here."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from openlarder.models.base import Base, uuid_pk


class BookMerge(Base):
    __tablename__ = "book_merges"
    __table_args__ = (
        CheckConstraint("gone_title <> ''", name="gone_title_not_empty"),
        Index("ix_book_merges_merged_at", "merged_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    # The book removed, which an unmerge puts back under the same id.
    gone_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    gone_title: Mapped[str] = mapped_column(Text, nullable=False)
    # The book kept. Not a key: if it's merged on into a third, this record
    # stays, to be undone once that one is.
    kept_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    merged_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    merged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # What moved, and the removed book's row (book_merge.Saved).
    saved: Mapped[dict] = mapped_column(JSONB, nullable=False)
    undone_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MergedRecord(Base):
    """Where a merged ingredient, author or piece of equipment went
    (migrations 0070 and 0080): the id
    that's gone and the one kept, so the page of the one that went can say
    where it is now (pages.py). These merges can't be undone, so unlike a
    book's there is nothing else to keep."""

    __tablename__ = "merged_records"
    __table_args__ = (
        CheckConstraint("kind IN ('ingredient', 'author', 'equipment')", name="kind_known"),
        CheckConstraint("gone_id <> kept_id", name="not_into_itself"),
    )

    gone_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    # Not a key: if the one kept is merged on into a third, this row stays
    # and is followed on; if it's deleted, there's nowhere to go.
    kept_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    merged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BookSplit(Base):
    """A record of each split of editions off a book into one of their own
    (book_split.py, migration 0090). With the Open Library work the book
    had, so a later ISBN of that work can ask which of the books it's of
    (*Ray, 2026-12-06: "ask whoever adds it"*). Merging the new book back
    undoes a split; this record stays, as a merge's does."""

    __tablename__ = "book_splits"
    __table_args__ = (
        CheckConstraint("from_title <> ''", name="from_title_not_empty"),
        Index("ix_book_splits_split_at", "split_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    # The book split, and the new one. Not keys, as a merge's aren't: either
    # may be merged on into another later.
    from_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    from_title: Mapped[str] = mapped_column(Text, nullable=False)
    to_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    open_library_work_id: Mapped[str | None] = mapped_column(Text, index=True)
    # The editions and recipes that went.
    editions: Mapped[list] = mapped_column(JSONB, nullable=False)
    recipes: Mapped[list] = mapped_column(JSONB, nullable=False)
    split_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    split_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
