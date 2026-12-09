"""The live index: what the search box shows while someone types.

*Ray's redesign spec, 2026-12-08, section 2.7.* A back-of-the-book index of
the catalog for the letters typed so far: head terms, each with a few
recipes under it, their book and page. For the site's own pages. It's in
the schema so the privacy sweep reaches it (tests/test_privacy.py reads the
routes from there), and its shape may change with the page that uses it.

What's typed is looked for, ignoring case, anywhere in three things:

- **an ingredient's name**: the head term is the ingredient, and under it
  the recipes matched to it (not to what's under it in the hierarchy, as on
  the ingredient's own page);
- **a recipe's title**: the head term is the word, or run of words, the
  letters fall in, and under it the titles with that word;
- **a source's title**: the head term is the source, and under it a few of
  its recipes.

A word that is an ingredient's name, or its plain plural, goes under the
ingredient, titles first. An entry's label is its title turned round the
term, as an index does: "Lemon Curd" under Lemon is "Curd". Only a title
that begins or ends with the term is turned (the spec: "Do not
over-engineer the inversion"), and not one left ending in "with" or "and":
the rest show whole.

Head terms come in order of how well they match (the term is what was
typed; begins with it; has a word beginning with it; has it inside), then
by how many recipes they have. At most PER_GROUP entries a term, and
`limit` in all.

`total` is the recipes found any of the three ways. It is not the count
the search page gives for the same text, which reads titles only.

What it doesn't do: an ingredient's other names (aliases) aren't read, and
the head terms from titles are worked out from at most TITLES_READ of the
matching titles, those with a word beginning with the text first. With two
letters that can be a sample.

Timed 2026-12-09 on a made-up catalog of the live one's size (20,000
recipes, 3,030 ingredients, 180,000 options), signed out, nothing kept:
three letters 60 to 105 ms; two letters that are in nearly every recipe
("ch", "le") 120 to 155 ms, against the spec's 150; nothing found, 20 to
30. A third of the worst case is counting and ordering the recipes of the
ingredients chosen.

Only what the viewer may see (visibility.py). Answers are kept a minute,
each viewer's their own and the signed-out's together, so something hidden
since can stay listed here that long. The site's pages aren't counted by
the API's limits (ratelimit.py), so this has its own: PER_MINUTE requests
an address.
"""

import re
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import case, func, or_, select

from openlarder import ratelimit, title_order, usage, visibility
from openlarder.auth import Viewer
from openlarder.db import Session
from openlarder.models import Ingredient, IngredientOption, Recipe, RecipeLocation, Source
from openlarder.routers.ingredients import contains_pattern

router = APIRouter(prefix="/api/search", tags=["search"])

MIN_LETTERS = 2
MAX_LETTERS = 80
LIMIT = 14
MAX_LIMIT = 30
PER_GROUP = 6
# A source's own recipes aren't what was typed: a taste of them.
PER_SOURCE = 3
# Matching titles read to work the head terms out. 1,000, not all: two
# letters can be in half the catalog's titles.
TITLES_READ = 1000
# Ingredients and sources that can each become a head term.
TERMS_READ = 8
KEEP_SECONDS = 60
KEPT_MAX = 512
# Typing asks about seven times a second at the very most (the page waits
# 150ms after a key); 120 a minute is a fast typist's whole minute.
PER_MINUTE = 120

TermKind = Literal["ingredient", "word", "book"]


class Entry(BaseModel):
    recipe_id: uuid.UUID
    label: str
    source_title: str
    page: str | None = None


class Group(BaseModel):
    term: str
    term_kind: TermKind
    # The ingredient or the source, for a link to its own page; a word has
    # none.
    id: uuid.UUID | None = None
    # How many recipes the term has, of which `entries` are the first.
    recipes: int
    entries: list[Entry]


class Index(BaseModel):
    groups: list[Group]
    total: int


@dataclass(frozen=True)
class Titled:
    """A recipe as the index reads it."""

    recipe_id: uuid.UUID
    title: str
    source_title: str


@dataclass
class Term:
    """A head term being gathered: its recipes in order, each once."""

    term: str
    kind: TermKind
    id: uuid.UUID | None = None
    recipes: int = 0
    labelled: dict[uuid.UUID, tuple[str, str]] = field(default_factory=dict)

    def add(self, recipe: Titled, label: str) -> None:
        self.labelled.setdefault(recipe.recipe_id, (label, recipe.source_title))


