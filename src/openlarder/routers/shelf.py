"""Your shelves: the books you own (migrations 0062, 0063), the ones you
want (0078), and since 0089 several shelves, named, and books ordered.
*SCOPING.md: "mark books you own, filter search to your shelf".*

A book goes on a shelf from its page, with the edition you have if it
has several, so a recipe's page opens at your edition's page number.
Search's "Only my shelf" (routers/search.py, shelf=true) keeps to the books
you have on any of them. Books only: a website or a show isn't something you
own a copy of.

**Shelves** (*Ray, 2026-12-06: "separate shelf locations for books (I have
a shelf in kitchen and living room and loft, for example, and ordered but
not delivered)"*). Asked, he chose shelves as larder lists are: several,
yours to name and order, each shared with the groups you choose on its own.
A book may be on two of them, a copy on each. Everyone who had a shelf
before has one called "My shelf", and the first book anyone puts on a shelf
makes theirs (*Claude's choice*, the name too).

**A book you want** (*Ray, 2026-11-14*), **or have ordered** (*Ray,
2026-12-06*), is on a shelf too, as equipment's "want" is on a list (*Ray,
asked*): an ordered book can go on the shelf it's for, and stays there when
it arrives. A book on a shelf is had, ordered or wanted, one of the three.
Search and its count are of the books had: ordered isn't had until it has
arrived (*Ray*). A wanted book has no edition; an ordered one may.

Adding in bulk (pasted ISBNs, books checked in a list) puts a book on the
shelf chosen, unless it's on one of that shelf owner's shelves already: then
it stays where it is, raised from wanted to ordered or had if the batch is
nearer had, and is said to be there (*Claude's choice*: a list pasted onto a
new shelf shouldn't make a second copy of everything; a second copy is put
on from a book's page, or by moving one). A book had is never made wanted
or ordered by a batch.

Private, like the larder: it isn't in the edit history, the dumps or the
API's public reads. Shared the same way too (*Ray, 2026-11-11*): a shelf's
owner chooses which of their household groups see it; a group's view
members see it, its edit and admin members put books on it, take them off
and move them, onto that shelf or off it. Naming, removing, sharing and
ordering a shelf stay its owner's. Search
with your shelf counts the shelves shared with you. A book you can't see (a
private one not shared with you) isn't shown to you on anyone's shelf.

**Your shelves on a map** (*Ray, 2026-12-06: "put someone's cookbooks on a
map... so they can see all their cookbooks that have cuisine from a
country"*): each of the books you have, on each country of each cuisine
it's tagged with (tags.countries, migration 0087). A book's own tags, as
the sources list's cuisine is: its recipes' don't put it on the map.
Books you have, not ones you want or have ordered (*Ray*), on your shelves
and those shared with you, as search's are, or on the ones named. *Reversed,
Ray, 2026-12-06: "yes it should show shared... shared is intended for family
situations (me and my wife)... there could be an additional option that
doesn't show them".* #242 had your own shelves only (*Claude's choice*); the
option is the choice of shelves search has.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from openlarder import book_split, daily, edition_covers, isbn, openlibrary, title_order, visibility
from openlarder.auth import CurrentUser, SameOrigin
from openlarder.books import (
    AlreadyIndexed,
    WhichBook,
    add_book,
    add_edition,
    add_from_isbndb,
    same_by_isbndb,
)
from openlarder.countries import COUNTRIES
from openlarder.db import Session
from openlarder.models import (
    Edition,
    Group,
    GroupMember,
    Shelf,
    ShelfBook,
    ShelfGroup,
    Source,
    SourceTag,
    Tag,
    TagKind,
    User,
)
from openlarder.routers.book_requests import ask_for_isbn
from openlarder.routers.covers import Hardcover
from openlarder.routers.sources import (
    BookSummary,
    Transport,
    _check_title,
    _mark_new,
    summaries,
)

router = APIRouter(prefix="/api/shelf", tags=["shelf"])
# More than any kitchen holds, on all of someone's shelves together; a bound
# on what one person's rows can grow to.
MAX_BOOKS = 5000
# The larder's limit on lists.
MAX_SHELVES = 50
# Group roles that change what's on a shelf shared with them.
EDITING_ROLES = ("edit", "admin")
# Books new to OpenLarder that a member's pasted ISBNs may add in a day,
# from Open Library (*Claude's choice*: a big shelf in a day or two, not a
# flood of books waiting for review). Moderators and admins aren't limited.
NEW_PER_DAY = 200
# Books checked in a list and sent at once (*Claude's choice*): more than
# five of the Sources list's pages of 100, and one request the server answers
# quickly; a person's shelves hold MAX_BOOKS whatever arrives.
MAX_CHOSEN = 500
# What the first shelf is called, made by the first book put on one, and
# what everyone's shelf became in migration 0089 (*Claude's choice*).
FIRST_SHELF = "My shelf"

State = Literal["have", "ordered", "want"]
# Nearest had first: a batch raises a book's state, never lowers it.
NEARNESS = {"want": 0, "ordered": 1, "have": 2}


class GroupRef(BaseModel):
    id: uuid.UUID
    name: str


def seen_shelf_ids(user: User):
    """The shelves a person sees: their own, and those shared with a group
    they're in."""
    shared = (
        select(ShelfGroup.shelf_id)
        .join(GroupMember, GroupMember.group_id == ShelfGroup.group_id)
        .where(GroupMember.user_id == user.id)
    )
    return select(Shelf.id).where(or_(Shelf.owner_id == user.id, Shelf.id.in_(shared)))


