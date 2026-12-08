"""Cuisines and diets ISBNdb's subjects name for a book, suggested to a
moderator as tags; one accepted is a tag of ours on the book.

*Ray, 2026-12-08*: its subjects "as tag ideas". Only our own tags are
suggested, cuisines and diets, and only where a subject names one: "Cooking,
Thai" names Thai, "Gluten-free diet" Gluten-Free, "COOKING / Regional &
Ethnic / Middle Eastern" Middle Eastern. Nothing is made from a subject that
names none, and no new tag is made. A tag on a book is every recipe's in it
(tagging.py), which is why a moderator decides.

Measured that day on the 251 live books' ISBNdb records (*Claude's
choices*, the reasons below): 97 would have one or more; Gluten-Free 50,
Vegetarian 14, Paleo 11, Vegan 11, then the cuisines, American 8 the most.

- A subject's parts are read apart, split at "/", ",", ";" and brackets;
  of each, words like "cooking", "diet" and "foods" are left out and what's
  left must be a tag's name, whatever its capitals and hyphens.
- A part that names two tags joined by "&" or "and" names neither: it's a
  bookshop's shelf, "Vegetarian & Vegan", which says one or the other, and
  suggested both a vegetarian book would be called vegan.
- "Milk-free" names Dairy-Free (SAME): the library's heading for it.
- Genres are not read: 227 of the 251 were "Food & cooking".

What it can't see: whether the subject is right. One of the 251 is filed
under "Vegan" and is not a vegan book; the moderator dismisses it.

ISBNdb's subjects are its data: kept on its record, in no dump, and shown
on the site's pages only (isbndb.py). The tag accepted is ours.
"""

import re
import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import visibility
from openlarder.models import Edition, IsbndbRecord, Source, SourceTag, Suggestion, Tag, TagKind

KIND = "isbndb_tag"
MODEL = "rules"
VERSION = "isbndb-subjects-v1"
KINDS = (TagKind.CUISINE, TagKind.DIET)
REASON = "ISBNdb's subjects for the book name it."

# Words that say what kind of subject it is, not which.
FILLER = frozenset(
    "cooking cookery cuisine cuisines diet diets food foods recipes cookbooks style the".split()
)
# Names a library heading gives a tag, by the tag's words.
SAME = {("milk", "free"): ("dairy", "free")}
_PARTS = re.compile(r"[/,;()\[\]]")
_JOINED = re.compile(r"&|\band\b", re.IGNORECASE)


def words(name: str) -> tuple[str, ...]:
    """A name's words, lower case, hyphens as spaces, filler left out."""
    found = tuple(
        w for w in re.findall(r"[a-z0-9]+", name.lower().replace("-", " ")) if w not in FILLER
    )
    return SAME.get(found, found)


def named(subject: str, tags: dict[tuple[str, ...], uuid.UUID]) -> set[uuid.UUID]:
    """The tags a subject names, by their words (words)."""
    out: set[uuid.UUID] = set()
    for part in _PARTS.split(subject):
        found = {tags[w] for p in _JOINED.split(part) if (w := words(p)) and w in tags}
        # "Vegetarian & Vegan": one or the other, so neither.
        if len(found) == 1:
            out |= found
    return out


def suggested(
    subjects: Iterable[str], tags: dict[tuple[str, ...], uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """Each tag the subjects name, with the subjects that name it."""
    out: dict[uuid.UUID, list[str]] = {}
    for s in subjects:
        for tag_id in named(s, tags):
            out.setdefault(tag_id, []).append(s)
    return out


async def listed(
    session: AsyncSession, source_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, list[str]]]:
    """For each book, the cuisines and diets its editions' ISBNdb subjects
    name that it isn't tagged with, each with the subjects that name it."""
    if not source_ids:
        return {}
    tags = {
        words(name): tag_id
        for tag_id, name in await session.execute(
            select(Tag.id, Tag.name).where(Tag.kind.in_(KINDS))
        )
    }
    has: dict[uuid.UUID, set[uuid.UUID]] = {}
    for source_id, tag_id in await session.execute(
        select(SourceTag.source_id, SourceTag.tag_id).where(
            SourceTag.source_id.in_(list(source_ids))
        )
    ):
        has.setdefault(source_id, set()).add(tag_id)
    subjects: dict[uuid.UUID, list[str]] = {}
    for source_id, found in await session.execute(
        select(Edition.source_id, IsbndbRecord.subjects)
        .join(IsbndbRecord, IsbndbRecord.edition_id == Edition.id)
        .where(Edition.source_id.in_(list(source_ids)), IsbndbRecord.found)
        .order_by(Edition.source_id, Edition.published_year.desc().nulls_last(), Edition.isbn13)
    ):
        mine = subjects.setdefault(source_id, [])
        mine.extend(s for s in found if s not in mine)
    out = {}
    for source_id, found in subjects.items():
        named_here = suggested(found, tags)
        for tag_id in has.get(source_id, set()):
            named_here.pop(tag_id, None)
        if named_here:
            out[source_id] = named_here
    return out


def target(source_id: uuid.UUID | str, tag_id: uuid.UUID | str) -> dict:
    return {"source_id": str(source_id), "tag_id": str(tag_id)}


async def sweep(session: AsyncSession, only: Sequence[uuid.UUID] | None = None) -> int:
    """Add a suggestion for each cuisine or diet ISBNdb's subjects name for
    a book that isn't tagged with it (only: just these books); how many
    were new. One decided isn't suggested again; one open whose book has
    the tag now, or whose subjects no longer name it, goes. Books anyone
    can see only, as for the titles. The caller commits."""
    books = select(Source.id).where(Source.kind == "book", visibility.sources_seen_by(None))
    if only is not None:
        books = books.where(Source.id.in_(only))
    ids = list((await session.scalars(books)).all())
    asked = await listed(session, ids)
    decided = {
        (p.get("source_id"), p.get("tag_id"))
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
        still = {str(t) for t in asked.get(uuid.UUID(p["source_id"]), {})}
        if p.get("tag_id") not in still:
            await session.execute(delete(Suggestion).where(Suggestion.id == row_id))
    new = 0
    for source_id, found in asked.items():
        for tag_id, subjects in found.items():
            if (str(source_id), str(tag_id)) in decided:
                continue
            result = await session.execute(
                insert(Suggestion)
                .values(
                    kind=KIND,
                    target=target(source_id, tag_id),
                    proposal={
                        "source_id": str(source_id),
                        "tag_id": str(tag_id),
                        "subjects": subjects,
                    },
                    reason=REASON,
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
