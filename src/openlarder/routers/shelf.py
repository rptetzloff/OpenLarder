"""Your shelf: the books you own (migrations 0062, 0063), and the ones you
want (0078). *SCOPING.md: "mark books you own, filter search to your
shelf".*

A book goes on your shelf from its page, with the edition you have if it
has several, so a recipe's page opens at your edition's page number.
Search's "Only my shelf" (routers/search.py, shelf=true) keeps to them.
Books only: a website or a show isn't something you own a copy of.

**A book you want** (*Ray, 2026-11-14*) is a second state of the same
shelf: a book is on it as one you have or as one you want, never both.
Search's "Only my shelf" leaves wanted books out, as does its count, and
a recipe's page doesn't call a wanted book "on your shelf". A wanted book
has no edition. *Claude's choices, 2026-11-15, where Ray wasn't asked:*
wanted books are shared with the same groups as the rest of the shelf,
since the shelf is shared whole, and a group's editors may take one off
or mark it had, as they change the rest.

Private, like the larder: it isn't in the edit history, the dumps or the
API's public reads. Shared the same way too (*Ray, 2026-11-11*): its owner
chooses which of their household groups see it; a group's view members see
it, its edit and admin members put books on it and take them off. Sharing
stays its owner's. Search with your shelf counts the shelves shared with
you. A book you can't see (a private one not shared with you) isn't shown
to you on anyone's shelf.

**Your shelf on a map** (*Ray, 2026-12-06: "put someone's cookbooks on a
map... so they can see all their cookbooks that have cuisine from a
country"*): each of the books you have, on each country of each cuisine
it's tagged with (tags.countries, migration 0087). A book's own tags, as
the sources list's cuisine is: its recipes' don't put it on the map.
Books you have, not ones you want (*Ray*). Your own shelf, not those shared
with you (*Claude's choice*: it's your cookbooks the map is of).
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from openlarder import daily, isbn, openlibrary, visibility
from openlarder.auth import CurrentUser, SameOrigin
from openlarder.books import AlreadyIndexed, add_book
from openlarder.countries import COUNTRIES
from openlarder.db import Session
from openlarder.models import (
    Edition,
    Group,
    GroupMember,
    ShelfBook,
    ShelfGroup,
    Source,
    SourceTag,
    Tag,
    TagKind,
    User,
)
from openlarder.routers.book_requests import ask_for_isbn
from openlarder.routers.sources import (
    BookSummary,
    Transport,
    _check_title,
    _mark_new,
    summaries,
)

router = APIRouter(prefix="/api/shelf", tags=["shelf"])
# More than any kitchen holds; a bound on what one person's rows can grow to.
MAX_BOOKS = 5000
# Group roles that change what's on a shelf shared with them.
EDITING_ROLES = ("edit", "admin")
# Books new to OpenLarder that a member's pasted ISBNs may add in a day,
# from Open Library (*Claude's choice*: a big shelf in a day or two, not a
# flood of books waiting for review). Moderators and admins aren't limited.
NEW_PER_DAY = 200
# Books checked in a list and sent at once (*Claude's choice*): more than
# five of the Sources list's pages of 100, and one request the server answers
# quickly; a shelf holds MAX_BOOKS whatever arrives.
MAX_CHOSEN = 500


class GroupRef(BaseModel):
    id: uuid.UUID
    name: str


State = Literal["have", "want"]


class OtherShelf(BaseModel):
    """A shelf shared with you, and whether a book is on it."""

    owner_id: uuid.UUID
    owner_name: str | None
    editable: bool
    # They have it.
    on_shelf: bool
    # They want it.
    wanted: bool = False
    edition_id: uuid.UUID | None = None


class OnShelf(BaseModel):
    source_id: uuid.UUID
    # You have it.
    on_shelf: bool
    # You want it: never with on_shelf.
    wanted: bool = False
    # The edition you have, if you've said.
    edition_id: uuid.UUID | None = None
    # The shelves shared with you.
    others: list[OtherShelf] = []


class ShelfEntry(BookSummary):
    edition_id: uuid.UUID | None
    # The edition owned, as its year and ISBN, when it's been said.
    edition_year: int | None = None
    edition_isbn13: str | None = None
    # Had, or wanted.
    state: State = "have"
    added_at: datetime


class SharedShelf(BaseModel):
    owner_id: uuid.UUID
    owner_name: str | None
    # Whether you may change what's on it.
    editable: bool
    # The groups of yours it's shared through.
    through: list[GroupRef]
    books: list[ShelfEntry]


class Shelf(BaseModel):
    books: list[ShelfEntry]
    # The groups your shelf is shared with, and your groups to choose from.
    shared_with: list[GroupRef] = []
    groups: list[GroupRef] = []
    # Other people's shelves, shared with you.
    shared: list[SharedShelf] = []


class ShelfIn(BaseModel):
    edition_id: uuid.UUID | None = None
    # A book you have, unless said: one you want takes no edition.
    state: State = "have"


def _sharers(user: User):
    """Whose shelves are shared with a group this person is in."""
    return (
        select(ShelfGroup.user_id)
        .join(GroupMember, GroupMember.group_id == ShelfGroup.group_id)
        .where(GroupMember.user_id == user.id)
    )


def shelf_source_ids(user: User):
    """The books someone has, on their shelf and the shelves shared with
    them, that they can see. Not the ones wanted: search with your shelf
    is for what's in the kitchen (*Ray, 2026-11-14*)."""
    return (
        select(ShelfBook.source_id)
        .join(Source, Source.id == ShelfBook.source_id)
        .where(
            or_(ShelfBook.user_id == user.id, ShelfBook.user_id.in_(_sharers(user))),
            ShelfBook.state == "have",
            visibility.sources_seen_by(user),
        )
        .distinct()
    )


