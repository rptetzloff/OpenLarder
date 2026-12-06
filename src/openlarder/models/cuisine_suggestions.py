"""A cuisine someone suggests for a book (migration 0088; routers/
cuisine_suggestions.py). *Ray, 2026-12-06: any member, for any book;
moderators approve them in Review.* Kept until a moderator decides, then
gone: approving tags the book, adding the cuisine if it's new."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import UniqueConstraint

from openlarder.models.base import Base, uuid_pk


class CuisineSuggestion(Base):
    __tablename__ = "cuisine_suggestions"
    __table_args__ = (
        CheckConstraint("typed <> ''", name="typed_not_empty"),
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint(
            "array_to_string(countries, ',') ~ '^([A-Z]{2}(,[A-Z]{2})*)?$'",
            name="countries_are_codes",
        ),
        # The same cuisine for the same book once, whoever else suggests it.
        UniqueConstraint("source_id", "name"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # What they typed ("india"), and the cuisine it names (Indian, India).
    typed: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    countries: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