def shelf_source_ids(
    user: User, shelves: Sequence[uuid.UUID] = (), states: Sequence[str] = ("have",)
):
    """The books someone has, on their shelves and those shared with them,
    that they can see; only on the shelves named, if some are, of those
    (a shelf they can't see names nothing). Not the ones wanted or ordered:
    search with your shelf is for what's in the kitchen (*Ray, 2026-11-14,
    2026-12-06*). With states, those on them in any of the states given."""
    query = (
        select(ShelfBook.source_id)
        .join(Source, Source.id == ShelfBook.source_id)
        .where(
            ShelfBook.shelf_id.in_(seen_shelf_ids(user)),
            ShelfBook.state.in_(states),
            visibility.sources_seen_by(user),
        )
        .distinct()
    )
    if shelves:
        query = query.where(ShelfBook.shelf_id.in_(shelves))
    return query


# Books not yours (*Ray, 2026-12-06: "we need to be able to show books that
# are *not* on a user's shelf too"; asked, both*): "have", those you don't
# have, wanted and ordered ones among them, since they aren't in the
# kitchen yet; "shelf", those on none of your shelves, in any state. Of the
# shelves named, if some are: not on yours, maybe on a family's.
NotMine = Literal["have", "shelf"]


def not_on_shelves(column, user: User, which: NotMine, shelves: Sequence[uuid.UUID] = ()):
    """A condition on a source's id: not among the books `which` says."""
    states = ("have",) if which == "have" else get_args(State)
    return column.not_in(shelf_source_ids(user, shelves, states))


@dataclass
class Access:
    row: Shelf
    owner: bool
    editable: bool


async def _access(session, user: User, shelf_id: uuid.UUID) -> Access:
    """The shelf, and what this person may do with it; 404 if they can't
    see it."""
    row = await session.get(Shelf, shelf_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such shelf.")
    if row.owner_id == user.id:
        return Access(row, owner=True, editable=True)
    roles = set(
        await session.scalars(
            select(GroupMember.role)
            .join(ShelfGroup, ShelfGroup.group_id == GroupMember.group_id)
            .where(ShelfGroup.shelf_id == row.id, GroupMember.user_id == user.id)
        )
    )
    if not roles:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such shelf.")
    return Access(row, owner=False, editable=bool(roles & set(EDITING_ROLES)))


async def _editable(session, user: User, shelf_id: uuid.UUID) -> Shelf:
    access = await _access(session, user, shelf_id)
    if not access.editable:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "You can see this shelf, but not change what's on it."
        )
    return access.row


async def _owned(session, user: User, shelf_id: uuid.UUID) -> Shelf:
    access = await _access(session, user, shelf_id)
    if not access.owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the shelf's owner can do that.")
    return access.row


async def _first_shelf(session, user: User) -> Shelf:
    """Your first shelf, for a book put on "a shelf" with none said; made,
    as "My shelf", if you have none yet."""
    row = await session.scalar(
        select(Shelf)
        .where(Shelf.owner_id == user.id)
        .order_by(Shelf.position, Shelf.created_at)
        .limit(1)
    )
    if row is None:
        row = Shelf(owner_id=user.id, name=FIRST_SHELF, position=0)
        session.add(row)
        await session.flush()
    return row


async def _target(session, user: User, shelf_id: uuid.UUID | None) -> Shelf:
    if shelf_id is None:
        return await _first_shelf(session, user)
    return await _editable(session, user, shelf_id)


class ShelfEntry(BookSummary):
    edition_id: uuid.UUID | None
    # The edition owned or ordered, as its year and ISBN, when it's been said.
    edition_year: int | None = None
    edition_isbn13: str | None = None
    # Had, ordered or wanted.
    state: State = "have"
    added_at: datetime