async def _others(session, user: User) -> dict[uuid.UUID, SharedShelf]:
    """The shelves shared with this person, by owner, without their books."""
    rows = await session.execute(
        select(ShelfGroup.user_id, User.display_name, Group.id, Group.name, GroupMember.role)
        .join(GroupMember, GroupMember.group_id == ShelfGroup.group_id)
        .join(Group, Group.id == ShelfGroup.group_id)
        .join(User, User.id == ShelfGroup.user_id)
        .where(GroupMember.user_id == user.id, ShelfGroup.user_id != user.id)
        .order_by(func.lower(User.display_name), ShelfGroup.user_id, func.lower(Group.name))
    )
    found: dict[uuid.UUID, SharedShelf] = {}
    for owner_id, owner_name, group_id, group_name, role in rows:
        shelf = found.setdefault(
            owner_id,
            SharedShelf(
                owner_id=owner_id, owner_name=owner_name, editable=False, through=[], books=[]
            ),
        )
        shelf.through.append(GroupRef(id=group_id, name=group_name))
        shelf.editable = shelf.editable or role in EDITING_ROLES
    return found


async def _books(
    session, viewer: User, owners: list[uuid.UUID]
) -> dict[uuid.UUID, list[ShelfEntry]]:
    """Each owner's shelf, as cards, of the books the viewer can see."""
    rows = (
        await session.execute(
            select(Source, ShelfBook, Edition)
            .join(ShelfBook, ShelfBook.source_id == Source.id)
            .outerjoin(Edition, Edition.id == ShelfBook.edition_id)
            .where(ShelfBook.user_id.in_(owners), visibility.sources_seen_by(viewer))
            .order_by(func.lower(Source.title), Source.id)
        )
    ).all()
    distinct = list({s.id: s for s, _, _ in rows}.values())
    cards = {c.id: c for c in await summaries(session, distinct)}
    found: dict[uuid.UUID, list[ShelfEntry]] = {}
    for source, shelved, edition in rows:
        found.setdefault(shelved.user_id, []).append(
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


@router.get("", response_model=Shelf)
async def mine(user: CurrentUser, session: Session) -> Shelf:
    """Your shelf, then those shared with you."""
    others = await _others(session, user)
    books = await _books(session, user, [user.id, *others])
    for owner_id, shelf in others.items():
        shelf.books = books.get(owner_id, [])
    my_groups = (
        await session.execute(
            select(Group.id, Group.name, ShelfGroup.user_id)
            .join(GroupMember, GroupMember.group_id == Group.id)
            .outerjoin(
                ShelfGroup, (ShelfGroup.group_id == Group.id) & (ShelfGroup.user_id == user.id)
            )
            .where(GroupMember.user_id == user.id)
            .order_by(func.lower(Group.name))
        )
    ).all()
    return Shelf(
        books=books.get(user.id, []),
        shared_with=[GroupRef(id=i, name=n) for i, n, shared in my_groups if shared],
        groups=[GroupRef(id=i, name=n) for i, n, _ in my_groups],
        shared=list(others.values()),
    )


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
async def on_a_map(user: CurrentUser, session: Session) -> ShelfMap:
    """The books you have, by the countries of their cuisines."""
    sources = list(
        await session.scalars(
            select(Source)
            .join(ShelfBook, ShelfBook.source_id == Source.id)
            .where(
                ShelfBook.user_id == user.id,
                ShelfBook.state == "have",
                visibility.sources_seen_by(user),
            )
            .order_by(func.lower(Source.title), Source.id)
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


class ByIsbn(BaseModel):
    isbn: str = Field(max_length=40)
    # The whole batch's (*Ray, 2026-12-06: one choice per batch*).
    state: State = "have"


Outcome = Literal["added", "already", "new", "waiting", "not_found"]


class ShelvedByIsbn(BaseModel):
    isbn13: str
    # added: it's here, and now on your shelf; already: it was; new: it
    # wasn't here, and is now, from Open Library, waiting for review if
    # you're not a moderator, and asked to be indexed; waiting: someone
    # else added it and it's waiting for review; not_found: Open Library
    # doesn't know it.
    outcome: Outcome
    source_id: uuid.UUID | None = None
    title: str | None = None
    # Had already, when a batch wanted it: not moved back to wanted.
    had: bool = False


async def _put(session, user: User, source: Source, edition_id, state: State) -> bool:
    """On the shelf as asked, unless it was already; False then. A book
    had isn't made wanted again (*Claude's choice*: a want list pasted
    after the shelf shouldn't undo it); a wanted one is had now."""
    row = await session.get(ShelfBook, (user.id, source.id))
    if row is not None and (row.state == state or row.state == "have"):
        return False
    if row is None:
        count = await session.scalar(
            select(func.count()).select_from(ShelfBook).where(ShelfBook.user_id == user.id)
        )
        if count >= MAX_BOOKS:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"A shelf holds at most {MAX_BOOKS:,} books."
            )
        row = ShelfBook(user_id=user.id, source_id=source.id)
        session.add(row)
    row.state = state
    row.edition_id = edition_id if state == "have" else None
    return True


@router.post("/isbn", response_model=ShelvedByIsbn, dependencies=[SameOrigin])
async def by_isbn(
    body: ByIsbn, user: CurrentUser, session: Session, transport: Transport
) -> ShelvedByIsbn:
    """One ISBN of a batch pasted on Your shelf (*Ray, 2026-12-06: "bulk add
    books to shelf or want list"*); the page sends them one at a time, so
    Open Library is asked at a person's pace and each is answered as it's
    done. A book here goes on the shelf at the edition the ISBN names. One
    that isn't is added from Open Library, as a contributor's would be (a
    member's waits for review, *Ray*), and asked to be indexed. Without the
    contributor agreement (*Ray, 2026-12-06: an exception, since nothing in
    it is their own writing*)."""
    try:
        isbn13 = isbn.normalise(body.isbn)
    except isbn.InvalidIsbn as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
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
        try:
            found = await openlibrary.find_by_isbn(isbn13, transport)
        except openlibrary.NotFound:
            return ShelvedByIsbn(isbn13=isbn13, outcome="not_found")
        except openlibrary.Unavailable:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, "Open Library didn't answer. Try again in a minute."
            ) from None
        try:
            source_id = await add_book(session, found)
        except AlreadyIndexed as exc:
            # The same edition, known by Open Library's edition ID.
            source_id = exc.source_id
        else:
            await _mark_new(session, user, source_id)
            await _check_title(session, source_id)
            source = await session.get_one(Source, source_id)
            await ask_for_isbn(
                session,
                isbn13,
                found.title,
                ", ".join(a.name for a in found.authors) or None,
                user,
                source_id=source_id if source.review == "published" else None,
            )
            edition_id = await session.scalar(select(Edition.id).where(Edition.isbn13 == isbn13))
            await _put(session, user, source, edition_id, body.state)
            await session.commit()
            return ShelvedByIsbn(
                isbn13=isbn13, outcome="new", source_id=source_id, title=source.title
            )
        edition = await session.scalar(
            select(Edition).where(Edition.source_id == source_id).limit(1)
        )
    source = await session.get_one(Source, edition.source_id)
    if not await visibility.can_see(session, user, source):
        return ShelvedByIsbn(isbn13=isbn13, outcome="waiting")
    if source.kind != "book":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That isn't a book.")
    before = await session.get(ShelfBook, (user.id, source.id))
    was = before.state if before else None
    put = await _put(session, user, source, edition.id, body.state)
    await session.commit()
    return ShelvedByIsbn(
        isbn13=isbn13,
        outcome="added" if put else "already",
        source_id=source.id,
        title=source.title,
        had=was == "have" and body.state == "want",
    )


class Chosen(BaseModel):
    # Checked in the Sources list or search's results, as many as a page
    # shows and more after "Show more".
    sources: list[uuid.UUID] = Field(min_length=1, max_length=MAX_CHOSEN)
    state: State = "have"


class ChosenOut(BaseModel):
    # Put on, as asked; there already (a book had, for a want list, stays
    # had); and not books, or not ones you can see, which nothing is done to.
    added: int
    already: int
    skipped: int


@router.post("/chosen", response_model=ChosenOut, dependencies=[SameOrigin])
async def chosen(body: Chosen, user: CurrentUser, session: Session) -> ChosenOut:
    """Books checked in a list, onto your shelf or your want list at once
    (*Ray, 2026-12-06*: books checked in lists, and one choice of have or
    want a batch). With no edition said, as from a book's page."""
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
        added += await _put(session, user, source, None, body.state)
    await session.commit()
    return ChosenOut(added=added, already=len(books) - added, skipped=len(wanted) - len(books))


class SharingIn(BaseModel):
    groups: list[uuid.UUID] = Field(default=[], max_length=50)


# Before /{source_id}, which would otherwise take "groups" for a book.
@router.put("/groups", response_model=Shelf, dependencies=[SameOrigin])
async def share(body: SharingIn, user: CurrentUser, session: Session) -> Shelf:
    """Choose which of your groups see your shelf; joining a group shares
    nothing by itself."""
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
        delete(ShelfGroup).where(ShelfGroup.user_id == user.id, ShelfGroup.group_id.not_in(chosen))
    )
    held = set(
        await session.scalars(select(ShelfGroup.group_id).where(ShelfGroup.user_id == user.id))
    )
    for group_id in chosen - held:
        session.add(ShelfGroup(user_id=user.id, group_id=group_id))
    await session.commit()
    return await mine(user, session)


