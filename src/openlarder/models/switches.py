"""Whether the public API and the data dumps are open (switches.py,
migration 0094).

*Ray, 2026-12-08: "we need the option to turn off the public dumps and api
easily".* Each is a row an administrator switches on Admin, with no
redeploy, and each change is in the edit history. Site configuration, not
catalog: it's in no data dump.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from openlarder.models.base import Base, uuid_pk


class SiteSwitch(Base):
    __tablename__ = "site_switches"
    __table_args__ = (
        CheckConstraint("key IN ('api', 'dumps')", name="key_known"),
        CheckConstraint("label <> ''", name="label_not_empty"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    # What the edit history calls it.
    label: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Who last switched it; None while it's as the migration seeded it.
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
