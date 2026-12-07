"""Which cover an edition shows, and asking Hardcover for its own.

The usual cover is Hardcover's where it has one, else Open Library's
(*Ray, 2026-12-06: Hardcover's are "way better covers generally"*). A
moderator chooses otherwise for an edition where the usual is wrong (one
of Hardcover's was an author's photo): Open Library's, Hardcover's, or
none, so the drawn cover shows. A choice of a cover the edition hasn't
got shows the other, rather than nothing.

Hardcover is asked when a book is added, and by a moderator for the
editions not asked yet or asked longest ago; never while a page is being
read. A failed request leaves the edition as not asked, to try again.
"""

import logging
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

import httpx2
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import hardcover, openlibrary
from openlarder.models import Edition, Source

log = logging.getLogger(__name__)

CHOICES = ("open_library", "hardcover", "none")


def hardcover_path(edition_id: uuid.UUID, url: str) -> str:
    """Where a Hardcover cover is served here (routers/covers.py)."""
    return f"/covers/hc/{edition_id}-{hardcover.digest(url)}.jpg"


def url(
    edition_id: uuid.UUID,
    open_library_cover_id: int | None,
    hardcover_cover_url: str | None,
    choice: str | None,
) -> str | None:
    """The address of the cover an edition shows, or None for the drawn one."""
    ol = openlibrary.cover_url(open_library_cover_id) if open_library_cover_id else None
    hc = hardcover_path(edition_id, hardcover_cover_url) if hardcover_cover_url else None
    if choice == "none":
        return None
    if choice == "open_library":
        return ol or hc
    return hc or ol


def of(edition: Edition) -> str | None:
    return url(
        edition.id,
        edition.open_library_cover_id,
        edition.hardcover_cover_url,
        edition.cover_choice,
    )


# The columns url() reads, for queries that select columns, not editions.
COLUMNS = (
    Edition.id,
    Edition.open_library_cover_id,
    Edition.hardcover_cover_url,
    Edition.cover_choice,
)


async def ask_hardcover(
    session: AsyncSession,
    editions: Iterable[Edition],
    token: str | None,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> int:
    """Hardcover's cover for each of these editions with an ISBN, stored;
    how many were asked. Nothing without a token, or if Hardcover doesn't
    answer: the editions stay not asked, and adding a book never fails on
    it."""
    by_isbn = {e.isbn13: e for e in editions if e.isbn13}
    if not token or not by_isbn:
        return 0
    try:
        found = await hardcover.covers_for(list(by_isbn), token, transport)
    except hardcover.Unavailable as exc:
        log.warning("Hardcover covers: %s", exc)
        return 0
    now = datetime.now(UTC)
    for isbn13, edition in by_isbn.items():
        edition.hardcover_cover_url = found.get(isbn13)
        edition.hardcover_checked_at = now
    await session.flush()
    return len(by_isbn)


async def ask_for_isbn(
    session: AsyncSession,
    isbn13: str,
    token: str | None,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> None:
    """Hardcover's cover for a book's edition just added by its ISBN."""
    edition = await session.scalar(
        select(Edition)
        .join(Source, Source.id == Edition.source_id)
        .where(Edition.isbn13 == isbn13, Source.kind == "book")
    )
    if edition is not None:
        await ask_hardcover(session, [edition], token, transport)


async def due(session: AsyncSession, limit: int) -> list[Edition]:
    """Books' editions with an ISBN to ask Hardcover about: never asked
    first, then asked longest ago. Never a family collection's, which may be
    private."""
    return list(
        await session.scalars(
            select(Edition)
            .join(Source, Source.id == Edition.source_id)
            .where(Edition.isbn13.is_not(None), Source.kind == "book")
            .order_by(Edition.hardcover_checked_at.asc().nulls_first(), Edition.id)
            .limit(limit)
        )
    )