async def _seen_book(session, user: User, source_id: uuid.UUID) -> Source:
    source = await session.scalar(
        select(Source).where(Source.id == source_id, visibility.sources_seen_by(user))
    )
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such book.")
    if source.kind != "book":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only books go on a shelf.")
    return source


async def _whose(session, user: User, owner: uuid.UUID | None) -> uuid.UUID:
    """The shelf to change: yours, or one shared with you that you may
    change. 404 for one you can't see, 403 for one you can only see."""
    if owner is None or owner == user.id:
        return user.id
    shelf = (await _others(session, user)).get(owner)
    if shelf is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such shelf.")
    if not shelf.editable:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "You can see this shelf, but not change what's on it."
        )
    return owner


@router.get("/{source_id}", response_model=OnShelf)
async def one(source_id: uuid.UUID, user: CurrentUser, session: Session) -> OnShelf:
    """Whether a book is on your shelf, as one you have or one you want,
    and on those shared with you, and which edition."""
    others = await _others(session, user)
    rows = {
        row.user_id: row
        for row in await session.scalars(
            select(ShelfBook)
            .join(Source, Source.id == ShelfBook.source_id)
            .where(
                ShelfBook.source_id == source_id,
                ShelfBook.user_id.in_([user.id, *others]),
                visibility.sources_seen_by(user),
            )
        )
    }
    own = rows.get(user.id)

    def state_of(owner_id: uuid.UUID) -> str | None:
        return rows[owner_id].state if owner_id in rows else None

    return OnShelf(
        source_id=source_id,
        on_shelf=own is not None and own.state == "have",
        wanted=own is not None and own.state == "want",
        edition_id=own.edition_id if own else None,
        others=[
            OtherShelf(
                owner_id=o.owner_id,
                owner_name=o.owner_name,
                editable=o.editable,
                on_shelf=state_of(o.owner_id) == "have",
                wanted=state_of(o.owner_id) == "want",
                edition_id=rows[o.owner_id].edition_id if o.owner_id in rows else None,
            )
            for o in others.values()
        ],
    )


