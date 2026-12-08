"""ISBNdb's title, subtitle, publisher and year on the site's pages, in place
of ours, and never in our own fields.

*Ray, 2026-12-08*: ISBNdb's titles "Shown at once", a title a person has
corrected here still winning, and one that looks like another book, or a
subtitle run on with nothing between, going to Suggestions for a moderator.
Ours stay what the API, the dumps and the edit form have: ISBNdb's licence
lets its data be shown to people using the site, not passed on
(isbndb.py), so what's shown is worked out as a page asks for it, from
ours and ISBNdb's record, and only for the site's own pages
(``isbndb.shown_to_site``). Nothing here writes to a book.

**Whose title** (``verdict``): ours and ISBNdb's are compared by their
letters and digits alone, in order, a leading article dropped ("The", "Le"
and a few more), accents, apostrophes and "&" for "and" aside. Measured on
the 239 live books with an ISBN on 2026-12-08, from their public pages,
which don't carry our subtitle (a book with one may land otherwise):

- *Shown* (204, 29 of them ours exactly): the same letters, so a change of
  capitals or punctuation ("Supper in" for "Supper In"), words run
  together ("Oddloaves", "Odd Loaves"), "The" added, or a subtitle that was
  in our title split off; or the same title, with a subtitle ISBNdb has and
  we don't.
- *Ours kept, nothing asked* (2): the same letters, but ISBNdb's title
  is ours with the colon between title and subtitle gone. Ours is better.
- *Run on* (15): ISBNdb's title is ours with more after it and no colon,
  the subtitle run into it. Suggested, split where our title ends: what
  came after is the subtitle.
- *Another book, or not plainly the same* (18): anything else, and all four
  that looked like a different book. Suggested as ISBNdb has it.

A suggestion accepted shows ISBNdb's on our pages (``title_accepted`` on
its record); it doesn't change ours. Dismissed, it isn't suggested again
for that book while ISBNdb says the same. A new title from ISBNdb (asked
again) clears the acceptance: what was accepted was the old one.

**A person's title wins** (``Source.title_by_person``): set when someone
changes a book's title or subtitle by hand (books.edit_book, a proposal
applied), not when a rule's suggestion is accepted, nor when it came from
Open Library. *Ray, 2026-12-08: "we're going to wipe all data soon
anyway"*, so books before this have none set, and nothing tries to tell
from their history. The same for an edition's publisher and year.

**Kept on purpose** (``PUT /api/sources/{id}/title-kept``): the same flag,
set by a moderator's "Keep our title" without changing it, or cleared to
show ISBNdb's again. *Ray, 2026-12-08, agreeing to it after "Cannelle et
Vanille" was shown as ISBNdb's "Cannelle Et Vanille"*: the same letters, so
shown, and no edit could keep ours, since an edit only counts when it
changes something.

**Everywhere a book is named** for the site's pages: its page, the grids,
the tab, and beside a recipe (search, saved recipes, a recipe's page, an
ingredient's or equipment's, Top rated, swaps), ``shown_titles``. Not the
HTML search engines are sent (pages.py): only the API's requests are the
site's, so that has ours. Nor moderators' lists (Suggestions, review,
imports, flags), which name what they'd change: ours.

**Which record**, for a book with several editions: the first edition in
the order its page lists them (newest year first, then ISBN) that ISBNdb
found with a title.

What this can't see: a title ISBNdb has wrong in the same letters as ours
(it's shown); an edition's own title (Edition.title, a retitled printing),
which stays ours.
"""

import re
import unicodedata
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import isbndb, visibility
from openlarder.models import Edition, IsbndbRecord, Source, Suggestion

KIND = "isbndb_title"
MODEL = "rules"
VERSION = "isbndb-titles-v1"

# Dropped from the front before comparing: "Science of Nutrition" and "The
# Science of Nutrition" are one title.
ARTICLES = frozenset({"the", "a", "an", "le", "la", "les", "il", "lo", "el"})
# Between a title and its subtitle, written into a title.
_SEPARATOR = re.compile(r":\s|\s[-–—]\s")
_TOKEN = re.compile(r"[^\s]+")
_TRIM = " .:;,-–—"

