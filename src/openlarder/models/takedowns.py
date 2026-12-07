"""Requests to take something down, and to put it back (migration 0092,
routers/takedowns.py).

Not catalog data: not in the ODbL export. It holds the name and email a
person typed, which only administrators see.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from openlarder.models.base import Base, uuid_pk


class TakedownRequest(Base):
    __tablename__ = "takedown_requests"
    __table_args__ = (
        # "takedown": something here copies their work. "mistake": something
        # they added was taken down, and they say it shouldn't have been.
        CheckConstraint("kind IN ('takedown', 'mistake')", name="kind_known"),
        CheckConstraint("status IN ('open', 'done', 'declined')", name="status_known"),
        CheckConstraint(
            "work <> '' AND pages <> '' AND name <> '' AND email LIKE '%_@_%'",
            name="said_enough",
        ),
        Index("ix_takedown_requests_open", "created_at", postgresql_where=text("status = 'open'")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    # What the work is, and whose; or, for a mistake, why it was.
    work: Mapped[str] = mapped_column(Text, nullable=False)
    # The addresses on OpenLarder, as they typed them.
    pages: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    # The account it was sent from, if signed in.
    sender_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    # What was done, or why not.
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