class ShelfOut(BaseModel):
    id: uuid.UUID
    name: str
    position: int
    books: list[ShelfEntry]
    # Yours, or shared with you by its owner (their display name).
    mine: bool = True
    owner_name: str | None = None
    # Whether you may change what's on it.
    editable: bool = True
    # The groups it's shared with: all of them for its owner, the ones
    # you're in otherwise.
    shared_with: list[GroupRef] = []


class Shelves(BaseModel):
    # Yours in your order, then those shared with you.
    shelves: list[ShelfOut]
    # Your groups, to share a shelf with.
    groups: list[GroupRef] = []


async def _books(session, viewer: User, shelf_ids: list[uuid.UUID]):
    """Each shelf's books, as cards, of the books the viewer can see."""
    rows = (
        await session.execute(
            select(Source, ShelfBook, Edition)
            .join(ShelfBook, ShelfBook.source_id == Source.id)
            .outerjoin(Edition, Edition.id == ShelfBook.edition_id)
            .where(ShelfBook.shelf_id.in_(shelf_ids), visibility.sources_seen_by(viewer))
            .order_by(title_order.key(Source.title), Source.id)
        )
    ).all()
    distinct = list({s.id: s for s, _, _ in rows}.values())
    cards = {c.id: c for c in await summaries(session, distinct)}
    found: dict[uuid.UUID, list[ShelfEntry]] = {}
    for source, shelved, edition in rows:
        found.setdefault(shelved.shelf_id, []).append(
            ShelfEntry(
                **cards[source.id].model_dump(),
                edition_id=shelved.edition_id,
                edition_year=edition.published_year if edition else None,
                edition_isbn13=edition.isbn13 if edition else None,
                state=shelved.state,
                added_at=shelved.created_at,
            )
        )
    return found


async def _seen(session, user: User, books: bool = True) -> Shelves:
    """The shelves this person sees, with their books if asked."""
    shelves = list(
        await session.scalars(
            select(Shelf)
            .where(Shelf.id.in_(seen_shelf_ids(user)))
            .order_by((Shelf.owner_id != user.id), Shelf.position, Shelf.created_at)
        )
    )
    ids = [s.id for s in shelves]
    on = await _books(session, user, ids) if books else {}
    my_groups = dict(
        (
            await session.execute(
                select(Group.id, Group.name)
                .join(GroupMember, GroupMember.group_id == Group.id)
                .where(GroupMember.user_id == user.id)
                .order_by(func.lower(Group.name))
            )
        ).all()
    )
    roles = dict(
        (
            await session.execute(
                select(GroupMember.group_id, GroupMember.role).where(GroupMember.user_id == user.id)
            )
        ).all()
    )
    sharing: dict[uuid.UUID, list[GroupRef]] = {}
    for shelf_id, group_id, name in await session.execute(
        select(ShelfGroup.shelf_id, Group.id, Group.name)
        .join(Group, Group.id == ShelfGroup.group_id)
        .where(ShelfGroup.shelf_id.in_(ids))
        .order_by(func.lower(Group.name))
    ):
        sharing.setdefault(shelf_id, []).append(GroupRef(id=group_id, name=name))
    owners = dict(
        (
            await session.execute(
                select(User.id, User.display_name).where(
                    User.id.in_({s.owner_id for s in shelves if s.owner_id != user.id})
                )
            )
        ).all()
    )
    out = []
    for shelf in shelves:
        own = shelf.owner_id == user.id
        shared = sharing.get(shelf.id, [])
        out.append(
            ShelfOut(
                id=shelf.id,
                name=shelf.name,
                position=shelf.position,
                books=on.get(shelf.id, []),
                mine=own,
                owner_name=None if own else owners.get(shelf.owner_id),
                editable=own or any(roles.get(g.id) in EDITING_ROLES for g in shared),
                shared_with=shared if own else [g for g in shared if g.id in my_groups],
            )
        )
    return Shelves(shelves=out, groups=[GroupRef(id=i, name=n) for i, n in my_groups.items()])


@router.get("", response_model=Shelves)
async def mine(user: CurrentUser, session: Session, books: bool = True) -> Shelves:
    """Your shelves, then those shared with you; without their books if
    asked, for a page that only offers a choice of shelf."""
    return await _seen(session, user, books=books)


def _one(all_shelves: Shelves, shelf_id: uuid.UUID) -> ShelfOut:
    return next(s for s in all_shelves.shelves if s.id == shelf_id)


def _tidy(text: str) -> str:
    return " ".join(text.split())


