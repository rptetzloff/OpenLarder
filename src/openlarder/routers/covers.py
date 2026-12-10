"""Book covers, served from OpenLarder's own address and cached by Cloudflare.

Each cover is fetched from Open Library on a cache miss and sent back with a
year-long immutable cache header: an Open Library cover ID names one image
for good. Cloudflare caches .jpg paths by default, so after the first
visitor a cover comes from Cloudflare's edge and nobody's browser contacts
the Internet Archive. Cloudflare's cache is not permanent, so a cover it
has dropped is fetched again; storing covers ourselves (editions.cover_key)
is for when there is storage for other reasons too. *Ray, 2026-11-07.*

Only covers of editions in the catalog are served, so this cannot be used
to relay arbitrary Open Library images.
"""

import logging
import random
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal

import httpx2
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import and_, exists, func, select

from openlarder import cover_colors, edition_covers, hardcover, isbndb, openlibrary, visibility
from openlarder.auth import AdminUser, ModeratorUser, SameOrigin
from openlarder.config import Settings, get_settings
from openlarder.db import Session
from openlarder.models import Edition, IsbndbRecord, Source

log = logging.getLogger(__name__)
router = APIRouter(tags=["covers"])

IMMUTABLE = "public, max-age=31536000, immutable"


def covers_transport() -> httpx2.AsyncBaseTransport | None:
    """None means the real Open Library; tests replace this with a fake."""
    return None


Transport = Annotated[httpx2.AsyncBaseTransport | None, Depends(covers_transport)]


def _gone() -> HTTPException:
    # Not cached either: the book may be imported a minute from now, and a
    # cover lost there may be back another day.
    return HTTPException(
        status.HTTP_404_NOT_FOUND, "No such cover.", headers={"Cache-Control": "no-store"}
    )


def _unanswered(who: str) -> HTTPException:
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY, f"{who} didn't answer.", headers={"Cache-Control": "no-store"}
    )


async def _open_library(session, cover_id: int, size: str, transport) -> tuple[bytes, str]:
    known = await session.scalar(select(exists().where(Edition.open_library_cover_id == cover_id)))
    if size not in openlibrary.COVER_SIZES or not known:
        raise _gone()
    try:
        return await openlibrary.fetch_cover(cover_id, size, transport), "image/jpeg"
    except openlibrary.NotFound:
        raise _gone() from None
    except openlibrary.Unavailable as exc:
        log.warning("cover %s-%s: %s", cover_id, size, exc)
        raise _unanswered("Open Library") from None


async def _served(session, path: str, image: bytes, kind: str) -> Response:
    """The image, its color kept first if it isn't yet (cover_colors.py)."""
    if path not in await cover_colors.of(session, [path]):
        await cover_colors.remember(session, path, image)
    return Response(image, media_type=kind, headers={"Cache-Control": IMMUTABLE})


@router.get("/covers/{cover_id}-{size}.jpg", include_in_schema=False)
async def cover(cover_id: int, size: str, session: Session, transport: Transport) -> Response:
    image, kind = await _open_library(session, cover_id, size, transport)
    return await _served(session, openlibrary.cover_url(cover_id, size), image, kind)


# Hardcover's covers (hardcover.py, edition_covers.py).


def hardcover_transport() -> httpx2.AsyncBaseTransport | None:
    """None means the real Hardcover; tests replace this with a fake."""
    return None


def isbndb_transport() -> httpx2.AsyncBaseTransport | None:
    """None means the real ISBNdb; tests replace this with a fake."""
    return None


@dataclass
class HardcoverAccess:
    """Hardcover, and ISBNdb beside it (isbndb.py): both are asked when a
    book is added."""

    # None: not set up, and nothing is asked.
    token: str | None
    transport: httpx2.AsyncBaseTransport | None
    isbndb_key: str | None = None
    isbndb_transport: httpx2.AsyncBaseTransport | None = None