_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
# What a label isn't left ending in: "Chicken with" for "Chicken with Lemon".
_DANGLING = {"with", "and", "in", "of", "on", "for", "the", "a", "an", "&", "or", "à", "la"}
_EDGES = " \t,;:–—-()"


def tidy(typed: str) -> str:
    return " ".join(typed.split())[:MAX_LETTERS]


def span(title: str, typed: str) -> tuple[int, int] | None:
    """Where in the title the head term is: the whole words the typed text
    falls in, at the first place it begins a word, or else the first place
    it is at all. None when it isn't in the title."""
    low, want = title.casefold(), typed.casefold()
    if len(low) != len(title):
        # A letter whose lower case is longer (rare): places wouldn't line up.
        low = title.lower()
    words = [(m.start(), m.end()) for m in _WORD.finditer(title)]
    found: tuple[int, int] | None = None
    at = low.find(want)
    while at != -1:
        end = at + len(want)
        covering = [(s, e) for s, e in words if s < end and e > at]
        if covering:
            here = (covering[0][0], covering[-1][1])
            if here[0] == at:
                return here
            found = found or here
        at = low.find(want, at + 1)
    return found


def label(title: str, start: int, end: int) -> str:
    """The title turned round the term at [start, end): the rest, when the
    term begins or ends it; the whole title otherwise."""
    before, after = title[:start].strip(_EDGES), title[end:].strip(_EDGES)
    if before and after:
        return title
    rest = before or after
    if not rest:
        return title
    words = rest.split()
    if before and words[-1].casefold() in _DANGLING:
        return title
    return rest


def label_under(title: str, term: str) -> str:
    """A title under a term it may not have: turned when it begins or ends
    with the term or its plain plural, whole otherwise."""
    low = title.casefold()
    for form in (term.casefold() + "s", term.casefold()):
        for at in (0, len(low) - len(form)):
            if at < 0 or low[at : at + len(form)] != form:
                continue
            end = at + len(form)
            # Whole words only: "Lemongrass Broth" doesn't begin with Lemon.
            if (at == 0 or not low[at - 1].isalnum()) and (
                end == len(low) or not low[end].isalnum()
            ):
                return label(title, at, end)
    return title


def quality(term: str, typed: str) -> int:
    """How well a head term matches: 0 it is what was typed, 1 it begins
    with it, 2 a word of it does, 3 it's inside one."""
    low, want = term.casefold(), typed.casefold()
    if low == want:
        return 0
    if low.startswith(want):
        return 1
    if any(low.startswith(want, m.start()) for m in _WORD.finditer(low)):
        return 2
    return 3


def _named(text: str) -> str:
    """A head term from a title's words, as an index prints one."""
    return text[:1].upper() + text[1:]


def gather(
    typed: str,
    titles: Sequence[Titled],
    ingredients: Sequence[tuple[uuid.UUID, str, int, Sequence[Titled]]],
    sources: Sequence[tuple[uuid.UUID, str, int, Sequence[Titled]]],
    limit: int = LIMIT,
) -> list[Term]:
    """The head terms for what was typed, in order, cut to `limit` entries.

    `titles` are the recipes whose titles have the text; `ingredients` and
    `sources` those whose names do, each (id, name, how many recipes, its
    first recipes)."""
    terms: dict[str, Term] = {}
    for ingredient_id, name, count, _ in ingredients:
        terms[name.casefold()] = Term(name, "ingredient", ingredient_id, count)
    for source_id, title, count, _ in sources:
        terms.setdefault(title.casefold(), Term(title, "book", source_id, count))

    words: dict[str, Term] = {}
    for recipe in titles:
        found = span(recipe.title, typed)
        if found is None:
            continue
        text = recipe.title[found[0] : found[1]]
        key = text.casefold()
        # Under the ingredient of that name, or of its plain plural or
        # singular: one "Lemon", not "Lemon" and "Lemons".
        home = next(
            (
                terms[k]
                for k in (key, key.removesuffix("s"), key + "s")
                if k in terms and terms[k].kind == "ingredient"
            ),
            None,
        )
        if home is None:
            home = words.setdefault(key, Term(_named(text), "word"))
        home.add(recipe, label(recipe.title, *found))
    # A word and its plural are one term, under the shorter.
    for key in sorted(words, key=len):
        if key.endswith("s") and key[:-1] in words and key in words:
            plural = words.pop(key)
            for recipe_id, entry in plural.labelled.items():
                words[key[:-1]].labelled.setdefault(recipe_id, entry)
    for key, word in words.items():
        word.recipes = len(word.labelled)
        if key in terms:
            # A source named for the word ("Plenty"): its own term stays.
            key = f"{key}\x00word"
        terms[key] = word

    for _, name, _, recipes in ingredients:
        term = terms[name.casefold()]
        for recipe in recipes:
            term.add(recipe, label_under(recipe.title, name))
        term.recipes = max(term.recipes, len(term.labelled))
    for source_id, title, _, recipes in sources:
        term = terms[title.casefold()]
        if term.id == source_id:
            for recipe in recipes:
                term.add(recipe, recipe.title)

    ordered = sorted(
        (t for t in terms.values() if t.labelled),
        key=lambda t: (quality(t.term, typed), -t.recipes, t.term.casefold()),
    )
    out, left = [], limit
    for term in ordered:
        if left <= 0:
            break
        most = min(PER_SOURCE if term.kind == "book" else PER_GROUP, left)
        term.labelled = dict(list(term.labelled.items())[:most])
        left -= len(term.labelled)
        out.append(term)
    return out