class ShelfIn(BaseModel):
    name: str = Field(max_length=100)
    position: int | None = None


@router.post("/shelves", response_model=ShelfOut, status_code=201, dependencies=[SameOrigin])
async def add_shelf(body: ShelfIn, user: CurrentUser, session: Session) -> ShelfOut:
    name = _tidy(body.name)
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give the shelf a name.")
    count = await session.scalar(select(func.count()).where(Shelf.owner_id == user.id))
    if count >= MAX_SHELVES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"At most {MAX_SHELVES} shelves.")
    row = Shelf(owner_id=user.id, name=name, position=body.position or count)
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return ShelfOut(id=row.id, name=row.name, position=row.position, books=[])


@router.patch("/shelves/{shelf_id}", response_model=ShelfOut, dependencies=[SameOrigin])
async def change_shelf(
    shelf_id: uuid.UUID, body: ShelfIn, user: CurrentUser, session: Session
) -> ShelfOut:
    row = await _owned(session, user, shelf_id)
    name = _tidy(body.name)
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give the shelf a name.")
    row.name = name
    if body.position is not None:
        row.position = body.position
    await session.commit()
    return _one(await _seen(session, user), row.id)


class OrderIn(BaseModel):
    shelves: list[uuid.UUID] = Field(max_length=MAX_SHELVES)


@router.put("/shelves", response_model=Shelves, dependencies=[SameOrigin])
async def order_shelves(body: OrderIn, user: CurrentUser, session: Session) -> Shelves:
    """Your shelves in the order given, every one of them: set whole, so
    two can't share a place (*Ray, 2026-12-08*: "Shelf order"). Shelves
    shared with you keep their owner's order, after yours."""
    rows = {r.id: r for r in await session.scalars(select(Shelf).where(Shelf.owner_id == user.id))}
    if len(body.shelves) != len(set(body.shelves)) or set(body.shelves) != set(rows):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Give every one of your shelves, each once: they've changed since. Reload the page.",
        )
    for position, shelf_id in enumerate(body.shelves):
        rows[shelf_id].position = position
    await session.commit()
    return await _seen(session, user)


@router.delete("/shelves/{shelf_id}", status_code=204, dependencies=[SameOrigin])
async def remove_shelf(shelf_id: uuid.UUID, user: CurrentUser, session: Session) -> Response:
    """The shelf and every book on it."""
    await session.delete(await _owned(session, user, shelf_id))
    await session.commit()
    return Response(status_code=204)


class SharingIn(BaseModel):
    groups: list[uuid.UUID] = Field(default=[], max_length=50)


@router.put("/shelves/{shelf_id}/groups", response_model=ShelfOut, dependencies=[SameOrigin])
async def share(
    shelf_id: uuid.UUID, body: SharingIn, user: CurrentUser, session: Session
) -> ShelfOut:
    """Choose which of your groups see a shelf of yours; joining a group
    shares nothing by itself."""
    row = await _owned(session, user, shelf_id)
    chosen = set(body.groups)
    in_them = set(
        await session.scalars(
            select(GroupMember.group_id).where(
                GroupMember.user_id == user.id, GroupMember.group_id.in_(chosen)
            )
        )
    )
    if chosen - in_them:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You can only share with groups you're in.")
    await session.execute(
        delete(ShelfGroup).where(ShelfGroup.shelf_id == row.id, ShelfGroup.group_id.not_in(chosen))
    )
    held = set(
        await session.scalars(select(ShelfGroup.group_id).where(ShelfGroup.shelf_id == row.id))
    )
    for group_id in chosen - held:
        session.add(ShelfGroup(shelf_id=row.id, group_id=group_id))
    await session.commit()
    return _one(await _seen(session, user), row.id)


class MapCountry(BaseModel):
    code: str
    name: str
    # Which of the books, by id: a book of two countries is in both.
    books: list[uuid.UUID]


class ShelfMap(BaseModel):
    # The countries your books are from, the most books first.
    countries: list[MapCountry]
    # Those books, A to Z.
    books: list[BookSummary]
    # How many books you have, and how many of them aren't on the map: no
    # cuisine, or none with a country.
    have: int
    off_map: int


