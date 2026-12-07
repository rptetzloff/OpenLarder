"""Book titles that look to be in the wrong capitals, or to have lost an
apostrophe: suggestions for a moderator, never a change made unasked.

*Ray's round 2 spec, 2026-11-13.* Titles that arrived in a catalogue's
sentence case ("The grilling book") sit beside title-case ones, and one
had lost its apostrophe ("Danielle Walkers Healthy in a Hurry"). Nothing
is recapitalised when it's shown: some titles are styled on purpose, and a
rule can't tell which. So each goes to the Suggestions queue (routers/
suggestions.py), where a moderator accepts it, which changes the title as
an edit of theirs, or dismisses it, after which the same change isn't
suggested for that book again.

**Capitals** (kind ``title_case``): what's suggested capitalises every
word that is all lower case, except a SMALL one (an article, a
conjunction or a preposition) inside the title: not its first, nor the
first after a colon or dash, nor its last. A word with a capital anywhere
in it is left as written ("BBQ", "iPad", "McGee"). A title is suggested
when that changes a word after its first; its first alone may be how it's
styled ("plenty", "bills Pie").

~~A title is looked at when a word after its first is four letters or
more and all lower case, as the spec has it.~~ *Ray, 2026-12-07, shown
"Ready or not!" and "Well fed 2" passed by: "it should really evaluate
prepositions and articles vs nouns and verbs and such. Well Fed is very
different than Ready or Not".* So it goes by the kind of word, not its
length: "Well Fed 2", "Ready or Not!". Kind is read from SMALL, a list,
not worked out from the sentence: a word that's a preposition in one
title and an adverb in another is taken as the list has it. "Up", "down",
"out" and "off" are left out of it, since in cookbook titles they're
mostly the end of a verb ("Fired Up", "Shut Up and Eat"; *Claude's
choice*), and a SMALL word last in a title or a part is capitalised, as
its object would follow it ("What to Cook With"). A few other languages'
articles and conjunctions are in it too ("Cannelle et Vanille"), since a
title in French or Italian keeps them small inside.

**A subtitle's capitals** (kind ``subtitle_case``): the same, for the
subtitle. *Ray, 2026-12-07, asked whether subtitles go to title case:
"Probably better articles and such interior should remain lower."* Open
Library sends many in a catalogue's lower case ("a meat-smoking
manifesto"), so a change to a subtitle's first word is enough to suggest
it (*Claude's choice*), as it isn't for a title. A subtitle's suggestion carries the
subtitle where a title's carries the title (``title_now`` and ``title`` in
its proposal), and accepting it changes the subtitle.

**A lost apostrophe** (kind ``title_apostrophe``): a word ending in "s"
whose rest is a name of one of the book's authors, straight before a
capitalised word: "Walkers" on a book by Danielle Walker. The spec called
this a flag. Flags hang on recipes (models/flags.py), and a suggestion
carries the corrected title, so it's one of these instead.

Books only, and only those anyone can see: a private collection's title
never reaches the queue, and a website's or a magazine's name is often
lower case on purpose.

What these can't see: a title run together ("Everydaycook"); a title in
another language, where sentence case is right and the suggestion is
simply dismissed; a possessive of a name that isn't an author's.
"""

import re
import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import visibility
from openlarder.models import Author, Source, SourceCredit, Suggestion

MODEL = "rules"
# v2: words by kind, not length, and subtitles (2026-12-07).
VERSION = "title-rules-v2"
CASE = "title_case"
APOSTROPHE = "title_apostrophe"
SUBTITLE = "subtitle_case"
KINDS = (CASE, APOSTROPHE, SUBTITLE)
# What a moderator may accept a page of at once (routers/suggestions.py).
CAPITALS = (CASE, SUBTITLE)


def field(kind: str) -> str:
    """The source's column a kind of suggestion changes."""
    return "subtitle" if kind == SUBTITLE else "title"


# Left small inside a title: articles, conjunctions and prepositions, of
# any length, as Chicago has them; and a few of French's, Spanish's,
# Italian's and German's. Not "up", "down", "out", "off" (the docstring
# says why), nor "like", "past" or "near", which are as often not.
SMALL = frozenset(
    "a an the and but or nor for so yet as at by in of on to via per vs versus"
    " with from into onto over than about above across after against along"
    " amid among around before behind below beneath beside besides between"
    " beyond despite during except inside outside since through throughout"
    " till toward towards under underneath unlike until upon within without"
    " et de du des la le les y e di del della und".split()
)

# Letters, with an apostrophe inside ("cook's") if there is one.
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
ARTICLES = frozenset({"a", "an", "the"})
# A hyphen, and the next part of the word.
_COMPOUND_START = re.compile(r"-[^\W\d_]")
# What a new part of a title follows: "Jerusalem: a cookbook".
_BREAK = re.compile(r"[:—–]|\s-\s")


def _words(title: str) -> list[tuple[re.Match[str], bool]]:
    """Each word and whether it begins the title or a part of it. A word
    straight after a digit isn't one: the "nd" of "2nd"."""
    found = []
    end = 0
    for match in WORD.finditer(title):
        if match.start() and title[match.start() - 1].isdigit():
            continue
        begins = not found or bool(_BREAK.search(title[end : match.start()]))
        found.append((match, begins))
        end = match.end()
    return found


