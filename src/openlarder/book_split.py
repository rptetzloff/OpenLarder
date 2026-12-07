"""Splitting editions off a book into a book of their own. *Ray, 2026-12-06:
"split editions from books.... sometimes open library does a horrible job
with that".* An ISBN added joins whichever book has the same Open Library
work (books.py), so where Open Library has put two books under one work,
the second arrives as an edition of the first; merging (book_merge.py) was
the only way back the other way.

What goes with the editions: their buy links, clicks and substitutions,
which hang off an edition; the copies on people's shelves of those
editions; and the recipes indexed only in them. A recipe indexed in both
an edition that goes and one that stays is the moderator's to choose, one
by one (*Ray, 2026-12-06*): it goes, or it stays, and the book it leaves
loses its page there. Copying it to both isn't offered (*Claude's
choice*): a recipe's ingredients, tags, equipment, ratings and notes are
its own, and two of them would be two to keep right.

The new book has the title asked for, the old one's subtitle, credits and
tags (*Claude's choice*: the same authors more often than not; a moderator
changes them after), and its review state. Not its Open Library work,
which is unique and stays with the book Open Library means. The split is
kept in a record (models/merges.py, BookSplit), with that work, so a later
ISBN of it can ask which of the two it belongs to. Merging the new book
back into the old one undoes it.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import references, title_order, visibility
from openlarder.models import (
    BookSplit,
    Edition,
    Recipe,
    RecipeLocation,
    ShelfBook,
    Source,
    SourceCredit,
    SourceTag,
    User,
)


class CantSplit(ValueError):
    """Why, to show beside the button."""


async def family(session: AsyncSession, book_id: uuid.UUID) -> list[uuid.UUID]:
    """The book, and every book split off it, and off those, still here: what
    an ISBN of its Open Library work may be an edition of. *Ray,
    2026-12-06: a later ISBN of a split work asks whoever adds it.* A book
    split off and then merged into some third book isn't followed there:
    the merge decided where its editions belong."""
    found = [book_id]
    frontier = [book_id]
    while frontier:
        frontier = [
            to_id
            for to_id in await session.scalars(
                select(BookSplit.to_id)
                .join(Source, Source.id == BookSplit.to_id)
                .where(BookSplit.from_id.in_(frontier))
                .order_by(BookSplit.split_at)
            )
            if to_id not in found
        ]
        found += frontier
    return found


@dataclass
class Choice:
    """One of the books an ISBN may belong to, as the person adding it is
    shown it: its title, and its editions to tell it by."""

    id: uuid.UUID
    title: str
    subtitle: str | None
    # "Ten Speed Press · 2011 · 9781607740216", newest first.
    editions: list[str]


WHICH = (
    "Open Library has this ISBN under a book that has been split in two here."
    " Which is it an edition of?"
)


async def chosen(session: AsyncSession, viewer: User, into: uuid.UUID | None) -> uuid.UUID | None:
    """The book someone chose, if it's one they can see; else none, so a
    choice of one waiting for someone else's review asks again."""
    if into is None:
        return None
    book = await session.get(Source, into)
    return into if book is not None and await visibility.can_see(session, viewer, book) else None


async def choices(session: AsyncSession, viewer: User, ids: list[uuid.UUID]) -> list[Choice]:
    """Those of these books the person adding an ISBN can see, to choose
    from: one waiting for someone else's review isn't shown."""
    out = []
    for book_id in ids:
        book = await session.get_one(Source, book_id)
        if not await visibility.can_see(session, viewer, book):
            continue
        editions = await session.scalars(
            select(Edition)
            .where(Edition.source_id == book_id)
            .order_by(Edition.published_year.desc().nulls_last(), Edition.isbn13)
        )
        out.append(
            Choice(
                id=book.id,
                title=book.title,
                subtitle=book.subtitle,
                editions=[
                    " · ".join(
                        str(x) for x in (e.title, e.publisher, e.published_year, e.isbn13) if x
                    )
                    for e in editions
                ],
            )
        )
    return out


@dataclass
class Shared:
    """A recipe indexed in editions going and editions staying."""

    id: uuid.UUID
    title: str
    # "1st edition p. 12": where it is in each.
    going: list[str] = field(default_factory=list)
    staying: list[str] = field(default_factory=list)


@dataclass
class Plan:
    # Recipes going with the editions, and staying.
    going: int
    staying: int
    # Those in both, for the moderator to choose for.
    shared: list[Shared]
    # Copies on people's shelves going with the editions: a count only,
    # since a shelf is private.
    shelved: int


def _where(book: Source, edition: Edition, page: str | None) -> str:
    """ "Plenty More (2014), p. 33": an edition by its own title, or the
    book's, and its year."""
    named = edition.title or book.title
    if edition.published_year:
        named += f" ({edition.published_year})"
    return f"{named}, p. {page}" if page else named


async def _editions(session: AsyncSession, book: Source, going: Collection[uuid.UUID]):
    if book.kind != "book":
        raise CantSplit("Only a book's editions can be split off.")
    editions = list(await session.scalars(select(Edition).where(Edition.source_id == book.id)))
    ids = {e.id for e in editions}
    if not going:
        raise CantSplit("Choose the editions to split off.")
    if not set(going) <= ids:
        raise CantSplit("Those aren't all editions of this book.")
    if set(going) == ids:
        raise CantSplit("At least one edition stays with the book.")
    return editions


