"""ISBNdb's record of a book's edition (isbndb.py, migration 0095).

Kept apart from the edition's own fields, since ISBNdb's licence lets its
data be shown on the site but not passed on, and asks for it all to be
deleted when the subscription ends: no dump reads this table, and
`python -m openlarder.isbndb --forget` empties it. A row is an edition
asked about; `found` false where ISBNdb had nothing for its ISBN.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from openlarder.models.base import Base


class IsbndbRecord(Base):
    __tablename__ = "isbndb_records"
    __table_args__ = (
        CheckConstraint("image_url LIKE 'https://images.isbndb.com/%'", name="image_url_theirs"),
        CheckConstraint("found OR title IS NULL", name="nothing_where_not_found"),
    )

    edition_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("editions.id", ondelete="CASCADE"), primary_key=True
    )
    found: Mapped[bool] = mapped_column(Boolean, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    subtitle: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(Text)
    published_year: Mapped[int | None] = mapped_column(SmallInteger)
    pages: Mapped[int | None] = mapped_column(Integer)
    binding: Mapped[str | None] = mapped_column(Text)
    authors: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    image_url: Mapped[str | None] = mapped_column(Text)
    # The publisher's description, as plain paragraphs (isbndb.synopsis),
    # and the language's code as ISBNdb gives it; migration 0098.
    synopsis: Mapped[str | None] = mapped_column(Text)
    # The other printed editions' ISBN-13s it lists (isbndb.print_isbns,
    # isbndb_editions.py, migration 0099).
    other_isbns: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    # The subjects it files the book under (isbndb.subjects,
    # isbndb_subjects.py, migration 0100).
    subjects: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    language: Mapped[str | None] = mapped_column(Text)
    # A moderator accepted showing this title, one that waits to be asked
    # about (isbndb_titles.py, migration 0096); cleared when the title or
    # subtitle changes.
    title_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    # Names it gives that a moderator accepted showing after the book's
    # credits, on the site's pages only (isbndb_authors.py, migration 0097).
    authors_accepted: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