def _ends(words: list[tuple[re.Match[str], bool]], title: str) -> list[bool]:
    """For each word, whether it ends the title or a part of it."""
    if not words:
        return []
    starts = [m.start() for m, _ in words[1:]] + [len(title)]
    return [
        nxt == len(title)
        and not WORD.search(title[m.end() :])
        or bool(_BREAK.search(title[m.end() : nxt]))
        for (m, _), nxt in zip(words, starts, strict=True)
    ]


def _lower(word: str) -> bool:
    return word.replace("'", "").replace("’", "").islower()


def in_title_case(title: str, subtitle: bool = False) -> str | None:
    """The title in title case, if it looks to be in sentence case; None if
    it doesn't, or if that would change nothing. subtitle: a change to its
    first word is enough to say so."""
    words = _words(title)
    out, at, changed = [], 0, set()
    before = ""
    for i, ((match, begins), ends) in enumerate(zip(words, _ends(words, title), strict=True)):
        word = match.group()
        out.append(title[at : match.start()])
        small = (
            word in SMALL
            and not begins
            and not ends
            # The first part of a hyphenated word: "On-the-Go".
            and not (
                _COMPOUND_START.match(title, match.end())
                and not title[: match.start()].endswith("-")
            )
            # After an article it's a noun: "from the Inside Out".
            and before.casefold() not in ARTICLES
        )
        before = word if title[match.end() : match.end() + 1] in (" ", "") else ""
        keep = not _lower(word) or small
        out.append(word if keep else word[0].upper() + word[1:])
        if not keep:
            changed.add(i)
        at = match.end()
    out.append(title[at:])
    if not changed - ({0} if not subtitle else set()):
        return None
    return "".join(out)


def with_apostrophe(title: str, authors: Iterable[str]) -> str | None:
    """The title with the apostrophe an author's name looks to have lost,
    or None: "Danielle Walkers Healthy in a Hurry", by Danielle Walker."""
    names = {part.casefold() for name in authors for part in WORD.findall(name) if len(part) >= 3}
    words = [m for m, _ in _words(title)]
    mark = "’" if "’" in title else "'"
    for here, after in zip(words, words[1:], strict=False):
        word = here.group()
        if (
            word.endswith("s")
            and "'" not in word
            and "’" not in word
            and word[:-1].casefold() in names
            # "Williams" by Chris Williams is the name itself.
            and word.casefold() not in names
            and after.group()[0].isupper()
            and title[here.end() : after.start()].isspace()
        ):
            return title[: here.end() - 1] + mark + "s" + title[here.end() :]
    return None


def _reason(kind: str) -> str:
    if kind == CASE:
        return "The title looks to be in sentence case."
    if kind == SUBTITLE:
        return "The subtitle looks to be in sentence case."
    return "A word of the title is an author's name with an “s” and no apostrophe."


async def sweep(session: AsyncSession, only: Sequence[uuid.UUID] | None = None) -> int:
    """Add a suggestion for each public book's title these rules would
    change (only: just these sources); how many were new. A change already
    accepted or dismissed for a book isn't suggested again. The caller
    commits."""
    books = select(Source.id, Source.title, Source.subtitle).where(
        Source.kind == "book", visibility.sources_seen_by(None)
    )
    if only is not None:
        books = books.where(Source.id.in_(only))
    found = (await session.execute(books)).all()
    titles = {source_id: title for source_id, title, _ in found}
    subtitles = {source_id: sub for source_id, _, sub in found if sub}
    if not titles:
        return 0
    credited: dict[uuid.UUID, list[str]] = {}
    for source_id, as_printed, name in await session.execute(
        select(SourceCredit.source_id, SourceCredit.credited_as, Author.name)
        .join(Author, Author.id == SourceCredit.author_id)
        .where(SourceCredit.source_id.in_(titles))
    ):
        credited.setdefault(source_id, []).extend(n for n in (as_printed, name) if n)
    decided = {
        (kind, p.get("source_id"), p.get("title"))
        for kind, p in await session.execute(
            select(Suggestion.kind, Suggestion.proposal).where(
                Suggestion.kind.in_(KINDS), Suggestion.status != "open"
            )
        )
        if isinstance(p, dict)
    }
    new = 0
    for source_id, title in titles.items():
        subtitle = subtitles.get(source_id)
        for kind, now, proposed in (
            (CASE, title, in_title_case(title)),
            (APOSTROPHE, title, with_apostrophe(title, credited.get(source_id, ()))),
            (SUBTITLE, subtitle, in_title_case(subtitle, subtitle=True) if subtitle else None),
        ):
            if proposed is None or (kind, str(source_id), proposed) in decided:
                continue
            result = await session.execute(
                insert(Suggestion)
                .values(
                    kind=kind,
                    target={"source_id": str(source_id)},
                    proposal={"source_id": str(source_id), "title_now": now, "title": proposed},
                    reason=_reason(kind),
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