# Before /{source_id}, which would otherwise take "map" for a book.
@router.get("/map", response_model=ShelfMap)
async def on_a_map(
    user: CurrentUser,
    session: Session,
    # Only the books on these shelves, of those you see; all when none.
    shelf_list: Annotated[list[uuid.UUID] | None, Query()] = None,
) -> ShelfMap:
    """The books you have, by the countries of their cuisines."""
    shelves = shelf_list or []
    if len(shelves) > MAX_SHELVES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {MAX_SHELVES} shelves at once."
        )
    sources = list(
        await session.scalars(
            select(Source)
            .where(Source.id.in_(shelf_source_ids(user, shelves)))
            .order_by(title_order.key(Source.title), Source.id)
        )
    )
    rows = (
        await session.execute(
            select(SourceTag.source_id, Tag.countries)
            .join(Tag, Tag.id == SourceTag.tag_id)
            .where(
                SourceTag.source_id.in_([s.id for s in sources]),
                Tag.kind == TagKind.CUISINE,
            )
        )
    ).all()
    by_country: dict[str, set[uuid.UUID]] = {}
    for source_id, codes in rows:
        for code in codes:
            by_country.setdefault(code, set()).add(source_id)
    placed = set().union(*by_country.values())
    order = {s.id: i for i, s in enumerate(sources)}
    countries = [
        MapCountry(code=code, name=COUNTRIES.get(code, code), books=sorted(ids, key=order.get))
        for code, ids in by_country.items()
    ]
    countries.sort(key=lambda c: (-len(c.books), c.name.casefold()))
    return ShelfMap(
        countries=countries,
        books=await summaries(session, [s for s in sources if s.id in placed]),
        have=len(sources),
        off_map=len(sources) - len(placed),
    )


async def _held(session, owner_id: uuid.UUID) -> int:
    return await session.scalar(
        select(func.count())
        .select_from(ShelfBook)
        .join(Shelf, Shelf.id == ShelfBook.shelf_id)
        .where(Shelf.owner_id == owner_id)
    )


async def _room(session, owner_id: uuid.UUID) -> None:
    if await _held(session, owner_id) >= MAX_BOOKS:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Shelves hold at most {MAX_BOOKS:,} books between them."
        )


@dataclass
class Put:
    # Put on, or raised: False when it was already there as near had.
    changed: bool
    # Where it is, and as what, now.
    shelf: Shelf
    state: str


async def _put(session, shelf: Shelf, source: Source, edition_id, state: State) -> Put:
    """A book of a batch, onto the shelf chosen unless it's on one of that
    shelf owner's already; raised there if the batch is nearer had."""
    rows = (
        await session.execute(
            select(ShelfBook, Shelf)
            .join(Shelf, Shelf.id == ShelfBook.shelf_id)
            .where(Shelf.owner_id == shelf.owner_id, ShelfBook.source_id == source.id)
            .order_by((ShelfBook.shelf_id != shelf.id), Shelf.position, Shelf.created_at)
        )
    ).all()
    if rows:
        # On the shelf chosen, if it's there; or the one nearest had.
        row, where = max(rows, key=lambda r: (r[1].id == shelf.id, NEARNESS[r[0].state]))
        if NEARNESS[row.state] >= NEARNESS[state]:
            return Put(False, where, row.state)
        row.state = state
        if edition_id is not None:
            row.edition_id = edition_id
        return Put(True, where, state)
    await _room(session, shelf.owner_id)
    session.add(
        ShelfBook(
            shelf_id=shelf.id,
            source_id=source.id,
            state=state,
            edition_id=None if state == "want" else edition_id,
        )
    )
    return Put(True, shelf, state)


class ByIsbn(BaseModel):
    isbn: str = Field(max_length=40)
    # The whole batch's (*Ray, 2026-12-06: one choice per batch*).
    state: State = "have"
    # Your first shelf, if none is said.
    shelf_id: uuid.UUID | None = None
    # Which book it's an edition of, where its Open Library work has been
    # split here and the first answer was "which" (book_split.py).
    into: uuid.UUID | None = None


Outcome = Literal["added", "already", "new", "waiting", "not_found", "which"]


class ShelvedByIsbn(BaseModel):
    isbn13: str
    # added: it's here, and now on a shelf (its ISBN too, if ISBNdb or
    # Open Library had it as another edition of a book here); already: it
    # was; new: it wasn't here, and is now, from ISBNdb or Open Library,
    # waiting for review if you're not a moderator, and asked to be
    # indexed; waiting: someone else added it and it's waiting for review;
    # not_found: neither knows it; which: its Open Library work has been
    # split here, and you're asked which of `choices` it's of (*Ray,
    # 2026-12-06*).
    outcome: Outcome
    source_id: uuid.UUID | None = None
    title: str | None = None
    # Which shelf it's on, and as what: for "already", where it was, and
    # what it stayed, nearer had than the batch asked.
    shelf_id: uuid.UUID | None = None
    shelf_name: str | None = None
    state: State | None = None
    choices: list[book_split.Choice] = []


