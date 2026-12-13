"""Printed editions ISBNdb lists for a book that we don't have, suggested to
a moderator; one accepted is added as an edition of ours.

*Ray, 2026-12-08*: its other ISBNs "as editions", then, shown that 174 of
the 205 on the live books were eBooks, "Print only" (isbndb.print_isbns):
an edition here is what a recipe's page number is of. The plan was to
check each against Open Library first; shown that Open Library put 16 of
the 31 printed ones under another work than the book's, Ray: "OpenLibrary
is fucking bullshit with respect to this information... half the ones I
found are completely wrong". So nothing is checked: the moderator decides.

What's added is an edition with the ISBN alone, ours, in the API and the
dumps: only the ISBN comes from ISBNdb. ISBNdb is then asked about it, as
for an edition added by hand, so the site's pages show its cover,
publisher and year (isbndb_titles.py); Hardcover is asked for its cover.

One a person adds by its ISBN before a moderator has decided joins the
book without one (*Ray, 2026-12-13: "Join it"*; books.same_by_isbndb), and
its open suggestion goes.

Not suggested: an ISBN that's already an edition here, of this book or
another (two books here that ISBNdb says are one may be one; Merge on the
book's page says so, not this); and one decided before.

What it can't see: whether an ISBN is really this book. ISBNdb lists a
revised edition, or one with another title, as another ISBN of the same
book, and nothing here tells which.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import visibility
from openlarder.models import Edition, IsbndbRecord, Source, Suggestion

KIND = "isbndb_edition"
MODEL = "rules"
VERSION = "isbndb-editions-v1"


async def listed(
    session: AsyncSession, source_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[str, uuid.UUID]]]:
    """For each book, the printed ISBNs its editions' ISBNdb records list
    that aren't an edition here, each with the edition whose record lists
    it; once each, in its editions' order."""
    if not source_ids:
        return {}
    rows = (
        await session.execute(
            select(Edition.source_id, IsbndbRecord.edition_id, IsbndbRecord.other_isbns)
            .join(IsbndbRecord, IsbndbRecord.edition_id == Edition.id)
            .where(Edition.source_id.in_(list(source_ids)), IsbndbRecord.found)
            .order_by(Edition.source_id, Edition.published_year.desc().nulls_last(), Edition.isbn13)
        )
    ).all()
    named = {i for _, _, others in rows for i in others}
    here = (
        set(await session.scalars(select(Edition.isbn13).where(Edition.isbn13.in_(named))))
        if named
        else set()
    )
    out: dict[uuid.UUID, list[tuple[str, uuid.UUID]]] = {}
    for source_id, edition_id, others in rows:
        mine = out.setdefault(source_id, [])
        for isbn13 in others:
            if isbn13 not in here and all(isbn13 != i for i, _ in mine):
                mine.append((isbn13, edition_id))
    return out


def target(source_id: uuid.UUID | str, isbn13: str) -> dict:
    return {"source_id": str(source_id), "isbn13": isbn13}


async def sweep(session: AsyncSession, only: Sequence[uuid.UUID] | None = None) -> int:
    """Add a suggestion for each printed ISBN ISBNdb lists for a book that
    isn't an edition here (only: just these books); how many were new. One
    decided isn't suggested again; one open that's an edition here now, or
    that ISBNdb no longer lists, goes. Books anyone can see only, as for
    the titles. The caller commits."""
    books = select(Source.id).where(Source.kind == "book", visibility.sources_seen_by(None))
    if only is not None:
        books = books.where(Source.id.in_(only))
    ids = list((await session.scalars(books)).all())
    asked = await listed(session, ids)
    decided = {
        (p.get("source_id"), p.get("isbn13"))
        for (p,) in await session.execute(
            select(Suggestion.proposal).where(Suggestion.kind == KIND, Suggestion.status != "open")
        )
        if isinstance(p, dict)
    }
    in_scope = {str(i) for i in ids}
    for row_id, p in await session.execute(
        select(Suggestion.id, Suggestion.proposal).where(
            Suggestion.kind == KIND, Suggestion.status == "open"
        )
    ):
        if not isinstance(p, dict) or p.get("source_id") not in in_scope:
            continue
        still = {i for i, _ in asked.get(uuid.UUID(p["source_id"]), [])}
        if p.get("isbn13") not in still:
            await session.execute(delete(Suggestion).where(Suggestion.id == row_id))
    new = 0
    for source_id, found in asked.items():
        for isbn13, edition_id in found:
            if (str(source_id), isbn13) in decided:
                continue
            result = await session.execute(
                insert(Suggestion)
                .values(
                    kind=KIND,
                    target=target(source_id, isbn13),
                    proposal={
                        "source_id": str(source_id),
                        "isbn13": isbn13,
                        "from_edition_id": str(edition_id),
                    },
                    reason="ISBNdb lists it as another printed edition of this book.",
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
