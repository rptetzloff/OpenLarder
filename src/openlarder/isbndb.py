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
  ~~nothing of them is copied into a book's own fields, but for one thing
  a moderator decides: an ISBN it lists, accepted as an edition of ours
  (isbndb_editions.py; *Ray, 2026-12-08: "only the ISBN"*)~~. A cuisine or
  diet its subjects suggest (isbndb_subjects.py) is one of our own tags,
  and a moderator accepting it copies nothing of ISBNdb's;
- they are in no data dump, and no answer to a program reading the public
  API: only the site's own pages are given them (shown_to_site, set by
  ratelimit.py). What tells a page from a program is a header a program
  can copy, as for the API's switch (switches.py);
- `python -m openlarder.isbndb --forget` deletes every record, for when
  the subscription ends; pages fall back to Hardcover and Open Library.
  Cloudflare may go on showing an ISBNdb cover it has kept until it drops
  it or is purged.

**Reversed in part, 2026-12-13.** *Ray: "I'd actually prefer isbndb check
first over open library. As I've said before, open library sucks"; and,
asked where a book's own title should then come from, since ISBNdb's
couldn't be copied there: "planning on data dump and API being
disabled".* A book added by its ISBN is now made from ISBNdb's record when
it has one: its title, subtitle, authors, publisher and year are copied
into the book's own fields (books.add_from_isbndb), and the book is marked
(``sources.from_isbndb``, migration 0102). Open Library is asked only for
an ISBN ISBNdb doesn't know. And an ISBN it lists with an edition already
here joins that book as another edition, with the ISBN alone (*Ray, the
same day: "Join it"*; books.same_by_isbndb). What still holds, and what
doesn't:

- such a book, and its recipes, are in no data dump (dumps.py reads the
  mark), whether or not dumps are switched on;
- **the API is not kept from them**: with the API switched on, a program
  is given these books' titles and authors as any other book's. It is
  switched off as this is written (switches.py); the mark is there for a
  rule to read if it's opened again;
- **`--forget` does not undo it**: the copied details are the book's own
  and stay. It says how many such books there are (`copied`);
- everything else of the record (cover, synopsis, pages, binding,
  language, other ISBNs, subjects) is kept apart and shown only to the
  site's pages, as before.

