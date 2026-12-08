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
import uuid
from dataclasses import dataclass
from typing import Annotated, Literal

import httpx2
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import and_, exists, func, select

from openlarder import edition_covers, hardcover, isbndb, openlibrary, visibility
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


@router.get("/covers/{cover_id}-{size}.jpg", include_in_schema=False)
async def cover(cover_id: int, size: str, session: Session, transport: Transport) -> Response:
    known = await session.scalar(select(exists().where(Edition.open_library_cover_id == cover_id)))
    if size not in openlibrary.COVER_SIZES or not known:
        # Not cached either: the book may be imported a minute from now.
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No such cover.", headers={"Cache-Control": "no-store"}
        )
    try:
        image = await openlibrary.fetch_cover(cover_id, size, transport)
    except openlibrary.NotFound:
        # Open Library lost it; worth asking again another day, so not cached.
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No such cover.", headers={"Cache-Control": "no-store"}
        ) from None
    except openlibrary.Unavailable as exc:
        log.warning("cover %s-%s: %s", cover_id, size, exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Open Library didn't answer.",
            headers={"Cache-Control": "no-store"},
        ) from None
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": IMMUTABLE})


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


@router.get("/covers/hc/{edition_id}-{digest}.jpg", include_in_schema=False)
async def hardcover_cover(
    edition_id: uuid.UUID, digest: str, session: Session, hc: Hardcover
) -> Response:
    """A book's edition's cover from Hardcover, kept for good at the edge as
    Open Library's are: the address names the image (its digest), and a
    new image gets a new address. Only a book's: a family collection, which
    may be private, is never asked about."""
    url = await session.scalar(
        select(Edition.hardcover_cover_url)
        .join(Source, Source.id == Edition.source_id)
        .where(Edition.id == edition_id, Source.kind == "book")
    )
    if not url or hardcover.digest(url) != digest:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No such cover.", headers={"Cache-Control": "no-store"}
        )
    try:
        image, kind = await hardcover.fetch_cover(url, hc.transport)
    except hardcover.Unavailable as exc:
        log.warning("Hardcover cover %s: %s", edition_id, exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Hardcover didn't answer.",
            headers={"Cache-Control": "no-store"},
        ) from None
    return Response(image, media_type=kind, headers={"Cache-Control": IMMUTABLE})


@router.get("/covers/isbndb/{edition_id}-{digest}.jpg", include_in_schema=False)
async def isbndb_cover(
    edition_id: uuid.UUID, digest: str, session: Session, hc: Hardcover
) -> Response:
    """A book's edition's cover from ISBNdb, kept at the edge as
    Hardcover's are. Only a book's, and only while its record is kept: once
    it's forgotten (isbndb.forget) the address answers nothing new."""
    url = await session.scalar(
        select(IsbndbRecord.image_url)
        .join(Edition, Edition.id == IsbndbRecord.edition_id)
        .join(Source, Source.id == Edition.source_id)
        .where(IsbndbRecord.edition_id == edition_id, Source.kind == "book")
    )
    if not url or isbndb.digest(url) != digest:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No such cover.", headers={"Cache-Control": "no-store"}
        )
    try:
        image, kind = await isbndb.fetch_cover(url, hc.isbndb_transport)
    except isbndb.Unavailable as exc:
        log.warning("ISBNdb cover %s: %s", edition_id, exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "ISBNdb didn't answer.",
            headers={"Cache-Control": "no-store"},
        ) from None
    return Response(image, media_type=kind, headers={"Cache-Control": IMMUTABLE})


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
    ib_asked, ib_found = (
        await session.execute(
            select(func.count(), func.count().filter(IsbndbRecord.found))
            .select_from(IsbndbRecord)
            .join(Edition, Edition.id == IsbndbRecord.edition_id)
            .join(Source, Source.id == Edition.source_id)
            .where(isbn)
        )
    ).one()
    return CoverStatus(
        configured=configured,
        editions=editions,
        asked=asked,
        with_cover=with_cover,
        isbndb_configured=isbndb_configured,
        isbndb_asked=ib_asked,
        isbndb_found=ib_found,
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
