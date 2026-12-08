"""Books' details from ISBNdb (isbndb.com), a paid service, beside Open
Library's.

*Ray, 2026-12-08: "I want to use isbndb as a source but make sure that their
data wouldn't end up in the data dump... just the isbn"; Open Library's is
"a load of shit".* Measured that day on the 239 live books with an ISBN:
ISBNdb knew all 239, with a cover for each (69 of them books Hardcover has
no cover for, some placeholders: "Cover to be revealed"), and a cleaner
title for most of the 49 whose title differed from ours. For four it named
what looks like another book ("Rose's Heavenly Baking", "The Baking
Bible"), and a few subtitles run on from the title with nothing between.

**What its licence allows** (its terms, quoted by Ray that day): to use its
data to build and run our own site, to show it to the site's users, and to
store it "to the extent necessary to operate your Subscriber Products for
the duration of the subscription". So:

- its records are kept apart, in isbndb_records (models/isbndb.py), and
  nothing of them is copied into a book's own fields;
- they are in no data dump, and no answer to a program reading the public
  API: only the site's own pages are given them (shown_to_site, set by
  ratelimit.py). What tells a page from a program is a header a program
  can copy, as for the API's switch (switches.py);
- `python -m openlarder.isbndb --forget` deletes every record, for when
  the subscription ends; pages fall back to Hardcover and Open Library.
  Cloudflare may go on showing an ISBNdb cover it has kept until it drops
  it or is purged.

Without a key (OPENLARDER_ISBNDB_KEY) nothing is asked and nothing is
shown. A request asks about up to BATCH ISBNs at once.
"""

import argparse
import asyncio
import hashlib
import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass

import httpx2
from sqlalchemy import delete, update

from openlarder.models import Edition, IsbndbRecord, Suggestion

log = logging.getLogger(__name__)

API = "https://api2.isbndb.com/books"
# Where its images are; nothing else is fetched, whatever the API says.
IMAGES = "https://images.isbndb.com/"
USER_AGENT = "OpenLarder/0.1 (https://openlarder.com)"
TIMEOUT = 30.0
# ISBNs a request. Its bulk request takes up to 1,000 on the plans that
# have it; 100 keeps an answer small and a failure cheap.
BATCH = 100

# Whether this request is one of the site's own pages (or a search engine
# reading them), which may be shown ISBNdb's details; set by ratelimit.py.
# Off outside a request, so a dump or a script is never given them.
shown_to_site: ContextVar[bool] = ContextVar("isbndb_shown_to_site", default=False)


class Unavailable(RuntimeError):
    pass


@dataclass
class Record:
    title: str | None
    subtitle: str | None
    publisher: str | None
    published_year: int | None
    pages: int | None
    binding: str | None
    authors: list[str]
    image_url: str | None


def _text(value) -> str | None:
    value = " ".join(str(value).split()) if value is not None else ""
    return value or None


def record(book: dict) -> Record:
    """What's kept of one of its books. Its title_long is the title and
    subtitle with ": " between, where it has a subtitle; a subtitle run on
    with nothing between stays in the title."""
    full = _text(book.get("title_long")) or _text(book.get("title"))
    title, subtitle = full, None
    if full and ": " in full:
        title, subtitle = (part.strip() or None for part in full.split(": ", 1))
    year = re.match(r"\d{4}", str(book.get("date_published") or ""))
    pages = book.get("pages")
    image = _text(book.get("image"))
    return Record(
        title=title,
        subtitle=subtitle,
        publisher=_text(book.get("publisher")),
        published_year=int(year.group()) if year else None,
        pages=pages if isinstance(pages, int) and pages > 0 else None,
        binding=_text(book.get("binding")),
        authors=[a for a in (_text(x) for x in book.get("authors") or []) if a],
        image_url=image if image and image.startswith(IMAGES) else None,
    )


async def records_for(
    isbns: list[str], key: str, transport: httpx2.AsyncBaseTransport | None = None
) -> dict[str, Record | None]:
    """Each ISBN asked, with ISBNdb's record of it, or None where it has
    none."""
    found: dict[str, Record | None] = dict.fromkeys(isbns)
    async with httpx2.AsyncClient(
        transport=transport,
        headers={"User-Agent": USER_AGENT, "Authorization": key},
        timeout=TIMEOUT,
    ) as client:
        for start in range(0, len(isbns), BATCH):
            batch = isbns[start : start + BATCH]
            try:
                response = await client.post(API, data={"isbns": ",".join(batch)})
            except httpx2.HTTPError as exc:
                raise Unavailable(f"ISBNdb could not be reached: {exc!r}") from exc
            if response.status_code == 404:
                continue
            body = response.json() if response.status_code == 200 else {}
            if response.status_code != 200 or not isinstance(body.get("data"), list):
                raise Unavailable(f"ISBNdb answered {response.status_code}: {response.text[:300]}")
            for book in body["data"]:
                isbn13 = str(book.get("isbn13") or "")
                if isbn13 in found:
                    found[isbn13] = record(book)
    return found


def digest(url: str) -> str:
    """A cover's part of its address here: a new image is a new address, so
    the old one may be cached for good."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


async def fetch_cover(
    url: str, transport: httpx2.AsyncBaseTransport | None = None
) -> tuple[bytes, str]:
    """The image and its type."""
    if not url.startswith(IMAGES):
        raise Unavailable(f"not an ISBNdb image: {url}")
    async with httpx2.AsyncClient(
        transport=transport, headers={"User-Agent": USER_AGENT}, timeout=15.0
    ) as client:
        try:
            response = await client.get(url)
        except httpx2.HTTPError as exc:
            raise Unavailable(f"ISBNdb's images could not be reached: {exc!r}") from exc
    kind = response.headers.get("content-type", "").split(";")[0]
    if response.status_code != 200 or kind not in ("image/jpeg", "image/png", "image/webp"):
        raise Unavailable(f"ISBNdb's images answered {response.status_code} ({kind}) for {url}")
    return response.content, kind


async def forget(session) -> int:
    """Every record deleted (and with them the authors accepted from them),
    every suggestion of its titles and authors (decided or not, since they
    hold them), and every cover chosen as ISBNdb's back to the
    usual: for when the subscription ends. How many records went."""
    gone = (await session.execute(delete(IsbndbRecord))).rowcount
    await session.execute(
        delete(Suggestion).where(Suggestion.kind.in_(("isbndb_title", "isbndb_author")))
    )
    await session.execute(
        update(Edition).where(Edition.cover_choice == "isbndb").values(cover_choice=None)
    )
    await session.commit()
    return gone


async def _main() -> None:
    from openlarder.db import dispose_engine, session_factory

    parser = argparse.ArgumentParser(prog="python -m openlarder.isbndb")
    parser.add_argument(
        "--forget",
        action="store_true",
        help="Delete everything kept from ISBNdb, as its license asks when the subscription ends.",
    )
    args = parser.parse_args()
    if not args.forget:
        parser.print_help()
        return
    async with session_factory()() as session:
        print(f"Deleted {await forget(session)} records from ISBNdb.")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(_main())