@router.post("/isbn", response_model=ShelvedByIsbn, dependencies=[SameOrigin])
async def by_isbn(
    body: ByIsbn, user: CurrentUser, session: Session, transport: Transport, hc: Hardcover
) -> ShelvedByIsbn:
    """One ISBN of a batch pasted on Your shelves (*Ray, 2026-12-06: "bulk
    add books to shelf or want list"*); the page sends them one at a time, so
    ISBNdb and Open Library are asked at a person's pace and each is
    answered as it's done. A book here goes on the shelf at the edition the
    ISBN names. One that isn't joins the book ISBNdb says it's another
    edition of, if that's here (books.same_by_isbndb), or is added from
    ISBNdb, or from Open Library
    when ISBNdb doesn't know it, as a contributor's would be (a
    member's waits for review, *Ray*), and asked to be indexed. Without the
    contributor agreement (*Ray, 2026-12-06: an exception, since nothing in
    it is their own writing*)."""
    try:
        isbn13 = isbn.normalise(body.isbn)
    except isbn.InvalidIsbn as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    shelf = await _target(session, user, body.shelf_id)
    edition = await session.scalar(select(Edition).where(Edition.isbn13 == isbn13))
    if edition is None:
        if not user.publishes_directly and not await daily.take(
            session, "shelf_isbn_new", str(user.id), NEW_PER_DAY
        ):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"{NEW_PER_DAY} books new to OpenLarder a day, from a shelf. Try the rest"
                " tomorrow.",
            )
        # ISBNdb first, and the book from its record; Open Library for what
        # ISBNdb doesn't know (*Ray, 2026-12-13*; books.add_from_isbndb).
        answer = await edition_covers.isbndb_has(isbn13, hc.isbndb_key, hc.isbndb_transport)
        record = answer[1]
        added = False
        if record is not None:
            same = await same_by_isbndb(session, isbn13, record)
            if len(same) == 1:
                # Another edition of the one book ISBNdb names (*Ray,
                # 2026-12-13: "Join it"*; books.py). Not of one waiting
                # for review that isn't theirs to see: said before the
                # join, which what follows would otherwise keep.
                if not await visibility.can_see(
                    session, user, await session.get_one(Source, same[0])
                ):
                    return ShelvedByIsbn(isbn13=isbn13, outcome="waiting")
                await add_edition(session, isbn13, same[0])
                source_id, existed = same[0], True
            else:
                source_id, existed = await add_from_isbndb(session, isbn13, record), False
                # Whose it is, and waiting if it's a member's, before
                # ISBNdb's record is kept: keeping it suggests to a
                # moderator what the record says of a book anyone can
                # see, and this one was that until marked (seen on the
                # built image, 2026-12-13: a waiting book's other ISBN
                # sat in the queue).
                await _mark_new(session, user, source_id)
            named, by = record.title, ", ".join(record.authors) or None
            await edition_covers.ask_for_isbn(
                session, isbn13, hc.token, hc.transport, isbndb_answer=answer
            )
            added = True
        else:
            try:
                found = await openlibrary.find_by_isbn(isbn13, transport)
            except openlibrary.NotFound:
                return ShelvedByIsbn(isbn13=isbn13, outcome="not_found")
            except openlibrary.Unavailable:
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY,
                    "Open Library didn't answer. Try again in a minute.",
                ) from None
            try:
                source_id, existed = await add_book(
                    session, found, await book_split.chosen(session, user, body.into)
                )
            except AlreadyIndexed as exc:
                # The same edition, known by Open Library's edition ID.
                edition = await session.scalar(
                    select(Edition).where(Edition.source_id == exc.source_id).limit(1)
                )
            except WhichBook as exc:
                shown = await book_split.choices(session, user, exc.books)
                if not shown:
                    return ShelvedByIsbn(isbn13=isbn13, outcome="waiting")
                await session.commit()  # the day's count, taken above
                return ShelvedByIsbn(
                    isbn13=isbn13, outcome="which", title=found.title, choices=shown
                )
            else:
                named, by = found.title, ", ".join(a.name for a in found.authors) or None
                # Its cover from Hardcover and its record from ISBNdb,
                # whichever book it joined.
                await edition_covers.ask_for_isbn(
                    session,
                    isbn13,
                    hc.token,
                    hc.transport,
                    hc.isbndb_key,
                    hc.isbndb_transport,
                    answer,
                )
                added = True
        if added:
            if existed:
                # A new edition of a book here: it joins it, and the book's
                # adder and review stay as they were (before this, the book was
                # sent back for review as the paster's).
                edition = await session.scalar(select(Edition).where(Edition.isbn13 == isbn13))
            else:
                await _mark_new(session, user, source_id)
                await _check_title(session, source_id)
                source = await session.get_one(Source, source_id)
                await ask_for_isbn(
                    session,
                    isbn13,
                    named,
                    by,
                    user,
                    source_id=source_id if source.review == "published" else None,
                )
                edition_id = await session.scalar(
                    select(Edition.id).where(Edition.isbn13 == isbn13)
                )
                put = await _put(session, shelf, source, edition_id, body.state)
                await session.commit()
                return ShelvedByIsbn(
                    isbn13=isbn13,
                    outcome="new",
                    source_id=source_id,
                    title=source.title,
                    shelf_id=put.shelf.id,
                    shelf_name=put.shelf.name,
                    state=put.state,
                )
    source = await session.get_one(Source, edition.source_id)
    if not await visibility.can_see(session, user, source):
        return ShelvedByIsbn(isbn13=isbn13, outcome="waiting")
    if source.kind != "book":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That isn't a book.")
    put = await _put(session, shelf, source, edition.id, body.state)
    await session.commit()
    return ShelvedByIsbn(
        isbn13=isbn13,
        outcome="added" if put.changed else "already",
        source_id=source.id,
        title=source.title,
        shelf_id=put.shelf.id,
        shelf_name=put.shelf.name,
        state=put.state,
    )