async def plan(session: AsyncSession, book: Source, going: Collection[uuid.UUID]) -> Plan:
    """What splitting these editions off would move."""
    editions = {e.id: e for e in await _editions(session, book, going)}
    places: dict[uuid.UUID, Shared] = {}
    titles: dict[uuid.UUID, str] = {
        recipe_id: title
        for recipe_id, title in await session.execute(
            select(Recipe.id, Recipe.title).where(Recipe.source_id == book.id)
        )
    }
    for recipe_id, edition_id, page in await session.execute(
        select(RecipeLocation.recipe_id, RecipeLocation.edition_id, RecipeLocation.page).where(
            RecipeLocation.source_id == book.id
        )
    ):
        shared = places.setdefault(recipe_id, Shared(recipe_id, titles.get(recipe_id, "")))
        where = _where(book, editions[edition_id], page)
        (shared.going if edition_id in going else shared.staying).append(where)
    shelved = len(
        list(
            await session.scalars(
                select(ShelfBook.shelf_id).where(
                    ShelfBook.source_id == book.id, ShelfBook.edition_id.in_(going)
                )
            )
        )
    )
    return Plan(
        going=sum(1 for s in places.values() if s.going and not s.staying),
        staying=len(titles) - sum(1 for s in places.values() if s.going),
        shared=sorted(
            (s for s in places.values() if s.going and s.staying),
            key=lambda s: title_order.of(s.title),
        ),
        shelved=shelved,
    )


async def split(
    session: AsyncSession,
    book: Source,
    going: Collection[uuid.UUID],
    title: str,
    # Of the recipes in both, those that go; the rest stay.
    moving: Collection[uuid.UUID],
    by: User | None = None,
) -> Source:
    """Split the editions off into a new book; the new book."""
    title = " ".join(title.split())
    if not title:
        raise CantSplit("Give the new book a title.")
    found = await plan(session, book, going)
    shared = {s.id for s in found.shared}
    if not set(moving) <= shared:
        raise CantSplit("Only a recipe in both can be chosen to go.")
    going = set(going)

    new = Source(
        kind="book",
        title=title,
        subtitle=book.subtitle,
        created_by=by.id if by else book.created_by,
        review=book.review,
        review_note=book.review_note,
        reviewed_by=book.reviewed_by,
        reviewed_at=book.reviewed_at,
    )
    session.add(new)
    await session.flush()
    credits = list(
        await session.scalars(select(SourceCredit).where(SourceCredit.source_id == book.id))
    )
    for c in credits:
        session.add(
            SourceCredit(
                source_id=new.id,
                author_id=c.author_id,
                role=c.role,
                position=c.position,
                credited_as=c.credited_as,
            )
        )
    tags = list(
        await session.scalars(select(SourceTag.tag_id).where(SourceTag.source_id == book.id))
    )
    for tag_id in tags:
        session.add(SourceTag(source_id=new.id, tag_id=tag_id))
    await session.flush()

    # Which recipes go: those only in the editions going, and those chosen.
    going_recipes = set(moving)
    by_recipe: dict[uuid.UUID, set[uuid.UUID]] = {}
    for recipe_id, edition_id in await session.execute(
        select(RecipeLocation.recipe_id, RecipeLocation.edition_id).where(
            RecipeLocation.source_id == book.id
        )
    ):
        by_recipe.setdefault(recipe_id, set()).add(edition_id)
    going_recipes |= {r for r, eds in by_recipe.items() if eds <= going}

    # The places, lifted off before their recipes and editions move (their
    # keys join source, recipe and edition); each recipe keeps only those
    # in the book it's left in.
    places = [
        {c.key: getattr(row, c.key) for c in RecipeLocation.__table__.columns}
        for row in await session.scalars(
            select(RecipeLocation).where(RecipeLocation.source_id == book.id)
        )
    ]
    await session.execute(delete(RecipeLocation).where(RecipeLocation.source_id == book.id))
    await session.execute(update(Edition).where(Edition.id.in_(going)).values(source_id=new.id))
    if going_recipes:
        await session.execute(
            update(Recipe).where(Recipe.id.in_(going_recipes)).values(source_id=new.id)
        )
    kept = []
    for place in places:
        goes = place["recipe_id"] in going_recipes
        if goes != (place["edition_id"] in going):
            continue
        place["source_id"] = new.id if goes else book.id
        kept.append(place)
    if kept:
        await session.execute(insert(RecipeLocation), kept)
    # An edition's own title, where it's now the book's.
    for edition in await session.scalars(select(Edition).where(Edition.source_id == new.id)):
        if edition.title and edition.title.casefold() == title.casefold():
            edition.title = None

    # People's copies of those editions go to the new book, shelf by shelf.
    await session.execute(
        update(ShelfBook)
        .where(ShelfBook.source_id == book.id, ShelfBook.edition_id.in_(going))
        .values(source_id=new.id)
    )
    await session.flush()
    for source_id in (book.id, new.id):
        await references.relink(session, source_id)
    session.add(
        BookSplit(
            from_id=book.id,
            from_title=book.title,
            to_id=new.id,
            open_library_work_id=book.open_library_work_id,
            editions=[str(e) for e in going],
            recipes=[str(r) for r in going_recipes],
            split_by=by.id if by else None,
        )
    )
    await session.flush()
    return new