SHOW = "show"
KEEP = "keep"
RUN_ON = "run_on"
DIFFERENT = "different"


@dataclass(frozen=True)
class Verdict:
    kind: str
    # What would be shown in ours' place: ISBNdb's, or (run on) ISBNdb's
    # split where our title ends. None for KEEP.
    title: str | None = None
    subtitle: str | None = None


def _words(s: str | None) -> list[str]:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("'", "")
    return re.findall(r"[a-z0-9]+", s)


def key(*parts: str | None) -> str:
    """A title's letters and digits, in order, without a leading article."""
    words = [w for part in parts for w in _words(part)]
    if words and words[0] in ARTICLES:
        words = words[1:]
    return "".join(words)


def _split_after(theirs: str, ours: str) -> tuple[str, str] | None:
    """ISBNdb's run-on title cut where ours ends: its words up to there, and
    the rest. None if no word ends there."""
    target = key(ours)
    seen: list[str] = []
    for match in _TOKEN.finditer(theirs):
        seen.extend(_words(match.group()))
        joined = "".join(seen[1:] if seen and seen[0] in ARTICLES else seen)
        if joined == target:
            title = theirs[: match.end()].rstrip(_TRIM)
            rest = theirs[match.end() :].strip(_TRIM)
            return (title, rest) if title and rest else None
        if len(joined) > len(target):
            return None
    return None


def verdict(
    ours: str, ours_subtitle: str | None, theirs: str | None, theirs_subtitle: str | None
) -> Verdict:
    """What to do with ISBNdb's title beside ours (see the module's
    docstring)."""
    if not theirs:
        return Verdict(KEEP)
    ours_subtitle = ours_subtitle or None
    theirs_subtitle = theirs_subtitle or None
    if theirs_subtitle is None:
        if key(theirs) == key(ours, ours_subtitle) and (ours_subtitle or _SEPARATOR.search(ours)):
            return Verdict(KEEP)
        if key(theirs) != key(ours) and key(theirs).startswith(key(ours)):
            split = _split_after(theirs, ours)
            if split:
                return Verdict(RUN_ON, *split)
            return Verdict(DIFFERENT, theirs, None)
    if key(theirs) == key(ours):
        return Verdict(SHOW, theirs, theirs_subtitle or ours_subtitle)
    if key(theirs, theirs_subtitle) == key(ours, ours_subtitle):
        return Verdict(SHOW, theirs, theirs_subtitle)
    return Verdict(DIFFERENT, theirs, theirs_subtitle)


def shown(
    ours: str,
    ours_subtitle: str | None,
    theirs: str | None,
    theirs_subtitle: str | None,
    by_person: bool,
    accepted: bool,
) -> tuple[str, str | None] | None:
    """The title and subtitle a page shows in place of ours; None to show
    ours. Not whether the page may: that's the caller's."""
    if by_person:
        return None
    found = verdict(ours, ours_subtitle, theirs, theirs_subtitle)
    if found.kind == SHOW or (found.kind in (RUN_ON, DIFFERENT) and accepted):
        if (found.title, found.subtitle) == (ours, ours_subtitle or None):
            return None
        return found.title or ours, found.subtitle
    return None


def to_suggest(
    ours: str,
    ours_subtitle: str | None,
    theirs: str | None,
    theirs_subtitle: str | None,
    by_person: bool,
    accepted: bool,
) -> Verdict | None:
    """The verdict a moderator is asked about, if any."""
    if by_person or accepted:
        return None
    found = verdict(ours, ours_subtitle, theirs, theirs_subtitle)
    return found if found.kind in (RUN_ON, DIFFERENT) else None


# The record a book's title comes from: its first edition, in its page's
# order, that ISBNdb found with a title.
def _book_records(source_ids: Iterable[uuid.UUID]):
    return (
        select(Edition.source_id, IsbndbRecord)
        .join(IsbndbRecord, IsbndbRecord.edition_id == Edition.id)
        .where(
            Edition.source_id.in_(list(source_ids)),
            IsbndbRecord.found,
            IsbndbRecord.title.is_not(None),
        )
        .order_by(
            Edition.source_id,
            Edition.published_year.desc().nulls_last(),
            Edition.isbn13,
        )
    )


