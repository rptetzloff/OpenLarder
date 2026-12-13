"""Which cover an edition shows, and asking Hardcover and ISBNdb for theirs.

The usual cover is ISBNdb's where it has one, else Hardcover's, else Open
Library's (*Ray, 2026-12-08: ISBNdb first; 2026-12-06: Hardcover's are
"way better covers generally"*). ISBNdb's is only for the site's own pages
(isbndb.shown_to_site): a program reading the API is given Hardcover's or
Open Library's, as its licence allows its data to be shown, not passed on.
A moderator chooses otherwise for an edition where the usual is wrong (one
of Hardcover's was an author's photo, some of ISBNdb's say "Cover to be
revealed"): ISBNdb's, Open Library's, Hardcover's, or none, so the drawn
cover shows. A choice of a cover the edition hasn't got (or may not be
shown) shows the usual of the rest, rather than nothing.

Hardcover and ISBNdb are asked when a book is added, and by an
administrator for the editions not asked yet or asked longest ago; never
while a page is being read. A failed request leaves the edition as not
asked, to try again.
"""

import logging
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

import httpx2
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import (
    hardcover,
    isbndb,
    isbndb_authors,
    isbndb_editions,
    isbndb_subjects,
    isbndb_titles,
    openlibrary,
)
from openlarder.models import Edition, IsbndbRecord, Source

log = logging.getLogger(__name__)

CHOICES = ("isbndb", "open_library", "hardcover", "none")


def hardcover_path(edition_id: uuid.UUID, url: str) -> str:
    """Where a Hardcover cover is served here (routers/covers.py)."""
    return f"/covers/hc/{edition_id}-{hardcover.digest(url)}.jpg"


def isbndb_path(edition_id: uuid.UUID, url: str) -> str:
    """Where an ISBNdb cover is served here (routers/covers.py)."""
    return f"/covers/isbndb/{edition_id}-{isbndb.digest(url)}.jpg"


def url(
    edition_id: uuid.UUID,
    open_library_cover_id: int | None,
    hardcover_cover_url: str | None,
    choice: str | None,
    isbndb_image_url: str | None = None,
) -> str | None:
    """The address of the cover an edition shows, or None for the drawn one."""
    ol = openlibrary.cover_url(open_library_cover_id) if open_library_cover_id else None
    hc = hardcover_path(edition_id, hardcover_cover_url) if hardcover_cover_url else None
    ib = (
        isbndb_path(edition_id, isbndb_image_url)
        if isbndb_image_url and isbndb.shown_to_site.get()
        else None
    )
    if choice == "none":
        return None
    if choice == "open_library":
        return ol or ib or hc
    if choice == "hardcover":
        return hc or ib or ol
    return ib or hc or ol


def of(edition: Edition, isbndb_image_url: str | None = None) -> str | None:
    return url(
        edition.id,
        edition.open_library_cover_id,
        edition.hardcover_cover_url,
        edition.cover_choice,
        isbndb_image_url,
    )


# ISBNdb's image of an edition, as a column of a query on editions.
ISBNDB_IMAGE = (
    select(IsbndbRecord.image_url)
    .where(IsbndbRecord.edition_id == Edition.id)
    .correlate(Edition)
    .scalar_subquery()
)

# The columns url() reads, in its order, for queries that select columns.
COLUMNS = (
    Edition.id,
    Edition.open_library_cover_id,
    Edition.hardcover_cover_url,
    Edition.cover_choice,
    ISBNDB_IMAGE,
)


async def isbndb_images(session: AsyncSession, edition_ids: Iterable[uuid.UUID]) -> dict:
    """ISBNdb's image of each of these editions it has one of, for of()."""
    ids = list(edition_ids)
    if not ids:
        return {}
    rows = await session.execute(
        select(IsbndbRecord.edition_id, IsbndbRecord.image_url).where(
            IsbndbRecord.edition_id.in_(ids), IsbndbRecord.image_url.is_not(None)
        )
    )
    return dict(rows.all())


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


async def isbndb_has(
    isbn13: str, key: str | None, transport: httpx2.AsyncBaseTransport | None = None
) -> tuple[bool, isbndb.Record | None]:
    """Before a book is added by its ISBN (*Ray, 2026-12-13: ISBNdb first*):
    (whether ISBNdb answered, its record of the ISBN if it has one with a
    title). Not asked without a key; and when it doesn't answer, adding goes
    on to Open Library and isn't failed by it."""
    if not key:
        return False, None
    try:
        found = (await isbndb.records_for([isbn13], key, transport))[isbn13]
    except isbndb.Unavailable as exc:
        log.warning("ISBNdb lookup for %s: %s", isbn13, exc)
        return False, None
    return True, found if found is not None and found.title else None


