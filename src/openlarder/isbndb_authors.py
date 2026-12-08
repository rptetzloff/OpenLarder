"""Authors ISBNdb names that a book's credits don't, shown on the site's
pages once a moderator accepts them; never in our credits.

*Ray, 2026-12-08*: "Ours stay, adds suggested": our credits, with their
roles, stay as they are, and an author ISBNdb names that we don't is
suggested to a moderator. Nothing is removed. Then, asked whether one
accepted should join our credits, since those are in the API and the data
downloads and ISBNdb's licence lets its data be shown to people using the
site, not passed on (isbndb.py): *"Pages only, like titles"*. So one
accepted is kept on ISBNdb's record (``IsbndbRecord.authors_accepted``),
shown after ours on the book's page and in the grids, to the site's own
pages only (``isbndb.shown_to_site``), with no role (ISBNdb has none) and
no author's page; and ``--forget`` takes it with the record.

**Ours or not** (``same_person``): ISBNdb's name is one of ours when it is
the same name as a credit, the author's or as the book prints it, with
accents, case, punctuation, a bracketed note ("(Firm)") and letters after
the name ("MScN", "MD") aside; or when one has the other's words in a run
("Mike Nichols" in "Mike Nichols MD", "America's Test Kitchen" in "Editors
at America's Test Kitchen"), two words at least; or when both are a first
and last name and those agree, the last whole, the first by its initial
("Priscilla Martel", "Priscilla A. Martel"; "Shauna M. Ahern", "Shauna
James Ahern"; "Hans-Dieter Belitz", "H.-D Belitz"). Measured on the 251
live books with an ISBN on 2026-12-08: 74 had a name ISBNdb gives that
ours didn't, letter for letter; these rules leave the co-writers it adds
(Tara Wigley on the Ottolenghi books, Peter Bronski beside Kelli) and put
aside variants of names we have.

What it can't see: a misspelling on either side of a last name ("Alex
LaGory" and "Alex LaGlory" are suggested as another person); two people
with one surname and one initial (a couple both "K." would be one); and an
organisation ISBNdb names that's a publisher, not a writer ("Blackbird
Bakery"). A moderator decides each.

**Which record**: the one the book's title comes from
(isbndb_titles.records_of).
"""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import isbndb, isbndb_titles, visibility
from openlarder.author_names import _ALSO_AFTER_A_NAME, CREDENTIALS, SUFFIXES, name_key
from openlarder.models import Author, Source, SourceCredit, Suggestion

KIND = "isbndb_author"
MODEL = "rules"
VERSION = "isbndb-authors-v1"

# Letters after a name seen on these books that CREDENTIALS doesn't list,
# and words before one: "Kristy Regan MScN", "Dr. Stuart Farrimond".
_AFTER = CREDENTIALS | SUFFIXES | _ALSO_AFTER_A_NAME | {"mscn", "msom", "cdn", "lmt"}
_BEFORE = {"dr", "chef"}


def words(name: str) -> list[str]:
    """A name's words as compared: name_key's, less a leading "the", titles
    before it and letters after it."""
    found = name_key(name).split()
    while found and found[0] in _BEFORE | {"the"}:
        found = found[1:]
    while len(found) > 1 and found[-1] in _AFTER:
        found = found[:-1]
    return found


def _within(short: list[str], long: list[str]) -> bool:
    return any(long[i : i + len(short)] == short for i in range(len(long) - len(short) + 1))


def same_person(a: str, b: str) -> bool:
    """Whether two names are one author's, as the module's docstring says."""
    x, y = words(a), words(b)
    if not x or not y:
        return False
    if x == y:
        return True
    short, long = sorted((x, y), key=len)
    if len(short) >= 2 and _within(short, long):
        return True
    return len(x) >= 2 and len(y) >= 2 and x[-1] == y[-1] and x[0][0] == y[0][0]


def missing(ours: Sequence[str], theirs: Sequence[str]) -> list[str]:
    """ISBNdb's names that aren't one of ours, in its order, once each."""
    out: list[str] = []
    for name in theirs:
        if not words(name) or any(same_person(name, o) for o in [*ours, *out]):
            continue
        out.append(name)
    return out


