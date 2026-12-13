"""Adding a book to the catalog from what ISBNdb or Open Library returned.

ISBNdb is asked first (*Ray, 2026-12-13: "I'd actually prefer isbndb check
first over open library"*), and a book it knows is made from its record
(add_from_isbndb), unless ISBNdb says the ISBN is another edition of a book
already here, which it then joins (same_by_isbndb, add_edition). Open
Library is for an ISBN ISBNdb doesn't know, and the rest of this is about a
book from there.

A book is a Source with one or more Editions. An ISBN names one edition, so a
second ISBN for a book already in the catalog joins it as another edition,
matched by Open Library's work ID, or, where that work has been split here
(book_split.py), into the one of its books whoever adds it chooses. An
edition joining a book leaves the book's adder and review as they were.
Authors are matched by Open Library's author ID and created when new; a
work's credits are written when the work is created and left alone after,
so adding an edition never rewrites them.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, exists, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import book_split
from openlarder.author_names import name_key
from openlarder.isbndb import Record
from openlarder.models import Author, Edition, IsbndbRecord, Source, SourceCredit
from openlarder.openlibrary import FoundBook


class AlreadyIndexed(Exception):
    def __init__(self, source_id: uuid.UUID) -> None:
        super().__init__(str(source_id))
        self.source_id = source_id


class WhichBook(Exception):
    """Open Library's work for this ISBN has been split here (book_split.py)
    into these books; whoever adds it says which it's of, and asks again
    with ``into``. *Ray, 2026-12-06.*"""

    def __init__(self, books: list[uuid.UUID]) -> None:
        super().__init__(", ".join(map(str, books)))
        self.books = books


async def add_book(
    session: AsyncSession, found: FoundBook, into: uuid.UUID | None = None
) -> tuple[uuid.UUID, bool]:
    """Store the edition, and its work and authors if new. Returns (work ID,
    existed), as add_without_isbn does: an edition joining a book already
    here leaves that book's adder and review as they were. Where the work
    has been split, ``into`` says which book the edition is of; without it,
    or naming another, WhichBook says what it may be."""
    existing = await session.scalar(
        select(Edition.source_id).where(
            ((Edition.isbn13 == found.isbn13) if found.isbn13 else false())
            | (
                (Edition.open_library_edition_id == found.edition_id)
                if found.edition_id
                else false()
            )
        )
    )
    if existing is not None:
        raise AlreadyIndexed(existing)

    work = None
    if found.open_library_work_id:
        work = await session.scalar(
            select(Source).where(Source.open_library_work_id == found.open_library_work_id)
        )
    if work is not None:
        books = await book_split.family(session, work.id)
        if len(books) > 1:
            if into not in books:
                raise WhichBook(books)
            work = await session.get_one(Source, into)
    existed = work is not None
    if work is None:
        work = Source(
            title=found.title,
            subtitle=found.subtitle,
            open_library_work_id=found.open_library_work_id,
        )
        session.add(work)
        await session.flush()
        for position, found_author in enumerate(found.authors, start=1):
            author = await session.scalar(
                select(Author).where(Author.open_library_author_id == found_author.open_library_id)
            )
            if author is None:
                author = Author(
                    name=found_author.name,
                    kind=found_author.kind,
                    open_library_author_id=found_author.open_library_id,
                )
                session.add(author)
                await session.flush()
            session.add(
                SourceCredit(
                    source_id=work.id,
                    author_id=author.id,
                    position=position,
                    credited_as=found_author.name,
                )
            )

    session.add(
        Edition(
            source_id=work.id,
            # Only when it differs from the work's, as for a retitled edition.
            title=(
                found.edition_title
                if found.edition_title and found.edition_title.casefold() != work.title.casefold()
                else None
            ),
            isbn13=found.isbn13,
            publisher=found.publisher,
            published_year=found.published_year,
            open_library_edition_id=found.edition_id or None,
            open_library_cover_id=found.cover_id,
        )
    )
    await session.flush()
    return work.id, existed


async def add_from_isbndb(session: AsyncSession, isbn13: str, record: Record) -> uuid.UUID:
    """A new book from ISBNdb's record of its ISBN: the title, subtitle,
    authors, publisher and year are copied from it, and the book marked
    (``Source.from_isbndb``).

    *Ray, 2026-12-13.* Until then nothing of ISBNdb's was copied into a
    book's own fields but an ISBN (isbndb.py); asked where a book's own
    title should come from when ISBNdb is asked first, Ray: "planning on
    data dump and API being disabled". What that leaves to this module:
    the mark, which the dumps read to leave these books out.

    ~~Always a new book: an ISBN is never joined to a book here on
    ISBNdb's word.~~ *Reversed by Ray the same day*: the caller asks
    same_by_isbndb first, and this is for an ISBN it says nothing of.
    Authors are matched by name, as for a book added by hand
    (author_named). The caller has checked the ISBN isn't here, and that
    the record has a title."""
    work = Source(title=record.title, subtitle=record.subtitle, from_isbndb=True)
    session.add(work)
    await session.flush()
    for position, name in enumerate(dict.fromkeys(record.authors), start=1):
        author = await author_named(session, name)
        session.add(
            SourceCredit(
                source_id=work.id, author_id=author.id, position=position, credited_as=name
            )
        )
    session.add(
        Edition(
            source_id=work.id,
            isbn13=isbn13,
            publisher=record.publisher,
            published_year=record.published_year,
        )
    )
    await session.flush()
    return work.id


async def same_by_isbndb(session: AsyncSession, isbn13: str, record: Record) -> list[uuid.UUID]:
    """The books here that ISBNdb says this ISBN is another edition of:
    those with an edition whose record lists it among its other ISBNs, and
    those with an edition that its own record lists. In no order that
    means anything.

    *Ray, 2026-12-13*, shown that asking ISBNdb first made a second
    printing a second book (the join had been Open Library's work ID), and
    asked whether to join on ISBNdb's word, make the duplicate and suggest
    a merge, or leave it: "Join it". The one book this names takes the
    ISBN with no moderator's step; with several, which is meant can't be
    told, and the caller makes a new book.

    What it can't see: whether ISBNdb is right. It lists "a revised
    edition, or one with another title, as another ISBN of the same book"
    (isbndb_editions.py), and such an ISBN joins too; an edition that
    doesn't belong is split off on the book's page (book_split.py). And an
    eBook's ISBN is found only by what its own record lists: the records
    kept list printed editions alone (isbndb.print_isbns)."""
    listing = (
        select(Edition.source_id)
        .join(IsbndbRecord, IsbndbRecord.edition_id == Edition.id)
        .where(IsbndbRecord.found, IsbndbRecord.other_isbns.contains([isbn13]))
    )
    named = listing
    if record.other_isbns:
        named = listing.union(
            select(Edition.source_id).where(Edition.isbn13.in_(record.other_isbns))
        )
    return list(
        await session.scalars(select(Source.id).where(Source.kind == "book", Source.id.in_(named)))
    )


async def add_edition(session: AsyncSession, isbn13: str, source_id: uuid.UUID) -> None:
    """An edition of a book here, with the ISBN alone: what a moderator
    accepting ISBNdb's edition makes (isbndb_editions.py), so only the ISBN
    is ours and in the dumps, and its publisher and year show from
    ISBNdb's record on the site's pages. The book's title, credits, adder
    and review stay as they were."""
    session.add(Edition(source_id=source_id, isbn13=isbn13))
    await session.flush()


async def add_without_isbn(
    session: AsyncSession,
    title: str,
    authors: list[str],
    year: int | None,
    isbn13: str | None = None,
) -> tuple[uuid.UUID, bool]:
    """A book Open Library can't supply, from what the person adding it says.

    Returns (work ID, existed). Used for books with no ISBN, and for books
    whose ISBN Open Library doesn't know, which keep that ISBN: without it,
    an import's recipes for the book, which name it by ISBN, find no edition.
    That lost The Heritage Cookbook's 324 recipes on the first import.

    Matched by ISBN when there is one, then by title among books that didn't
    come from Open Library, so a second import finds the first's. A match
    found by title whose one edition has no ISBN is given this one, which
    repairs books added before the ISBN was kept. Authors are matched by
    exact name among those without an Open Library ID, the nearest thing to
    identity there is without one; two people sharing a name is a merge for
    review.
    """
    if isbn13:
        by_isbn = await session.scalar(select(Edition.source_id).where(Edition.isbn13 == isbn13))
        if by_isbn is not None:
            return by_isbn, True
    existing = await session.scalar(
        select(Source.id).where(
            func.lower(Source.title) == title.lower(), Source.open_library_work_id.is_(None)
        )
    )
    if existing is not None:
        editions = (
            await session.scalars(select(Edition).where(Edition.source_id == existing))
        ).all()
        if isbn13 and len(editions) == 1 and editions[0].isbn13 is None:
            editions[0].isbn13 = isbn13
            await session.flush()
        return existing, True
    work = Source(title=title)
    session.add(work)
    await session.flush()
    for position, name in enumerate(authors, start=1):
        author = await author_named(session, name)
        session.add(
            SourceCredit(
                source_id=work.id, author_id=author.id, position=position, credited_as=name
            )
        )
    session.add(Edition(source_id=work.id, published_year=year, isbn13=isbn13))
    await session.flush()
    return work.id, False


# Editing a book


ROLES = ("author", "editor", "contributor", "photographer", "illustrator", "translator")


class InvalidBook(ValueError):
    """The reason is written to be shown beside the form."""


@dataclass
class CreditEdit:
    # The author of one of the book's current credits, or None for a new name.
    author_id: uuid.UUID | None
    name: str
    role: str


@dataclass
class EditionEdit:
    id: uuid.UUID
    title: str | None
    publisher: str | None
    published_year: int | None


def _squash(text: str | None) -> str | None:
    return " ".join((text or "").split()) or None


async def edit_book(
    session: AsyncSession,
    work: Source,
    title: str,
    subtitle: str | None,
    credits: list[CreditEdit],
    editions: list[EditionEdit],
) -> None:
    """Change what a book says about itself: its title, subtitle, credits in
    order, and its editions' title, publisher and year. ISBNs and Open
    Library IDs identify the book, so they aren't edited here.

    A credit keeps its author when it names one already credited, and the
    printed name changes. That author's own name changes too when nothing
    else depends on it: no Open Library record, whose name wins, and no
    other book. A new name is matched as add_without_isbn matches one. An
    author left with no book and no outside record is deleted.
    """
    title, subtitle = _squash(title) or "", _squash(subtitle)
    if not title:
        raise InvalidBook("Give the book its title.")
    # Changed by hand, so shown rather than ISBNdb's (isbndb_titles.py). The
    # form sends the title with every edit, so only a change counts.
    if (title, subtitle) != (work.title, work.subtitle):
        work.title_by_person = True
    work.title, work.subtitle = title, subtitle

    current = {
        c.author_id: c
        for c in await session.scalars(
            select(SourceCredit).where(SourceCredit.source_id == work.id)
        )
    }
    rows: list[tuple[Author, str, str]] = []
    for credit in credits:
        name = _squash(credit.name)
        if not name:
            raise InvalidBook("Every credit needs a name; remove the empty one.")
        if credit.role not in ROLES:
            raise InvalidBook(f"“{credit.role}” isn't a role a book credits.")
        if credit.author_id is not None:
            if credit.author_id not in current:
                raise InvalidBook("A credit names an author this book doesn't have.")
            author = await session.get_one(Author, credit.author_id)
            if author.open_library_author_id is None and not await _elsewhere(
                session, author.id, work.id
            ):
                author.name = name
        else:
            author = await author_named(session, name)
        rows.append((author, name, credit.role))
    seen: set[tuple[uuid.UUID, str]] = set()
    for author, name, role in rows:
        if (author.id, role) in seen:
            raise InvalidBook(f"{name} is credited twice as {role}.")
        seen.add((author.id, role))

    await session.execute(delete(SourceCredit).where(SourceCredit.source_id == work.id))
    for position, (author, name, role) in enumerate(rows, start=1):
        session.add(
            SourceCredit(
                source_id=work.id,
                author_id=author.id,
                position=position,
                role=role,
                credited_as=name,
            )
        )
    await session.flush()
    kept = {author.id for author, _, _ in rows}
    await drop_uncredited(session, [a for a in current if a not in kept])

    own = {
        e.id: e for e in await session.scalars(select(Edition).where(Edition.source_id == work.id))
    }
    for change in editions:
        edition = own.get(change.id)
        if edition is None:
            raise InvalidBook("An edition in the form isn't this book's.")
        year = change.published_year
        if year is not None and not 1400 <= year <= 2200:
            raise InvalidBook(f"{year} can't be the year an edition was published.")
        edition_title = _squash(change.title)
        # Only when it differs from the book's, as the model says.
        edition.title = None if edition_title == work.title else edition_title
        publisher = _squash(change.publisher)
        # The same for its publisher and year, each.
        if publisher != edition.publisher:
            edition.publisher_by_person = True
        if year != edition.published_year:
            edition.published_year_by_person = True
        edition.publisher = publisher
        edition.published_year = year
    await session.flush()


async def _elsewhere(session: AsyncSession, author_id: uuid.UUID, source_id: uuid.UUID) -> bool:
    return bool(
        await session.scalar(
            select(
                exists().where(
                    SourceCredit.author_id == author_id, SourceCredit.source_id != source_id
                )
            )
        )
    )


async def drop_uncredited(session: AsyncSession, author_ids: list[uuid.UUID]) -> None:
    """Delete those of these authors no book credits now, unless an outside
    record (Open Library, Wikidata) says who they are."""
    if author_ids:
        await session.execute(
            delete(Author).where(
                Author.id.in_(author_ids),
                Author.open_library_author_id.is_(None),
                Author.wikidata_id.is_(None),
                ~exists().where(SourceCredit.author_id == Author.id),
            )
        )


async def author_named(session: AsyncSession, name: str) -> Author:
    """The author a typed name means: the one author whose name has the same
    key (author_names.name_key: case, accents, punctuation and "Last,
    First" aside), Open Library's included, or a new author when none does,
    or when several do, since which is meant can't be told. Duplicates are
    merged by hand on the author's page. *Ray, 2026-11-08: Open Library's
    "Katarina Cermelj" was left out of matching, and a second was made.*"""
    matches = (
        await session.scalars(select(Author).where(Author.name_key == name_key(name)).limit(2))
    ).all()
    if len(matches) == 1:
        return matches[0]
    author = Author(name=name)
    session.add(author)
    await session.flush()
    return author