def hardcover_access(
    settings: Annotated[Settings, Depends(get_settings)],
    transport: Annotated[httpx2.AsyncBaseTransport | None, Depends(hardcover_transport)],
    ib_transport: Annotated[httpx2.AsyncBaseTransport | None, Depends(isbndb_transport)],
) -> HardcoverAccess:
    return HardcoverAccess(settings.hardcover_token, transport, settings.isbndb_key, ib_transport)


Hardcover = Annotated[HardcoverAccess, Depends(hardcover_access)]


async def _hardcover(session, edition_id: uuid.UUID, digest: str, hc: "HardcoverAccess"):
    url = await session.scalar(
        select(Edition.hardcover_cover_url)
        .join(Source, Source.id == Edition.source_id)
        .where(Edition.id == edition_id, Source.kind == "book")
    )
    if not url or hardcover.digest(url) != digest:
        raise _gone()
    try:
        return await hardcover.fetch_cover(url, hc.transport)
    except hardcover.Unavailable as exc:
        log.warning("Hardcover cover %s: %s", edition_id, exc)
        raise _unanswered("Hardcover") from None


async def _isbndb(session, edition_id: uuid.UUID, digest: str, hc: "HardcoverAccess"):
    url = await session.scalar(
        select(IsbndbRecord.image_url)
        .join(Edition, Edition.id == IsbndbRecord.edition_id)
        .join(Source, Source.id == Edition.source_id)
        .where(IsbndbRecord.edition_id == edition_id, Source.kind == "book")
    )
    if not url or isbndb.digest(url) != digest:
        raise _gone()
    try:
        return await isbndb.fetch_cover(url, hc.isbndb_transport)
    except isbndb.Unavailable as exc:
        log.warning("ISBNdb cover %s: %s", edition_id, exc)
        raise _unanswered("ISBNdb") from None


@router.get("/covers/hc/{edition_id}-{digest}.jpg", include_in_schema=False)
async def hardcover_cover(
    edition_id: uuid.UUID, digest: str, session: Session, hc: Hardcover
) -> Response:
    """A book's edition's cover from Hardcover, kept for good at the edge as
    Open Library's are: the address names the image (its digest), and a
    new image gets a new address. Only a book's: a family collection, which
    may be private, is never asked about."""
    image, kind = await _hardcover(session, edition_id, digest, hc)
    return await _served(session, f"/covers/hc/{edition_id}-{digest}.jpg", image, kind)


@router.get("/covers/isbndb/{edition_id}-{digest}.jpg", include_in_schema=False)
async def isbndb_cover(
    edition_id: uuid.UUID, digest: str, session: Session, hc: Hardcover
) -> Response:
    """A book's edition's cover from ISBNdb, kept at the edge as
    Hardcover's are. Only a book's, and only while its record is kept: once
    it's forgotten (isbndb.forget) the address answers nothing new."""
    image, kind = await _isbndb(session, edition_id, digest, hc)
    return await _served(session, f"/covers/isbndb/{edition_id}-{digest}.jpg", image, kind)


# A served cover's address, back into what serves it.
_PATHS = (
    (re.compile(r"/covers/(\d+)-([SML])\.jpg"), "open_library"),
    (re.compile(r"/covers/hc/([0-9a-f-]{36})-(\w+)\.jpg"), "hardcover"),
    (re.compile(r"/covers/isbndb/([0-9a-f-]{36})-(\w+)\.jpg"), "isbndb"),
)


async def _image_at(session, path: str, transport, hc: "HardcoverAccess") -> tuple[bytes, str]:
    for pattern, kind in _PATHS:
        if found := pattern.fullmatch(path):
            first, second = found.groups()
            if kind == "open_library":
                return await _open_library(session, int(first), second, transport)
            fetch = _hardcover if kind == "hardcover" else _isbndb
            return await fetch(session, uuid.UUID(first), second, hc)
    raise _gone()