def shown(ours: Sequence[str], theirs: Sequence[str], accepted: Iterable[str]) -> list[str]:
    """The names a page shows after ours: those accepted that ISBNdb still
    names and that still aren't ours (one since added to our credits is
    ours, and shown as ours)."""
    accepted = set(accepted)
    return [n for n in missing(ours, theirs) if n in accepted]


async def ours_of(session: AsyncSession, source_ids: Sequence[uuid.UUID]) -> dict:
    """Each book's names: as the book prints them, and its authors' own."""
    out: dict[uuid.UUID, list[str]] = {i: [] for i in source_ids}
    for source_id, printed, name in await session.execute(
        select(SourceCredit.source_id, SourceCredit.credited_as, Author.name)
        .join(Author, Author.id == SourceCredit.author_id)
        .where(SourceCredit.source_id.in_(list(source_ids)))
    ):
        out[source_id] += [printed, name]
    return out


async def shown_authors(
    session: AsyncSession, source_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """For each book whose page shows names from ISBNdb after ours, those
    names. Nothing for a program."""
    ids = list(set(source_ids))
    if not ids or not isbndb.shown_to_site.get():
        return {}
    records = await isbndb_titles.records_of(session, ids)
    records = {i: r for i, r in records.items() if r.authors_accepted}
    if not records:
        return {}
    ours = await ours_of(session, list(records))
    out = {}
    for source_id, record in records.items():
        names = shown(ours[source_id], record.authors, record.authors_accepted)
        if names:
            out[source_id] = names
    return out


async def still_missing(session: AsyncSession, source_id: uuid.UUID, record) -> list[str]:
    """ISBNdb's names on this record that aren't the book's credits now."""
    return missing((await ours_of(session, [source_id]))[source_id], record.authors)


def target(source_id: uuid.UUID | str, name: str) -> dict:
    return {"source_id": str(source_id), "name": name}


async def sweep(session: AsyncSession, only: Sequence[uuid.UUID] | None = None) -> int:
    """Add a suggestion for each name ISBNdb gives a book that ours don't
    (only: just these books); how many were new. One decided isn't
    suggested again; one open that's no longer missing (ISBNdb's changed,
    or a person added the name to ours) goes. Books anyone can see only,
    as for the titles. The caller commits."""
    books = select(Source.id).where(Source.kind == "book", visibility.sources_seen_by(None))
    if only is not None:
        books = books.where(Source.id.in_(only))
    ids = list((await session.scalars(books)).all())
    records = await isbndb_titles.records_of(session, ids)
    ours = await ours_of(session, list(records))
    decided = {
        (p.get("source_id"), p.get("name"))
        for (p,) in await session.execute(
            select(Suggestion.proposal).where(Suggestion.kind == KIND, Suggestion.status != "open")
        )
        if isinstance(p, dict)
    }
    waiting = await session.execute(
        select(Suggestion.id, Suggestion.proposal).where(
            Suggestion.kind == KIND, Suggestion.status == "open"
        )
    )
    asked = {
        source_id: missing(ours[source_id], record.authors) for source_id, record in records.items()
    }
    in_scope = {str(i) for i in ids}
    for row_id, p in waiting:
        if not isinstance(p, dict) or p.get("source_id") not in in_scope:
            continue
        record = records.get(uuid.UUID(p["source_id"]))
        names = asked.get(uuid.UUID(p["source_id"]), [])
        if (
            record is None
            or p.get("name") not in names
            or p.get("edition_id") != str(record.edition_id)
        ):
            await session.execute(delete(Suggestion).where(Suggestion.id == row_id))
    new = 0
    for source_id, names in asked.items():
        record = records[source_id]
        for name in names:
            if (str(source_id), name) in decided or name in record.authors_accepted:
                continue
            result = await session.execute(
                insert(Suggestion)
                .values(
                    kind=KIND,
                    target=target(source_id, name),
                    proposal={
                        "source_id": str(source_id),
                        "edition_id": str(record.edition_id),
                        "name": name,
                    },
                    reason="ISBNdb names them as an author of this book; its credits don't.",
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