class Chosen(BaseModel):
    # Checked in the Sources list or search's results, as many as a page
    # shows and more after "Show more".
    sources: list[uuid.UUID] = Field(min_length=1, max_length=MAX_CHOSEN)
    state: State = "have"
    # Your first shelf, if none is said.
    shelf_id: uuid.UUID | None = None


class ChosenOut(BaseModel):
    # Put on, or raised, as asked; there already, on that shelf or another
    # of its owner's, as near had; and not books, or not ones you can see,
    # which nothing is done to.
    added: int
    already: int
    skipped: int
    # The shelf they were put on.
    shelf_id: uuid.UUID
    shelf_name: str


@router.post("/chosen", response_model=ChosenOut, dependencies=[SameOrigin])
async def chosen(body: Chosen, user: CurrentUser, session: Session) -> ChosenOut:
    """Books checked in a list, onto a shelf at once (*Ray, 2026-12-06*:
    books checked in lists, and one choice a batch). With no edition said,
    as from a book's page."""
    shelf = await _target(session, user, body.shelf_id)
    wanted = list(dict.fromkeys(body.sources))
    books = list(
        await session.scalars(
            select(Source).where(
                Source.id.in_(wanted),
                Source.kind == "book",
                visibility.sources_seen_by(user),
            )
        )
    )
    added = 0
    for source in books:
        added += (await _put(session, shelf, source, None, body.state)).changed
    await session.commit()
    return ChosenOut(
        added=added,
        already=len(books) - added,
        skipped=len(wanted) - len(books),
        shelf_id=shelf.id,
        shelf_name=shelf.name,
    )


class Moving(BaseModel):
    sources: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BOOKS)
    to: uuid.UUID


class MovedOut(BaseModel):
    moved: int
    # On the shelf moved to already, so left there as it was, and taken
    # off the one moved from.
    already: int


@router.post("/shelves/{shelf_id}/move", response_model=MovedOut, dependencies=[SameOrigin])
async def move(shelf_id: uuid.UUID, body: Moving, user: CurrentUser, session: Session) -> MovedOut:
    """Books from one shelf to another, each as it was (had, ordered or
    wanted, and its edition): to split a shelf into the places books are.
    Both shelves must be ones you may change: yours, or shared with you by
    a group you edit for, as putting a book on one and taking it off the
    other would be (*Ray, 2026-12-08*; #246 had one owner's shelves only).
    Onto another owner's, the books count toward their shelves' limit."""
    source_shelf = await _editable(session, user, shelf_id)
    to = await _editable(session, user, body.to)
    rows = list(
        await session.scalars(
            select(ShelfBook).where(
                ShelfBook.shelf_id == source_shelf.id,
                ShelfBook.source_id.in_(body.sources),
                ShelfBook.source_id.in_(select(Source.id).where(visibility.sources_seen_by(user))),
            )
        )
    )
    there = set(
        await session.scalars(
            select(ShelfBook.source_id).where(
                ShelfBook.shelf_id == to.id, ShelfBook.source_id.in_([r.source_id for r in rows])
            )
        )
    )
    if to.owner_id != source_shelf.owner_id:
        arriving = len([r for r in rows if r.source_id not in there])
        if await _held(session, to.owner_id) + arriving > MAX_BOOKS:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Shelves hold at most {MAX_BOOKS:,} books between them: "
                "that shelf's owner hasn't room for these.",
            )
    moved = 0
    for row in rows:
        if to.id == source_shelf.id:
            continue
        if row.source_id in there:
            await session.delete(row)
        else:
            row.shelf_id = to.id
            moved += 1
    await session.commit()
    return MovedOut(moved=moved, already=len([r for r in rows if r.source_id in there]))