# (text, limit, viewer) -> (when it was worked out, the answer).
_kept: dict[tuple[str, int, uuid.UUID | None], tuple[float, Index]] = {}


def reset() -> None:
    """Forget what's kept (tests)."""
    _kept.clear()


def _now() -> float:
    return time.monotonic()


def _keep(key: tuple[str, int, uuid.UUID | None], index: Index) -> None:
    now = _now()
    if len(_kept) >= KEPT_MAX:
        for old, (at, _) in list(_kept.items()):
            if now - at >= KEEP_SECONDS:
                del _kept[old]
        if len(_kept) >= KEPT_MAX:
            _kept.clear()
    _kept[key] = (now, index)


def _rank(column, typed: str):
    """In SQL, as `quality` orders: a name beginning with the text, then
    one with a word beginning with it, then the rest."""
    escaped = re.escape(typed)
    return case(
        (func.lower(column) == typed.lower(), 0),
        (column.op("~*")("^" + escaped), 1),
        (column.op("~*")(r"\m" + escaped), 2),
        else_=3,
    )


async def _firsts(session: Session, owner, viewer, owner_ids: Sequence[uuid.UUID], per: int):
    """For each ingredient or source in `owner_ids`: how many recipes the
    viewer sees of it, and the first `per` by title. `owner` is
    IngredientOption.ingredient_id or Recipe.source_id."""
    base = select(owner.label("owner"), Recipe.id.label("recipe_id")).select_from(Recipe)
    if owner is not Recipe.source_id:
        base = base.join(IngredientOption, IngredientOption.recipe_id == Recipe.id)
    uses = (
        base.where(owner.in_(owner_ids), visibility.recipes_seen_by(viewer)).distinct().subquery()
    )
    numbered = (
        select(
            uses.c.owner,
            Recipe.id,
            Recipe.title,
            Source.title.label("source_title"),
            func.count().over(partition_by=uses.c.owner).label("recipes"),
            func.row_number()
            .over(partition_by=uses.c.owner, order_by=(title_order.key(Recipe.title), Recipe.id))
            .label("place"),
        )
        .join(Recipe, Recipe.id == uses.c.recipe_id)
        .join(Source, Source.id == Recipe.source_id)
        .subquery()
    )
    counts: dict[uuid.UUID, int] = {}
    firsts: dict[uuid.UUID, list[Titled]] = {}
    for owner_id, recipe_id, title, source_title, recipes, _ in await session.execute(
        select(numbered).where(numbered.c.place <= per).order_by(numbered.c.owner, numbered.c.place)
    ):
        counts[owner_id] = recipes
        firsts.setdefault(owner_id, []).append(Titled(recipe_id, title, source_title))
    return counts, firsts