class CoverStatus(BaseModel):
    # Whether a token is set; without one Hardcover isn't asked.
    configured: bool
    # Books' editions with an ISBN, those asked, and those Hardcover has a
    # cover for.
    editions: int
    asked: int
    with_cover: int
    # The same for ISBNdb (isbndb.py): a key set, editions asked, and those
    # it has a record of.
    isbndb_configured: bool = False
    isbndb_asked: int = 0
    isbndb_found: int = 0
    # Editions it was asked about in the last 24 hours, and when it was
    # last asked about any: null before the first. Editions and not calls:
    # no count of calls is kept, and one call can ask about many.
    isbndb_day: int = 0
    isbndb_last: datetime | None = None
    # The covers editions show, and those whose color has been taken
    # (cover_colors.py).
    covers_shown: int = 0
    colors_taken: int = 0


async def _shown_covers(session) -> list[str]:
    """The address of each cover an edition shows, newest editions first:
    the newest with a cover is the one a book's spine and list show."""
    rows = await session.execute(
        select(*edition_covers.COLUMNS).order_by(Edition.published_year.desc().nulls_last())
    )
    paths = (edition_covers.url(*row) for row in rows.all())
    return list(dict.fromkeys(p for p in paths if p))


async def _status(session, configured: bool, isbndb_configured: bool = False) -> CoverStatus:
    isbn = and_(Edition.isbn13.is_not(None), Source.kind == "book")
    editions, asked, with_cover = (
        await session.execute(
            select(
                func.count(),
                func.count(Edition.hardcover_checked_at),
                func.count(Edition.hardcover_cover_url),
            )
            .select_from(Edition)
            .join(Source, Source.id == Edition.source_id)
            .where(isbn)
        )
    ).one()
    ib_asked, ib_found, ib_day, ib_last = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(IsbndbRecord.found),
                func.count().filter(IsbndbRecord.checked_at > func.now() - timedelta(hours=24)),
                func.max(IsbndbRecord.checked_at),
            )
            .select_from(IsbndbRecord)
            .join(Edition, Edition.id == IsbndbRecord.edition_id)
            .join(Source, Source.id == Edition.source_id)
            .where(isbn)
        )
    ).one()
    shown = await _shown_covers(session)
    taken = await cover_colors.of(session, shown)
    return CoverStatus(
        covers_shown=len(shown),
        colors_taken=len(taken),
        configured=configured,
        editions=editions,
        asked=asked,
        with_cover=with_cover,
        isbndb_configured=isbndb_configured,
        isbndb_asked=ib_asked,
        isbndb_found=ib_found,
        isbndb_day=ib_day,
        isbndb_last=ib_last,
    )


@router.get("/api/covers", response_model=CoverStatus)
async def cover_status(admin: AdminUser, session: Session, hc: Hardcover) -> CoverStatus:
    return await _status(session, bool(hc.token), bool(hc.isbndb_key))


# Editions asked a press: five of Hardcover's requests, of 5,000 a day.
ASK_AT_ONCE = 500


@router.post("/api/covers/hardcover", response_model=CoverStatus, dependencies=[SameOrigin])
async def ask_hardcover(admin: AdminUser, session: Session, hc: Hardcover) -> CoverStatus:
    """Ask Hardcover about the editions never asked, then those asked
    longest ago, 500 a press: for the catalog as it was before covers came
    from Hardcover, and to look again for ones it lacked."""
    if not hc.token:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Hardcover isn't set up: OPENLARDER_HARDCOVER_TOKEN."
        )
    due = await edition_covers.due(session, ASK_AT_ONCE)
    if due and not await edition_covers.ask_hardcover(session, due, hc.token, hc.transport):
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Hardcover didn't answer. Try again later."
        )
    await session.commit()
    return await _status(session, True, bool(hc.isbndb_key))