**What's shown of it** on a book's page: its cover, title, subtitle,
publisher and year (isbndb_titles.py), authors a moderator accepted
(isbndb_authors.py), and its synopsis, page count, binding and, for a
book not in English, its language. *Ray, 2026-12-08: the synopsis "Show
it, pages only"*: the publisher's description, written to sell the book,
not text from inside it (SCOPING.md's content rules).

Without a key (OPENLARDER_ISBNDB_KEY) nothing is asked and nothing is
shown. A request asks about up to BATCH ISBNs at once.
"""

import argparse
import asyncio
import hashlib
import html
import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass, field

import httpx2
from sqlalchemy import delete, func, select, update

from openlarder import cover_colors, isbn
from openlarder.models import Edition, IsbndbRecord, Source, Suggestion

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
    # The publisher's description, as plain paragraphs (synopsis), and the
    # language's code as ISBNdb gives it ("eng").
    synopsis: str | None = None
    language: str | None = None
    # The other printed editions' ISBN-13s it lists (print_isbns).
    other_isbns: list[str] = field(default_factory=list)
    # The subjects it files the book under ("Cooking, Thai", "Gluten-free
    # diet"), each once (isbndb_subjects.py).
    subjects: list[str] = field(default_factory=list)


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
        synopsis=synopsis(book.get("synopsis")),
        language=_text(book.get("language")),
        other_isbns=print_isbns(book.get("other_isbns"), book.get("isbn13")),
        subjects=subjects(book.get("subjects")),
    )


def subjects(given) -> list[str]:
    """Its subjects as text, each once whatever its capitals."""
    out: dict[str, str] = {}
    for s in given if isinstance(given, list) else []:
        if (t := _text(s)) and t.casefold() not in out:
            out[t.casefold()] = t
    return list(out.values())


# Bindings that aren't print: an edition here is what a recipe's page
# number is of, and these have no fixed pages. *Ray, 2026-12-08, asked
# when 174 of the 205 other ISBNs on the live books were eBooks: "Print
# only".*
NOT_PRINT = ("ebook", "kindle", "audio", "cd", "mp3", "digital", "online")


def print_isbns(others, own: str | None = None) -> list[str]:
    """The ISBN-13s of the other editions ISBNdb lists that are printed,
    once each, in its order; not its own, nor one that isn't an ISBN. One
    with no binding said is counted as printed: 4 of the 31 live."""
    out: list[str] = []
    for other in others if isinstance(others, list) else []:
        if not isinstance(other, dict):
            continue
        binding = str(other.get("binding") or "").lower()
        if any(word in binding for word in NOT_PRINT):
            continue
        try:
            found = isbn.normalise(str(other.get("isbn") or ""))
        except isbn.InvalidIsbn:
            continue
        if found != own and found not in out:
            out.append(found)
    return out


# A language's name for its code, as ISBNdb gives either kind ("eng",
# "fre", "fr"). All 239 live books said "eng" on 2026-12-08, so the
# rest are as the codes' standard has them, not as seen.
LANGUAGES = {
    "French": ("fre", "fra", "fr"),
    "German": ("ger", "deu", "de"),
    "Spanish": ("spa", "es"),
    "Italian": ("ita", "it"),
    "Portuguese": ("por", "pt"),
    "Dutch": ("dut", "nld", "nl"),
    "Swedish": ("swe", "sv"),
    "Danish": ("dan", "da"),
    "Norwegian": ("nor", "nob", "nno", "no", "nb", "nn"),
    "Finnish": ("fin", "fi"),
    "Polish": ("pol", "pl"),
    "Czech": ("cze", "ces", "cs"),
    "Hungarian": ("hun", "hu"),
    "Greek": ("gre", "ell", "el"),
    "Turkish": ("tur", "tr"),
    "Russian": ("rus", "ru"),
    "Hebrew": ("heb", "he"),
    "Arabic": ("ara", "ar"),
    "Japanese": ("jpn", "ja"),
    "Chinese": ("chi", "zho", "zh"),
    "Korean": ("kor", "ko"),
    "Thai": ("tha", "th"),
    "Vietnamese": ("vie", "vi"),
    "Hindi": ("hin", "hi"),
}
_LANGUAGE = {code: name for name, codes in LANGUAGES.items() for code in codes}


def language_name(code: str | None) -> str | None:
    """The language to name on a book's page, for one not in English;
    None for English, and for a code this doesn't know ("en_US" is
    English: the part before the region is what's read)."""
    if not code:
        return None
    return _LANGUAGE.get(code.strip().lower().replace("-", "_").split("_")[0])


# Its synopses, measured on the 226 of the 239 live books that had one
# (2026-12-08): 82 with HTML in them (br, i, b, p, ul and li), and 48
# quoted with where the text came from after them, a library catalogue's
# way: '"..."-- Provided by publisher.', '--Amazon.com', '--Back cover.',
# '--Baker & Taylor.', '--ONIX annotation'. Quoted, whatever short note
# follows the closing quote goes; unquoted, only the ones named below. 17
# to 2,965 characters, 945 the median.
# A list item begins its own line (_ITEM), so its end adds none.
_BREAK = re.compile(r"<\s*(br|/p|p|ul|/ul)\b[^>]*>", re.IGNORECASE)
_ITEM = re.compile(r"<\s*li\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_SOURCE = re.compile(
    r"\s*--\s*(provided by (the )?publisher|(adapted )?from amazon\.com[^\n]*|amazon\.com|"
    r"source other than[^\n]*|publisher'?s? description)\.?\s*$",
    re.IGNORECASE,
)
# Quoted, and a catalogue's "--" after it: a quote that opens a description
# without one may be a review's, and stays.
_ENDS_QUOTED = re.compile(r'^\s*"(.*)"\s*--\s*[^"\n]{0,80}$', re.DOTALL)


def synopsis(raw) -> str | None:
    """ISBNdb's synopsis as plain text: paragraphs between blank lines, a
    list's items each on a line of its own after "• "; its HTML and its
    note of where it came from gone, and the quotes round it."""
    if not isinstance(raw, str):
        return None
    text = _ITEM.sub("\n• ", raw)
    text = _BREAK.sub("\n", text)
    text = html.unescape(_TAG.sub("", text))
    quoted = _ENDS_QUOTED.match(text.strip())
    text = quoted.group(1) if quoted else _SOURCE.sub("", text.strip())
    text = text.rstrip("-").strip()
    lines = [" ".join(line.split()) for line in text.split("\n")]
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        if not line:
            if current:
                paragraphs.append("\n".join(current))
                current = []
            continue
        # A list's items stay together, a line each; other lines are
        # paragraphs of their own.
        if line.startswith("• ") and (not current or current[-1].startswith("• ")):
            current.append(line)
            continue
        if current:
            paragraphs.append("\n".join(current))
        current = [line]
    if current:
        paragraphs.append("\n".join(current))
    # A paragraph with no word in it (a quote left alone on its line) goes.
    return "\n\n".join(p for p in paragraphs if re.search(r"\w", p)) or None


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
    every suggestion of its titles, authors, editions and tags (decided or
    not, since they hold them; an edition or a tag added from one is ours,
    and stays),
    every cover chosen as ISBNdb's back to the usual, and the colors taken
    from its covers: for when the subscription ends. How many records went."""
    gone = (await session.execute(delete(IsbndbRecord))).rowcount
    await session.execute(
        delete(Suggestion).where(
            Suggestion.kind.in_(("isbndb_title", "isbndb_author", "isbndb_edition", "isbndb_tag"))
        )
    )
    await session.execute(
        update(Edition).where(Edition.cover_choice == "isbndb").values(cover_choice=None)
    )
    # The colors taken from its covers (cover_colors.py) are of its images.
    await cover_colors.forget_isbndb(session)
    await session.commit()
    return gone


async def copied(session) -> int:
    """How many books were added from ISBNdb's record (books.add_from_isbndb)
    and so have its title, authors, publisher and year as their own, which
    `forget` leaves."""
    return await session.scalar(select(func.count()).select_from(Source).where(Source.from_isbndb))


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
        kept = await copied(session)
        if kept:
            print(
                f"{kept} books were added from ISBNdb's record: their title, authors,"
                " publisher and year are their own now, and were left."
            )
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(_main())