async def records_of(
    session: AsyncSession, source_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, IsbndbRecord]:
    ids = list(source_ids)
    if not ids:
        return {}
    out: dict[uuid.UUID, IsbndbRecord] = {}
    for source_id, record in await session.execute(_book_records(ids)):
        out.setdefault(source_id, record)
    return out


async def titles(
    session: AsyncSession, books: Sequence[tuple[uuid.UUID, str, str | None, bool]]
) -> dict[uuid.UUID, tuple[str, str | None]]:
    """For each book (id, our title, our subtitle, set by a person), the
    title and subtitle its page shows in place of ours, where there's one.
    Nothing for a program: only the site's own pages show ISBNdb's."""
    if not books or not isbndb.shown_to_site.get():
        return {}
    records = await records_of(session, [b[0] for b in books])
    out = {}
    for source_id, title, subtitle, by_person in books:
        record = records.get(source_id)
        if record is None:
            continue
        found = shown(
            title, subtitle, record.title, record.subtitle, by_person, record.title_accepted
        )
        if found:
            out[source_id] = found
    return out


async def held_back(session: AsyncSession, work: Source) -> tuple[str, str | None] | None:
    """The title and subtitle the book's page would show from ISBNdb if
    ours weren't kept (a person set it, or kept it on purpose), for the edit
    form to offer back; None where there's none, or for a program."""
    if work.kind != "book" or not work.title_by_person or not isbndb.shown_to_site.get():
        return None
    record = (await records_of(session, [work.id])).get(work.id)
    if record is None:
        return None
    found = verdict(work.title, work.subtitle, record.title, record.subtitle)
    if found.kind == KEEP or (found.title, found.subtitle) == (work.title, work.subtitle):
        return None
    return found.title or work.title, found.subtitle