@router.post("/api/covers/isbndb", response_model=CoverStatus, dependencies=[SameOrigin])
async def ask_isbndb(admin: AdminUser, session: Session, hc: Hardcover) -> CoverStatus:
    """Ask ISBNdb about the editions never asked, then those asked longest
    ago, 500 a press: for the books here before it was asked."""
    if not hc.isbndb_key:
        raise HTTPException(status.HTTP_409_CONFLICT, "ISBNdb isn't set up: OPENLARDER_ISBNDB_KEY.")
    due = await edition_covers.due_isbndb(session, ASK_AT_ONCE)
    if due and not await edition_covers.ask_isbndb(
        session, due, hc.isbndb_key, hc.isbndb_transport
    ):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "ISBNdb didn't answer. Try again later.")
    await session.commit()
    return await _status(session, bool(hc.token), True)


# Covers whose color is taken a press: each is one fetch from wherever the
# cover comes from (Open Library's take 1.3-1.7 s), and the press must
# answer inside Cloudflare's 100 s.
COLORS_AT_ONCE = 30


@router.post("/api/covers/colors", response_model=CoverStatus, dependencies=[SameOrigin])
async def take_colors(
    admin: AdminUser, session: Session, transport: Transport, hc: Hardcover
) -> CoverStatus:
    """Take the color of covers that haven't had theirs taken, 30 a press:
    for the covers Cloudflare already held when colors began, which this
    site is never asked for and so never sees (cover_colors.py)."""
    shown = await _shown_covers(session)
    known = await cover_colors.of(session, shown)
    # Thirty of them at random, not the first thirty: a cover that's gone
    # stays untaken, and thirty of those first would stop every press.
    untaken = [p for p in shown if p not in known]
    for path in random.sample(untaken, min(len(untaken), COLORS_AT_ONCE)):
        try:
            image, _ = await _image_at(session, path, transport, hc)
        except HTTPException as exc:
            # Gone or unanswered: the next press tries it again.
            log.info("cover color %s: %s", path, exc.detail)
            continue
        await cover_colors.remember(session, path, image)
    return await _status(session, bool(hc.token), bool(hc.isbndb_key))


class CoverChoice(BaseModel):
    # None for the usual: ISBNdb's, else Hardcover's, else Open Library's.
    choice: Literal["isbndb", "open_library", "hardcover", "none"] | None


@router.put(
    "/api/editions/{edition_id}/cover",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[SameOrigin],
)
async def choose_cover(
    edition_id: uuid.UUID, body: CoverChoice, moderator: ModeratorUser, session: Session
) -> None:
    """A moderator's choice of an edition's cover, where the usual is wrong."""
    edition = await session.get(Edition, edition_id)
    source = await session.get(Source, edition.source_id) if edition else None
    if (
        source is None
        or source.kind != "book"
        or not await visibility.can_see(session, moderator, source)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such edition.")
    edition.cover_choice = body.choice
    await session.commit()


@router.post(
    "/api/sources/{source_id}/covers/hardcover",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[SameOrigin],
)
async def ask_again(
    source_id: uuid.UUID, moderator: ModeratorUser, session: Session, hc: Hardcover
) -> None:
    """Ask Hardcover again about one book's editions: one added to it since."""
    source = await session.get(Source, source_id)
    if (
        source is None
        or source.kind != "book"
        or not await visibility.can_see(session, moderator, source)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such book.")
    if not hc.token:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Hardcover isn't set up: OPENLARDER_HARDCOVER_TOKEN."
        )
    editions = list(await session.scalars(select(Edition).where(Edition.source_id == source_id)))
    if not await edition_covers.ask_hardcover(session, editions, hc.token, hc.transport):
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Hardcover didn't answer. Try again later."
        )
    # ISBNdb too, where it's set up; its failing doesn't undo Hardcover's.
    await edition_covers.ask_isbndb(session, editions, hc.isbndb_key, hc.isbndb_transport)
    await session.commit()