@router.put("/{source_id}", response_model=OnShelf, dependencies=[SameOrigin])
async def put(
    source_id: uuid.UUID,
    body: ShelfIn,
    user: CurrentUser,
    session: Session,
    # Someone else's shelf, shared with you to change.
    owner: uuid.UUID | None = None,
) -> OnShelf:
    """Put a book on a shelf, as one had or one wanted; or change which
    edition is owned; or say a wanted one is had now, or the other way."""
    owner_id = await _whose(session, user, owner)
    source = await _seen_book(session, user, source_id)
    if body.state == "want":
        # Which edition is said when it's owned.
        body.edition_id = None
    if body.edition_id is not None:
        edition = await session.get(Edition, body.edition_id)
        if edition is None or edition.source_id != source.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "That edition isn't one of this book's."
            )
    row = await session.get(ShelfBook, (owner_id, source.id))
    if row is None:
        held = await session.scalar(
            select(func.count()).select_from(ShelfBook).where(ShelfBook.user_id == owner_id)
        )
        if held >= MAX_BOOKS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"A shelf holds at most {MAX_BOOKS:,} books.",
            )
        row = ShelfBook(user_id=owner_id, source_id=source.id)
        session.add(row)
    row.edition_id = body.edition_id
    row.state = body.state
    await session.commit()
    return await one(source.id, user, session)


@router.delete("/{source_id}", status_code=204, dependencies=[SameOrigin])
async def remove(
    source_id: uuid.UUID,
    user: CurrentUser,
    session: Session,
    owner: uuid.UUID | None = None,
) -> Response:
    owner_id = await _whose(session, user, owner)
    await session.execute(
        delete(ShelfBook).where(ShelfBook.user_id == owner_id, ShelfBook.source_id == source_id)
    )
    await session.commit()
    return Response(status_code=204)