async def shown_titles(
    session: AsyncSession, source_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """For each of these sources that's a book whose page shows ISBNdb's
    title, that title, for where a book is named beside a recipe (search, a
    recipe's page, an ingredient's): without its subtitle, as ours is
    named there. Nothing for a program."""
    ids = list(set(source_ids))
    if not ids or not isbndb.shown_to_site.get():
        return {}
    books = (
        await session.execute(
            select(Source.id, Source.title, Source.subtitle, Source.title_by_person).where(
                Source.id.in_(ids), Source.kind == "book"
            )
        )
    ).all()
    shown = await titles(session, [tuple(b) for b in books])
    return {i: title for i, (title, _) in shown.items()}


async def details(
    session: AsyncSession, editions: Sequence[Edition]
) -> dict[uuid.UUID, tuple[str | None, int | None]]:
    """For each edition, the publisher and year its page shows in place of
    ours: ISBNdb's, each where it has one and a person hasn't set ours.
    Nothing for a program."""
    if not editions or not isbndb.shown_to_site.get():
        return {}
    records = {
        r.edition_id: r
        for r in await session.scalars(
            select(IsbndbRecord).where(
                IsbndbRecord.edition_id.in_([e.id for e in editions]), IsbndbRecord.found
            )
        )
    }
    out = {}
    for edition in editions:
        record = records.get(edition.id)
        if record is None:
            continue
        publisher = (
            record.publisher
            if record.publisher and not edition.publisher_by_person
            else edition.publisher
        )
        year = (
            record.published_year
            if record.published_year and not edition.published_year_by_person
            else edition.published_year
        )
        if (publisher, year) != (edition.publisher, edition.published_year):
            out[edition.id] = (publisher, year)
    return out


async def synopsis_of(session: AsyncSession, work: Source) -> str | None:
    """The publisher's description from ISBNdb, for the book's page: from
    the record its title comes from, else its first edition's that has
    one. *Ray, 2026-12-08: "Show it, pages only".* None for a program."""
    if work.kind != "book" or not isbndb.shown_to_site.get():
        return None
    record = (await records_of(session, [work.id])).get(work.id)
    if record is not None and record.synopsis:
        return record.synopsis
    return await session.scalar(
        select(IsbndbRecord.synopsis)
        .join(Edition, Edition.id == IsbndbRecord.edition_id)
        .where(Edition.source_id == work.id, IsbndbRecord.synopsis.is_not(None))
        .order_by(Edition.published_year.desc().nulls_last(), Edition.isbn13)
        .limit(1)
    )


async def facts(
    session: AsyncSession, editions: Sequence[Edition]
) -> dict[uuid.UUID, tuple[int | None, str | None, str | None]]:
    """For each edition, ISBNdb's page count, binding and, for one not in
    English, its language's name (isbndb.language_name). We record none
    of these ourselves. Nothing for a program."""
    if not editions or not isbndb.shown_to_site.get():
        return {}
    out = {}
    for r in await session.scalars(
        select(IsbndbRecord).where(
            IsbndbRecord.edition_id.in_([e.id for e in editions]), IsbndbRecord.found
        )
    ):
        found = (r.pages, r.binding, isbndb.language_name(r.language))
        if any(found):
            out[r.edition_id] = found
    return out


def _reason(kind: str) -> str:
    if kind == RUN_ON:
        return "ISBNdb's title runs its subtitle on after ours, with nothing between."
    return "ISBNdb's title isn't plainly ours: it may be another book, or another name for it."


async def sweep(session: AsyncSession, only: Sequence[uuid.UUID] | None = None) -> int:
    """Add a suggestion for each book whose ISBNdb title waits for a
    moderator (only: just these books); how many were new. One dismissed
    isn't suggested again while ISBNdb says the same; one open that no
    longer reads as it would now is replaced, or goes. Books anyone can see
    only, as for title_rules. The caller commits."""
    books = select(Source.id, Source.title, Source.subtitle, Source.title_by_person).where(
        Source.kind == "book", visibility.sources_seen_by(None)
    )
    if only is not None:
        books = books.where(Source.id.in_(only))
    found = (await session.execute(books)).all()
    records = await records_of(session, [b[0] for b in found])
    decided = {
        (p.get("source_id"), p.get("title"), p.get("subtitle"))
        for (p,) in await session.execute(
            select(Suggestion.proposal).where(Suggestion.kind == KIND, Suggestion.status != "open")
        )
        if isinstance(p, dict)
    }
    # One still open that no longer says what would be asked (ISBNdb's title
    # or ours has changed since) goes: a rule made it, and nobody has
    # decided it, so it's made again as it should read.
    waiting = {
        str(p.get("source_id")): (row_id, p)
        for row_id, p in await session.execute(
            select(Suggestion.id, Suggestion.proposal).where(
                Suggestion.kind == KIND, Suggestion.status == "open"
            )
        )
        if isinstance(p, dict)
    }
    new = 0
    for source_id, title, subtitle, by_person in found:
        record = records.get(source_id)
        asked = (
            to_suggest(
                title, subtitle, record.title, record.subtitle, by_person, record.title_accepted
            )
            if record
            else None
        )
        if str(source_id) in waiting:
            row_id, p = waiting[str(source_id)]
            reads = (p.get("title_now"), p.get("subtitle_now"), p.get("title"), p.get("subtitle"))
            if asked is None or reads != (title, subtitle, asked.title, asked.subtitle):
                await session.execute(delete(Suggestion).where(Suggestion.id == row_id))
        if asked is None or (str(source_id), asked.title, asked.subtitle) in decided:
            continue
        result = await session.execute(
            insert(Suggestion)
            .values(
                kind=KIND,
                target={"source_id": str(source_id)},
                proposal={
                    "source_id": str(source_id),
                    "edition_id": str(record.edition_id),
                    "title_now": title,
                    "subtitle_now": subtitle,
                    "title": asked.title,
                    "subtitle": asked.subtitle,
                    "run_on": asked.kind == RUN_ON,
                },
                reason=_reason(asked.kind),
                model=MODEL,
                prompt_version=VERSION,
            )
            .on_conflict_do_nothing(
                index_elements=["kind", "target"], index_where=text("status = 'open'")
            )
            .returning(Suggestion.id)
        )
        new += result.scalar() is not None
    return new