async def ask_isbndb(
    session: AsyncSession,
    editions: Iterable[Edition],
    key: str | None,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> int:
    """ISBNdb's record of each of these editions with an ISBN, stored apart
    (isbndb_records); how many were asked. Nothing without a key, or if
    ISBNdb doesn't answer, as for Hardcover."""
    by_isbn = {e.isbn13: e for e in editions if e.isbn13}
    if not key or not by_isbn:
        return 0
    try:
        found = await isbndb.records_for(list(by_isbn), key, transport)
    except isbndb.Unavailable as exc:
        log.warning("ISBNdb records: %s", exc)
        return 0
    return await keep_isbndb(session, by_isbn, found)


async def keep_isbndb(
    session: AsyncSession,
    by_isbn: dict[str, Edition],
    found: dict[str, isbndb.Record | None],
) -> int:
    """ISBNdb's answer about these editions, by ISBN, stored apart; how
    many. For an answer already in hand too: a book added from ISBNdb's
    record isn't asked about twice."""
    now = datetime.now(UTC)
    for isbn13, edition in by_isbn.items():
        record = found.get(isbn13)
        row = await session.get(IsbndbRecord, edition.id) or IsbndbRecord(edition_id=edition.id)
        row.found = record is not None
        # What a moderator accepted was the title as it was (isbndb_titles.py).
        if (row.title, row.subtitle) != (
            (record.title, record.subtitle) if record else (None, None)
        ):
            row.title_accepted = False
        for column in (
            "title",
            "subtitle",
            "publisher",
            "published_year",
            "pages",
            "binding",
            "image_url",
            "synopsis",
            "language",
        ):
            setattr(row, column, getattr(record, column) if record else None)
        row.authors = record.authors if record else []
        row.other_isbns = record.other_isbns if record else []
        row.subjects = record.subjects if record else []
        row.checked_at = now
        session.add(row)
    await session.flush()
    # A title that isn't plainly ours, authors ours don't name, printed
    # editions we don't have, and cuisines and diets its subjects name,
    # to a moderator.
    books = list({e.source_id for e in by_isbn.values()})
    await isbndb_titles.sweep(session, only=books)
    await isbndb_authors.sweep(session, only=books)
    await isbndb_editions.sweep(session, only=books)
    await isbndb_subjects.sweep(session, only=books)
    return len(by_isbn)


async def ask_for_isbn(
    session: AsyncSession,
    isbn13: str,
    token: str | None,
    transport: httpx2.AsyncBaseTransport | None = None,
    isbndb_key: str | None = None,
    isbndb_transport: httpx2.AsyncBaseTransport | None = None,
    isbndb_answer: tuple[bool, isbndb.Record | None] = (False, None),
) -> None:
    """Hardcover's cover, and ISBNdb's record, for a book's edition just
    added by its ISBN. `isbndb_answer`: what `isbndb_has` said, when it was
    asked before the book was added; an answer is kept, a record or none,
    without asking again."""
    edition = await session.scalar(
        select(Edition)
        .join(Source, Source.id == Edition.source_id)
        .where(Edition.isbn13 == isbn13, Source.kind == "book")
    )
    if edition is not None:
        await ask_hardcover(session, [edition], token, transport)
        answered, record = isbndb_answer
        if answered:
            await keep_isbndb(session, {isbn13: edition}, {isbn13: record})
        else:
            await ask_isbndb(session, [edition], isbndb_key, isbndb_transport)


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


async def due_isbndb(session: AsyncSession, limit: int) -> list[Edition]:
    """Books' editions with an ISBN to ask ISBNdb about: never asked first,
    then asked longest ago. Never a family collection's."""
    checked = (
        select(IsbndbRecord.checked_at)
        .where(IsbndbRecord.edition_id == Edition.id)
        .correlate(Edition)
        .scalar_subquery()
    )
    return list(
        await session.scalars(
            select(Edition)
            .join(Source, Source.id == Edition.source_id)
            .where(Edition.isbn13.is_not(None), Source.kind == "book")
            .order_by(checked.asc().nulls_first(), Edition.id)
            .limit(limit)
        )
    )