async def _index(session: Session, viewer, typed: str, limit: int) -> Index:
    pattern = contains_pattern(typed)
    seen = visibility.recipes_seen_by(viewer)

    titles = [
        Titled(*row)
        for row in await session.execute(
            select(Recipe.id, Recipe.title, Source.title)
            .join(Source, Source.id == Recipe.source_id)
            .where(Recipe.title.ilike(pattern), seen)
            .order_by(
                case((Recipe.title.op("~*")(r"\m" + re.escape(typed)), 0), else_=1),
                title_order.key(Recipe.title),
                Recipe.id,
            )
            .limit(TITLES_READ)
        )
    ]

    # Counted by the recipes the viewer sees, so an ingredient only hidden
    # recipes use isn't a term at all.
    uses = func.count(IngredientOption.recipe_id.distinct())
    named = (
        await session.execute(
            select(Ingredient.id, Ingredient.name)
            .join(IngredientOption, IngredientOption.ingredient_id == Ingredient.id)
            .where(Ingredient.name.ilike(pattern), visibility.options_seen_by(viewer))
            .group_by(Ingredient.id)
            .order_by(_rank(Ingredient.name, typed), uses.desc(), Ingredient.name)
            .limit(TERMS_READ)
        )
    ).all()
    counts, firsts = (
        await _firsts(
            session, IngredientOption.ingredient_id, viewer, [i for i, _ in named], PER_GROUP
        )
        if named
        else ({}, {})
    )
    ingredients = [(i, name, counts.get(i, 0), firsts.get(i, [])) for i, name in named]

    shelved = (
        await session.execute(
            select(Source.id, Source.title)
            .where(Source.title.ilike(pattern), visibility.sources_seen_by(viewer))
            .order_by(_rank(Source.title, typed), title_order.key(Source.title), Source.id)
            .limit(TERMS_READ)
        )
    ).all()
    counts, firsts = (
        await _firsts(session, Recipe.source_id, viewer, [s for s, _ in shelved], PER_SOURCE)
        if shelved
        else ({}, {})
    )
    sources = [(s, title, counts.get(s, 0), firsts.get(s, [])) for s, title in shelved]

    terms = gather(typed, titles, ingredients, sources, limit)

    total = await session.scalar(
        select(func.count())
        .select_from(Recipe)
        .where(
            seen,
            or_(
                Recipe.title.ilike(pattern),
                Recipe.id.in_(
                    select(IngredientOption.recipe_id)
                    .join(Ingredient, Ingredient.id == IngredientOption.ingredient_id)
                    .where(Ingredient.name.ilike(pattern))
                ),
                Recipe.source_id.in_(
                    select(Source.id).where(
                        Source.title.ilike(pattern), visibility.sources_seen_by(viewer)
                    )
                ),
            ),
        )
    )

    shown = [recipe_id for term in terms for recipe_id in term.labelled]
    pages: dict[uuid.UUID, str] = {}
    if shown:
        for recipe_id, page in await session.execute(
            select(RecipeLocation.recipe_id, RecipeLocation.page)
            .where(RecipeLocation.recipe_id.in_(shown), RecipeLocation.page.is_not(None))
            .order_by(RecipeLocation.page)
        ):
            pages.setdefault(recipe_id, page)
    return Index(
        groups=[
            Group(
                term=term.term,
                term_kind=term.kind,
                id=term.id,
                recipes=term.recipes,
                entries=[
                    Entry(
                        recipe_id=recipe_id,
                        label=text,
                        source_title=source_title,
                        page=pages.get(recipe_id),
                    )
                    for recipe_id, (text, source_title) in term.labelled.items()
                ],
            )
            for term in terms
        ],
        total=total or 0,
    )


@router.get("/index", response_model=Index)
async def live_index(
    request: Request,
    session: Session,
    viewer: Viewer,
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = LIMIT,
) -> Index:
    """The index for the letters typed so far (the module's docstring).
    Under MIN_LETTERS letters it's empty."""
    allowed, _, wait = ratelimit.take(
        f"index:{usage.pseudonym(ratelimit.address(request))}", PER_MINUTE
    )
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many at once. The search still works.",
            headers={"Retry-After": str(max(1, round(wait))), "Cache-Control": "no-store"},
        )
    typed = tidy(q)
    if len(typed) < MIN_LETTERS:
        return Index(groups=[], total=0)
    key = (typed.casefold(), limit, viewer.id if viewer else None)
    kept = _kept.get(key)
    if kept and _now() - kept[0] < KEEP_SECONDS:
        return kept[1]
    index = await _index(session, viewer, typed, limit)
    _keep(key, index)
    return index
