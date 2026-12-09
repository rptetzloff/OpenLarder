"""The color of each cover served here (cover_colors.py), by the address it
is served at: a book's spine and the bar beside a recipe are drawn in it
(Ray's redesign spec, 2026-12-08). Keyed by the address, not the edition,
so a color always belongs to the image it was taken from: when an edition
shows another cover, its address and so its color change with it, and a
program, which is never shown ISBNdb's cover, never meets a color taken
from one. Derived, and taken again from the image whenever it is lost."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from openlarder.models.base import Base


class CoverColor(Base):
    __tablename__ = "cover_colors"
    __table_args__ = (
        CheckConstraint("path LIKE '/covers/%'", name="path_ours"),
        CheckConstraint("color ~ '^#[0-9a-f]{6}$'", name="color_hex"),
    )

    # As edition_covers.url() gives it: "/covers/hc/<edition>-<digest>.jpg".
    path: Mapped[str] = mapped_column(Text, primary_key=True)
    color: Mapped[str] = mapped_column(Text, nullable=False)
    taken_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