async def _seen_book(session, user: User, source_id: uuid.UUID) -> Source:
    source = await session.scalar(
        select(Source).where(Source.id == source_id, visibility.sources_seen_by(user))
    )
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such book.")
    if source.kind != "book":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only books go on a shelf.")
    return source


class BookOnShelf(BaseModel):
    """A shelf you see, and the book on it, or not."""

    shelf_id: uuid.UUID
    name: str
    mine: bool
    owner_name: str | None
    editable: bool
    # Had, ordered or wanted on it; or not on it.
    state: State | None = None
    edition_id: uuid.UUID | None = None


class OnShelf(BaseModel):
    source_id: uuid.UUID
    # Every shelf you see, yours first in your order: whether it's on each.
    shelves: list[BookOnShelf]


@router.get("/{source_id}", response_model=OnShelf)
async def one(source_id: uuid.UUID, user: CurrentUser, session: Session) -> OnShelf:
    """Whether a book is on your shelves, and those shared with you, as one
    had, ordered or wanted, and which edition."""
    seen = await _seen(session, user, books=False)
    rows = {
        row.shelf_id: row
        for row in await session.scalars(
            select(ShelfBook)
            .join(Source, Source.id == ShelfBook.source_id)
            .where(
                ShelfBook.source_id == source_id,
                ShelfBook.shelf_id.in_([s.id for s in seen.shelves]),
                visibility.sources_seen_by(user),
            )
        )
    }
    return OnShelf(
        source_id=source_id,
        shelves=[
            BookOnShelf(
                shelf_id=s.id,
                name=s.name,
                mine=s.mine,
                owner_name=s.owner_name,
                editable=s.editable,
                state=rows[s.id].state if s.id in rows else None,
                edition_id=rows[s.id].edition_id if s.id in rows else None,
            )
            for s in seen.shelves
        ],
    )


class BookIn(BaseModel):
    edition_id: uuid.UUID | None = None
    # A book you have, unless said: one you want takes no edition.
    state: State = "have"


@router.put(
    "/shelves/{shelf_id}/books/{source_id}", response_model=OnShelf, dependencies=[SameOrigin]
)
async def put(
    shelf_id: uuid.UUID, source_id: uuid.UUID, body: BookIn, user: CurrentUser, session: Session
) -> OnShelf:
    """Put a book on a shelf, as one had, ordered or wanted; or change which
    edition; or say an ordered one has arrived. From a book's page, so as
    asked: a second copy on another shelf, if that's where."""
    shelf = await _editable(session, user, shelf_id)
    source = await _seen_book(session, user, source_id)
    if body.state == "want":
        # Which edition is said when one's bought.
        body.edition_id = None
    if body.edition_id is not None:
        edition = await session.get(Edition, body.edition_id)
        if edition is None or edition.source_id != source.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "That edition isn't one of this book's."
            )
    row = await session.get(ShelfBook, (shelf.id, source.id))
    if row is None:
        await _room(session, shelf.owner_id)
        row = ShelfBook(shelf_id=shelf.id, source_id=source.id)
        session.add(row)
    row.edition_id = body.edition_id
    row.state = body.state
    await session.commit()
    return await one(source.id, user, session)


@router.post("/{source_id}", response_model=OnShelf, dependencies=[SameOrigin])
async def put_first(
    source_id: uuid.UUID, body: BookIn, user: CurrentUser, session: Session
) -> OnShelf:
    """A book onto your first shelf, made if you have none: a book's page,
    for someone with no shelf yet or only one."""
    shelf = await _first_shelf(session, user)
    return await put(shelf.id, source_id, body, user, session)


@router.delete("/shelves/{shelf_id}/books/{source_id}", status_code=204, dependencies=[SameOrigin])
async def remove(
    shelf_id: uuid.UUID, source_id: uuid.UUID, user: CurrentUser, session: Session
) -> Response:
    shelf = await _editable(session, user, shelf_id)
    await session.execute(
        delete(ShelfBook).where(ShelfBook.shelf_id == shelf.id, ShelfBook.source_id == source_id)
    )
    await session.commit()
    return Response(status_code=204)
