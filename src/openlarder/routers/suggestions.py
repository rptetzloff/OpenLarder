"""The admin queue of what local models suggest (SCOPING.md, LLM-assisted
data processing): merging two ingredients, putting one under another, or
tagging a recipe.

n8n adds them; an admin accepts or dismisses each here. Accepting runs the
same merge or set-parent as doing it by hand on the ingredient's page, so
its checks apply. A suggestion naming an ingredient the admin can't see is
left out, as everywhere else: n8n read public data, but an ingredient can
come to be used only by a private collection since. One naming an
ingredient that has gone (merged or deleted since) can only be dismissed.
A tag suggestion is the same for its recipe: hidden if the recipe has come
to be private, dismissable only if the recipe or the tag has gone; accepting
tags the recipe, as "Edit tags" would. An allergen suggestion (allergen_rules.py,
or n8n) is the same for its ingredient; accepting records the allergen on it,
as its page would, and likely ones can be accepted a page at a time.

A title suggestion (title_rules.py) names a book and the title proposed for
it; a subtitle's, the subtitle. Accepting changes it, as the moderator's edit. It's hidden when
the book can't be seen by anyone signed out (the rules only read public
books, but one can be hidden since), and can only be dismissed when the
book has gone or its title (or subtitle) has changed since it was suggested.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import Float, Text, case, cast, func, literal_column, select

from openlarder import (
    allergen_rules,
    allergens,
    edition_covers,
    equipment_rules,
    history,
    ingredients,
    isbn,
    isbndb,
    isbndb_authors,
    isbndb_editions,
    isbndb_subjects,
    isbndb_titles,
    name_families,
    needs,
    tagging,
    title_rules,
    visibility,
)
from openlarder import equipment as kit
from openlarder.auth import AdminUser, ModeratorUser, SameOrigin
from openlarder.db import Session
from openlarder.models import (
    Edition,
    Equipment,
    EquipmentOption,
    Ingredient,
    IngredientAllergen,
    IngredientOption,
    IsbndbRecord,
    Recipe,
    RecipeTag,
    Source,
    SourceTag,
    Suggestion,
    Tag,
    User,
)
from openlarder.routers.covers import Hardcover

router = APIRouter(prefix="/api/suggestions", tags=["suggestions"])
PAGE = 50
# What accepting can do; line fixes wait for Workflow 3 and a page of their own.
# In place of ISBNdb's title, to anything but the site's own pages.
WITHHELD = "(ISBNdb's title: shown on the site only)"
WITHHELD_NAME = "(ISBNdb's name: shown on the site only)"
WITHHELD_SUBJECT = "(ISBNdb's subject: shown on the site only)"
# A book's title, by the rules or from ISBNdb.
TITLE_KINDS = (*title_rules.KINDS, isbndb_titles.KIND)
ACTIONABLE = {
    "merge",
    "parent",
    "tag",
    "allergen",
    *TITLE_KINDS,
    equipment_rules.KIND,
    isbndb_authors.KIND,
    isbndb_editions.KIND,
    isbndb_subjects.KIND,
}
Kind = Literal[
    "merge",
    "parent",
    "line_fix",
    "tag",
    "allergen",
    "title_case",
    "title_apostrophe",
    "subtitle_case",
    "isbndb_title",
    "isbndb_author",
    "isbndb_edition",
    "isbndb_tag",
    "equipment",
]


class Side(BaseModel):
    id: uuid.UUID | None
    # The name now, or the model's if the ingredient has gone.
    name: str
    recipes: int
    exists: bool


class RecipeRef(BaseModel):
    id: uuid.UUID
    # Its title now, or the model's if it has gone.
    title: str
    chapter: str | None = None
    source_id: uuid.UUID | None = None
    source_title: str | None = None
    exists: bool


class TagRef(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    exists: bool
    # The recipe has it already, its own or its source's.
    already: bool = False


class AllergenRef(BaseModel):
    key: str
    label: str
    # What's suggested: contains or may_contain.
    status: str
    # The ingredient records something about it already, or inherits it.
    already: bool = False
    exists: bool = True


class TitleRef(BaseModel):
    source_id: uuid.UUID
    # The title when it was suggested, and the one proposed.
    was: str
    proposed: str
    # The source is still there, and still has the title it had.
    exists: bool
    unchanged: bool
    # The book's title now, for a subtitle's suggestion, whose was and
    # proposed are its subtitle; None if the book has gone.
    book: str | None = None


class AuthorRef(BaseModel):
    source_id: uuid.UUID
    # The name ISBNdb gives, to the site's own pages only.
    name: str
    # The book's title now; None if it has gone.
    book: str | None = None
    exists: bool
    # ISBNdb still names them, and the book's credits still don't.
    missing: bool


class EditionRef(BaseModel):
    source_id: uuid.UUID
    # The ISBN-13 ISBNdb lists, and how it says it's bound.
    isbn13: str
    # The book's title now; None if it has gone.
    book: str | None = None
    exists: bool
    # Not an edition here yet, of this book or another.
    missing: bool


class BookTagRef(BaseModel):
    source_id: uuid.UUID
    # The book's title now; None if it has gone.
    book: str | None = None
    exists: bool
    # The tag: its kind and name now, or none if it has gone.
    tag_id: uuid.UUID
    kind: str | None = None
    name: str | None = None
    # The subjects ISBNdb files the book under that name it, to the site's
    # own pages only.
    subjects: list[str]
    # The book isn't tagged with it yet.
    missing: bool


class EquipmentRef(BaseModel):
    id: uuid.UUID
    # Its name now, or the one it had when it was suggested, if it has gone.
    name: str
    # Still in the list, and not marked as any kitchen's since.
    exists: bool
    # The recipe needs it already, or something that counts as it.
    already: bool = False
    # Suggested because of the recipe's source (its title, or a tag of
    # it): how many other open suggestions are of the same thing for the
    # same source's recipes, to accept with this one. Whatever each one's
    # own reason: in a book about slow cookers, "Slow Cooker Beans" says it
    # of itself, and is one of the book's all the same.
    others_in_source: int = 0


class FamilyRef(BaseModel):
    # The family's head ("Cheese"): its name now, or the one it had when
    # this was suggested, if it has gone.
    id: uuid.UUID
    name: str
    # How many other open suggestions are of the same family, to accept
    # with this one.
    others: int = 0


class SuggestionOut(BaseModel):
    id: uuid.UUID
    kind: str
    # merge: "same"; parent: "a_under_b" or "b_under_a".
    decision: str | None
    # merge: which name the model would keep.
    keep: Literal["a", "b"] | None
    a: Side | None
    b: Side | None
    # tag: the recipe, and the tag for it.
    recipe: RecipeRef | None = None
    tag: TagRef | None = None
    # allergen: the ingredient (as a), and the allergen for it.
    allergen: AllergenRef | None = None
    # title_case, title_apostrophe: the book and the title proposed;
    # subtitle_case: the subtitle, in the same fields.
    title: TitleRef | None = None
    # isbndb_author: the book, and the name ISBNdb gives it that ours don't.
    author: AuthorRef | None = None
    # isbndb_edition: the book, and a printed ISBN ISBNdb lists for it.
    edition: EditionRef | None = None
    # isbndb_tag: the book, and a cuisine or diet ISBNdb's subjects name.
    book_tag: BookTagRef | None = None
    # equipment: the recipe (as recipe), and the thing it probably needs.
    equipment: EquipmentRef | None = None
    # parent, from names (name_families.py): the family it is one of.
    family: FamilyRef | None = None
    reason: str | None
    similarity: float | None
    # merge-v2 on: the model's word for how sure it is. A 12B model asked
    # for a number said 1 to nearly everything (merge-v1), so that's kept
    # but not shown.
    certainty: Literal["certain", "likely"] | None
    confidence: float | None
    model: str
    prompt_version: str
    status: str
    created_at: datetime
    decided_at: datetime | None
    # False when an ingredient has gone, or for a kind this page can't act on.
    actionable: bool


class SuggestionPage(BaseModel):
    suggestions: list[SuggestionOut]
    open_by_kind: dict[str, int]
    total: int


class Accept(BaseModel):
    # merge only: the name to keep, if not the model's.
    keep: Literal["a", "b"] | None = None


def _ids(row: Suggestion) -> tuple[uuid.UUID, uuid.UUID] | None:
    """The two ingredients, from the proposal (which says which is a and
    which b); None if it doesn't name two."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    try:
        return uuid.UUID(str(p["a_id"])), uuid.UUID(str(p["b_id"]))
    except (KeyError, ValueError):
        return None


def _tag_target(row: Suggestion) -> tuple[uuid.UUID, uuid.UUID] | None:
    """A tag suggestion's recipe and tag; None if it doesn't name both."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != "tag":
        return None
    try:
        return uuid.UUID(str(p["recipe_id"])), uuid.UUID(str(p["tag_id"]))
    except (KeyError, ValueError):
        return None


def _allergen_target(row: Suggestion) -> tuple[uuid.UUID, str, str] | None:
    """An allergen suggestion's ingredient, allergen and status; None if it
    doesn't name them."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != "allergen":
        return None
    try:
        wanted = str(p["status"])
        if wanted not in ("contains", "may_contain"):
            return None
        return uuid.UUID(str(p["ingredient_id"])), str(p["allergen"]), wanted
    except (KeyError, ValueError):
        return None


def _title_target(row: Suggestion) -> tuple[uuid.UUID, str, str] | None:
    """A title suggestion's source, the title it had and the one proposed;
    None if it doesn't name them."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind not in TITLE_KINDS:
        return None
    try:
        if row.kind == isbndb_titles.KIND:
            # Title and subtitle together: ISBNdb's may split them otherwise.
            return (
                uuid.UUID(str(p["source_id"])),
                _joined(p["title_now"], p.get("subtitle_now")),
                _joined(p["title"], p.get("subtitle")),
            )
        return uuid.UUID(str(p["source_id"])), str(p["title_now"]), str(p["title"])
    except (KeyError, ValueError):
        return None


def _author_target(row: Suggestion) -> tuple[uuid.UUID, str, uuid.UUID] | None:
    """An ISBNdb author suggestion's book, name and the edition whose
    record gave it; None if it doesn't name them."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != isbndb_authors.KIND:
        return None
    try:
        return uuid.UUID(str(p["source_id"])), str(p["name"]), uuid.UUID(str(p["edition_id"]))
    except (KeyError, ValueError):
        return None


def _edition_target(row: Suggestion) -> tuple[uuid.UUID, str] | None:
    """An ISBNdb edition suggestion's book and ISBN; None if it doesn't
    name them."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != isbndb_editions.KIND:
        return None
    try:
        return uuid.UUID(str(p["source_id"])), isbn.normalise(str(p["isbn13"]))
    except (KeyError, ValueError, isbn.InvalidIsbn):
        return None


def _book_tag_target(row: Suggestion) -> tuple[uuid.UUID, uuid.UUID] | None:
    """An ISBNdb tag suggestion's book and tag; None if it doesn't name
    both."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != isbndb_subjects.KIND:
        return None
    try:
        return uuid.UUID(str(p["source_id"])), uuid.UUID(str(p["tag_id"]))
    except (KeyError, ValueError):
        return None


def _of_book(row: Suggestion) -> tuple | None:
    """The book a title, author, edition or tag suggestion is of, first."""
    return (
        _title_target(row) or _author_target(row) or _edition_target(row) or _book_tag_target(row)
    )


def _joined(title: object, subtitle: object) -> str:
    return f"{title}: {subtitle}" if subtitle else str(title)


def _now_field(kind: str) -> str:
    """What of a book's title now a kind of suggestion was made against."""
    return "both" if kind == isbndb_titles.KIND else title_rules.field(kind)


def _equipment_target(row: Suggestion) -> tuple[uuid.UUID, uuid.UUID] | None:
    """An equipment suggestion's recipe and piece of equipment; None if it
    doesn't name both."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != equipment_rules.KIND:
        return None
    try:
        return uuid.UUID(str(p["recipe_id"])), uuid.UUID(str(p["equipment_id"]))
    except (KeyError, ValueError):
        return None


def _family(row: Suggestion) -> uuid.UUID | None:
    """The head of the family a "counts as" suggestion is one of, where
    the rules by name made it (name_families.py); None for any other."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    if row.kind != name_families.KIND or not p.get("family_id"):
        return None
    try:
        return uuid.UUID(str(p["family_id"]))
    except ValueError:
        return None


def _of_families(viewer: User):
    """The open suggestions that are one of a family, for this moderator:
    not one naming an ingredient hidden from them, which the queue doesn't
    show them either."""
    hidden = select(cast(Ingredient.id, Text)).where(~visibility.ingredients_seen_by(viewer))
    return select(Suggestion).where(
        Suggestion.kind == name_families.KIND,
        Suggestion.status == "open",
        Suggestion.proposal["family_id"].astext.is_not(None),
        Suggestion.proposal["a_id"].astext.not_in(hidden),
        Suggestion.proposal["b_id"].astext.not_in(hidden),
    )


def _named(row: Suggestion) -> list[uuid.UUID]:
    """The ingredients a suggestion names."""
    if ids := _ids(row):
        return list(ids)
    if t := _allergen_target(row):
        return [t[0]]
    return []


def _similarity():
    # n8n writes it as a string ("0.9888"); anything else sorts last.
    raw = Suggestion.proposal["similarity"].astext
    return case((raw.regexp_match(r"^[0-9]*\.?[0-9]+$"), func.cast(raw, Float)), else_=None)


def _certainty_rank():
    # Certain first, then likely, then those that don't say (merge-v1).
    return case(
        (Suggestion.proposal["certainty"].astext == "certain", 0),
        (Suggestion.proposal["certainty"].astext == "likely", 1),
        else_=2,
    )


def _hidden_ingredient_ids(viewer: User):
    """Ingredients that exist but this admin can't see."""
    return select(Ingredient.id).where(~visibility.ingredients_seen_by(viewer))


async def _visible(session, viewer: User, rows: list[Suggestion]) -> list[Suggestion]:
    named = {i for r in rows for i in _named(r)}
    hidden = (
        set(await session.scalars(_hidden_ingredient_ids(viewer).where(Ingredient.id.in_(named))))
        if named
        else set()
    )
    tagged = {t[0] for r in rows if (t := _tag_target(r))}
    hidden_recipes = (
        set(
            await session.scalars(
                select(Recipe.id).where(Recipe.id.in_(tagged), ~visibility.recipes_seen_by(viewer))
            )
        )
        if tagged
        else set()
    )
    titled = {t[0] for r in rows if (t := _of_book(r))}
    # Not the moderator's own view of it: a private collection is hidden
    # from moderators already, and a book waiting for review isn't one
    # the rules read. Asked as someone signed out, both stay out.
    hidden_sources = (
        set(
            await session.scalars(
                select(Source.id).where(Source.id.in_(titled), ~visibility.sources_seen_by(None))
            )
        )
        if titled
        else set()
    )
    # Equipment's, as titles': the rules read only what anyone can see, so
    # a recipe that's hidden now (its book made private, or sent back) is
    # out for everyone, a moderator who could see it included.
    needing = {t[0] for r in rows if (t := _equipment_target(r))}
    hidden_needing = (
        set(
            await session.scalars(
                select(Recipe.id).where(Recipe.id.in_(needing), ~visibility.recipes_seen_by(None))
            )
        )
        if needing
        else set()
    )
    return [
        r
        for r in rows
        if not (hidden & set(_named(r)))
        and not ((t := _tag_target(r)) and t[0] in hidden_recipes)
        and not ((s := _of_book(r)) and s[0] in hidden_sources)
        and not ((e := _equipment_target(r)) and e[0] in hidden_needing)
    ]


async def _out(session, viewer: User, rows: list[Suggestion]) -> list[SuggestionOut]:
    named = {i for r in rows for i in _named(r)}
    names = dict(
        (
            await session.execute(
                select(Ingredient.id, Ingredient.name).where(Ingredient.id.in_(named))
            )
        ).all()
    )
    uses = dict(
        (
            await session.execute(
                select(
                    IngredientOption.ingredient_id,
                    func.count(func.distinct(IngredientOption.recipe_id)),
                )
                .where(
                    IngredientOption.ingredient_id.in_(named),
                    visibility.options_seen_by(viewer),
                )
                .group_by(IngredientOption.ingredient_id)
            )
        ).all()
    )
    targets = {r.id: t for r in rows if (t := _tag_target(r))}
    kit_targets = {r.id: t for r in rows if (t := _equipment_target(r))}
    recipes = {
        rid: (title, chapter, sid, stitle)
        for rid, title, chapter, sid, stitle in await session.execute(
            select(Recipe.id, Recipe.title, Recipe.chapter, Source.id, Source.title)
            .join(Source, Source.id == Recipe.source_id)
            .where(Recipe.id.in_([t[0] for t in (*targets.values(), *kit_targets.values())]))
        )
    }
    kit_things = {
        e.id: e
        for e in await session.scalars(
            select(Equipment).where(Equipment.id.in_([t[1] for t in kit_targets.values()]))
        )
    }
    # How many each source-wide suggestion has beside it, by (source,
    # thing): one question for the page's rows.
    beside: dict[tuple[uuid.UUID, uuid.UUID], int] = {}
    source_wide = [
        r for r in rows if r.id in kit_targets and equipment_rules.of_its_source(r.reason)
    ]
    if source_wide:
        # Written once: said twice, each has its own parameter for the key,
        # and Postgres takes the two for different columns to group by.
        thing_id = literal_column("suggestions.proposal ->> 'equipment_id'")
        for source_id, equipment_id, n in await session.execute(
            _together()
            .with_only_columns(Recipe.source_id, thing_id, func.count())
            .where(thing_id.in_({str(kit_targets[r.id][1]) for r in source_wide}))
            .group_by(Recipe.source_id, thing_id)
        ):
            beside[source_id, uuid.UUID(equipment_id)] = n
    # The same for a family's: how many open ones each has, by its head.
    families = {r.id: f for r in rows if (f := _family(r))}
    in_family: dict[uuid.UUID, int] = {}
    heads: dict[uuid.UUID, str] = {}
    if families:
        head_id = literal_column("suggestions.proposal ->> 'family_id'")
        for family_id, n in await session.execute(
            _of_families(viewer)
            .with_only_columns(head_id, func.count())
            .where(head_id.in_({str(f) for f in families.values()}))
            .group_by(head_id)
        ):
            in_family[uuid.UUID(family_id)] = n
        heads = dict(
            (
                await session.execute(
                    select(Ingredient.id, Ingredient.name).where(
                        Ingredient.id.in_(set(families.values())),
                        visibility.ingredients_seen_by(viewer),
                    )
                )
            ).all()
        )
    tags = {
        t.id: t
        for t in await session.scalars(
            select(Tag).where(Tag.id.in_([t[1] for t in targets.values()]))
        )
    }
    labels = {a.key: a.label for a in await allergens.listed(session)}
    on_ingredients = {r.id: t for r in rows if (t := _allergen_target(r))}
    recorded = await allergens.recorded(
        session, list({t[0] for t in on_ingredients.values() if t[0] in names})
    )
    on_sources = {r.id: t for r in rows if (t := _title_target(r))}
    # Each source's title and subtitle, as they are now.
    titles_now = {
        source_id: {"title": title, "subtitle": subtitle, "both": _joined(title, subtitle)}
        for source_id, title, subtitle in (
            await session.execute(
                select(Source.id, Source.title, Source.subtitle).where(
                    Source.id.in_([t[0] for t in on_sources.values()])
                )
            )
        ).all()
    }
    on_books = {r.id: t for r in rows if (t := _author_target(r))}
    book_ids = list({t[0] for t in on_books.values()})
    books_now = (
        {
            i: title
            for i, title in await session.execute(
                select(Source.id, Source.title).where(Source.id.in_(book_ids))
            )
        }
        if book_ids
        else {}
    )
    credits_now = await isbndb_authors.ours_of(session, book_ids) if book_ids else {}
    records_now = (
        {
            rec.edition_id: rec
            for rec in await session.scalars(
                select(IsbndbRecord).where(
                    IsbndbRecord.edition_id.in_([t[2] for t in on_books.values()])
                )
            )
        }
        if on_books
        else {}
    )
    on_editions = {r.id: t for r in rows if (t := _edition_target(r))}
    edition_books = list({t[0] for t in on_editions.values()} - set(books_now))
    if edition_books:
        books_now.update(
            {
                i: title
                for i, title in await session.execute(
                    select(Source.id, Source.title).where(Source.id.in_(edition_books))
                )
            }
        )
    isbns_here = (
        set(
            await session.scalars(
                select(Edition.isbn13).where(
                    Edition.isbn13.in_([t[1] for t in on_editions.values()])
                )
            )
        )
        if on_editions
        else set()
    )
    on_tagged = {r.id: t for r in rows if (t := _book_tag_target(r))}
    tagged_books = list({t[0] for t in on_tagged.values()} - set(books_now))
    if tagged_books:
        books_now.update(
            {
                i: title
                for i, title in await session.execute(
                    select(Source.id, Source.title).where(Source.id.in_(tagged_books))
                )
            }
        )
    book_tags_now = (
        {
            t.id: t
            for t in await session.scalars(
                select(Tag).where(Tag.id.in_({t[1] for t in on_tagged.values()}))
            )
        }
        if on_tagged
        else {}
    )
    tagged_now = (
        set(
            (
                await session.execute(
                    select(SourceTag.source_id, SourceTag.tag_id).where(
                        SourceTag.source_id.in_({t[0] for t in on_tagged.values()})
                    )
                )
            ).all()
        )
        if on_tagged
        else set()
    )
    out = []
    for r in rows:
        p = r.proposal if isinstance(r.proposal, dict) else {}
        ids = _ids(r)
        if r.id in on_ingredients:
            ids = (on_ingredients[r.id][0],)
        sides = []
        for i, key in zip(ids or (), ("a_name", "b_name"), strict=False):
            sides.append(
                Side(
                    id=i,
                    name=names.get(i) or str(p.get(key) or "(unnamed)"),
                    recipes=uses.get(i, 0),
                    exists=i in names,
                )
            )
        a, b = (sides + [None, None])[:2]
        allergen_ref = None
        if r.id in on_ingredients:
            ingredient_id, key, wanted = on_ingredients[r.id]
            if a is not None and not a.exists:
                a.name = str(p.get("ingredient_name") or a.name)
            allergen_ref = AllergenRef(
                key=key,
                label=labels.get(key, key),
                status=wanted,
                already=key in recorded.get(ingredient_id, {}),
                exists=key in labels,
            )
        try:
            similarity = float(p["similarity"])
        except (KeyError, TypeError, ValueError):
            similarity = None
        keep = p.get("keep_name")
        certainty = p.get("certainty")
        recipe_ref = tag_ref = None
        if r.id in targets:
            rid, tid = targets[r.id]
            found = recipes.get(rid)
            recipe_ref = RecipeRef(
                id=rid,
                title=found[0] if found else str(p.get("recipe_title") or "(unnamed)"),
                chapter=found[1] if found else None,
                source_id=found[2] if found else None,
                source_title=found[3] if found else None,
                exists=found is not None,
            )
            tag = tags.get(tid)
            tag_ref = TagRef(
                id=tid,
                kind=str(tag.kind) if tag else str(p.get("tag_kind") or ""),
                name=tag.name if tag else str(p.get("tag_name") or "(unnamed)"),
                exists=tag is not None,
                already=bool(found and tag and await _has_tag(session, rid, tid)),
            )
        equipment_ref = None
        if r.id in kit_targets:
            rid, eid = kit_targets[r.id]
            found = recipes.get(rid)
            recipe_ref = RecipeRef(
                id=rid,
                title=found[0] if found else str(p.get("recipe_title") or "(unnamed)"),
                chapter=found[1] if found else None,
                source_id=found[2] if found else None,
                source_title=found[3] if found else None,
                exists=found is not None,
            )
            thing = kit_things.get(eid)
            equipment_ref = EquipmentRef(
                id=eid,
                name=thing.name if thing else str(p.get("equipment_name") or "(unnamed)"),
                exists=bool(thing and thing.listed and not thing.assumed),
                already=bool(found and thing and await _needs_already(session, rid, thing)),
                # Itself not counted; none once it's decided.
                others_in_source=max(0, beside.get((found[2], eid), 0) - 1)
                if found and r.status == "open" and equipment_rules.of_its_source(r.reason)
                else 0,
            )
        title_ref = None
        if r.id in on_sources:
            source_id, was, proposed = on_sources[r.id]
            # ISBNdb's, to the site's own pages only (isbndb.py).
            if r.kind == isbndb_titles.KIND and not isbndb.shown_to_site.get():
                proposed = WITHHELD
            title_ref = TitleRef(
                source_id=source_id,
                was=was,
                proposed=proposed,
                exists=source_id in titles_now,
                unchanged=source_id in titles_now
                and titles_now[source_id][_now_field(r.kind)] == was,
                book=titles_now[source_id]["title"] if source_id in titles_now else None,
            )
        author_ref = None
        if r.id in on_books:
            source_id, name, edition_id = on_books[r.id]
            record = records_now.get(edition_id)
            author_ref = AuthorRef(
                source_id=source_id,
                # ISBNdb's, to the site's own pages only (isbndb.py).
                name=name if isbndb.shown_to_site.get() else WITHHELD_NAME,
                book=books_now.get(source_id),
                exists=source_id in books_now,
                missing=source_id in books_now
                and record is not None
                and name in isbndb_authors.missing(credits_now[source_id], record.authors),
            )
        edition_ref = None
        if r.id in on_editions:
            source_id, isbn13 = on_editions[r.id]
            edition_ref = EditionRef(
                source_id=source_id,
                isbn13=isbn13,
                book=books_now.get(source_id),
                exists=source_id in books_now,
                missing=isbn13 not in isbns_here,
            )
        book_tag_ref = None
        if r.id in on_tagged:
            source_id, tag_id = on_tagged[r.id]
            tag = book_tags_now.get(tag_id)
            subjects = [str(x) for x in p.get("subjects") or []]
            book_tag_ref = BookTagRef(
                source_id=source_id,
                book=books_now.get(source_id),
                exists=source_id in books_now and tag is not None,
                tag_id=tag_id,
                kind=str(tag.kind) if tag else None,
                name=tag.name if tag else None,
                # ISBNdb's, to the site's own pages only (isbndb.py).
                subjects=subjects if isbndb.shown_to_site.get() else [WITHHELD_SUBJECT],
                missing=(source_id, tag_id) not in tagged_now,
            )
        out.append(
            SuggestionOut(
                id=r.id,
                kind=r.kind,
                decision=p.get("decision"),
                keep=keep if keep in ("a", "b") else None,
                a=a,
                b=b,
                reason=r.reason,
                similarity=similarity,
                certainty=certainty if certainty in ("certain", "likely") else None,
                confidence=r.confidence,
                model=r.model,
                prompt_version=r.prompt_version,
                status=r.status,
                created_at=r.created_at,
                decided_at=r.decided_at,
                recipe=recipe_ref,
                tag=tag_ref,
                allergen=allergen_ref,
                title=title_ref,
                author=author_ref,
                edition=edition_ref,
                book_tag=book_tag_ref,
                equipment=equipment_ref,
                family=FamilyRef(
                    id=families[r.id],
                    name=heads.get(families[r.id]) or str(p.get("family_name") or "(unnamed)"),
                    # Itself not counted; none once it's decided.
                    others=max(0, in_family.get(families[r.id], 0) - 1)
                    if r.status == "open"
                    else 0,
                )
                if r.id in families
                else None,
                actionable=r.kind in ACTIONABLE
                and (
                    bool(title_ref and title_ref.exists and title_ref.unchanged)
                    if r.kind in TITLE_KINDS
                    else bool(author_ref and author_ref.exists and author_ref.missing)
                    if r.kind == isbndb_authors.KIND
                    else bool(edition_ref and edition_ref.exists and edition_ref.missing)
                    if r.kind == isbndb_editions.KIND
                    else bool(book_tag_ref and book_tag_ref.exists and book_tag_ref.missing)
                    if r.kind == isbndb_subjects.KIND
                    else bool(
                        recipe_ref and equipment_ref and recipe_ref.exists and equipment_ref.exists
                    )
                    if r.kind == equipment_rules.KIND
                    else bool(recipe_ref and tag_ref and recipe_ref.exists and tag_ref.exists)
                    if r.kind == "tag"
                    else bool(a and a.exists and allergen_ref and allergen_ref.exists)
                    if r.kind == "allergen"
                    else (a is not None and b is not None and a.exists and b.exists)
                ),
            )
        )
    return out


@router.get("", response_model=SuggestionPage)
async def list_suggestions(
    admin: ModeratorUser,
    session: Session,
    state: Literal["open", "decided"] = "open",
    kind: Kind | None = None,
    offset: int = Query(0, ge=0),
) -> SuggestionPage:
    # Which an admin may see depends on ids inside JSON, so the queue is
    # read whole and filtered here rather than in SQL. It was hundreds when
    # that was chosen; equipment's rules made it thousands. Measured
    # 2026-11-17 on the check's database: 0.1 seconds for this with 1,100
    # open (about what the live catalog's titles would file), 0.3 with
    # 5,000 and 1.0 with 20,000. Left as it is until it's nearer that.
    query = select(Suggestion).where(
        Suggestion.status == "open" if state == "open" else Suggestion.status != "open"
    )
    rows = list(
        await session.scalars(
            query.order_by(
                *(
                    (
                        _certainty_rank(),
                        _similarity().desc().nulls_last(),
                        Suggestion.created_at,
                    )
                    if state == "open"
                    else (Suggestion.decided_at.desc(),)
                )
            )
        )
    )
    rows = await _visible(session, admin, rows)
    open_rows = (
        rows
        if state == "open"
        else await _visible(
            session,
            admin,
            list(await session.scalars(select(Suggestion).where(Suggestion.status == "open"))),
        )
    )
    open_by_kind: dict[str, int] = {}
    for r in open_rows:
        open_by_kind[r.kind] = open_by_kind.get(r.kind, 0) + 1
    if kind is not None:
        rows = [r for r in rows if r.kind == kind]
    return SuggestionPage(
        suggestions=await _out(session, admin, rows[offset : offset + PAGE]),
        open_by_kind=open_by_kind,
        total=len(rows),
    )


async def _open_or_404(session, admin: User, suggestion_id: uuid.UUID) -> Suggestion:
    row = await session.get(Suggestion, suggestion_id, with_for_update=True)
    if row is None or not await _visible(session, admin, [row]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such suggestion.")
    if row.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "That suggestion has already been decided.")
    return row


async def _change_title(session, row: Suggestion) -> None:
    """Make the book's title (or subtitle) what a title suggestion says;
    409 if the book has gone or it has changed since."""
    target = _title_target(row)
    source = await session.get(Source, target[0], with_for_update=True) if target else None
    if target is None or source is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This can't be accepted: its book has gone. Dismiss it."
        )
    which = title_rules.field(row.kind)
    if getattr(source, which) != target[1]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This can't be accepted: the {which} has changed since it was suggested. Dismiss it.",
        )
    setattr(source, which, target[2])


async def _show_isbndb_title(session, row: Suggestion) -> None:
    """Show ISBNdb's title on the book's pages, as an ISBNdb title
    suggestion says (isbndb_titles.py): our own title isn't changed. 409 if
    the book has gone, or its title or ISBNdb's has changed since."""
    p = row.proposal if isinstance(row.proposal, dict) else {}
    target = _title_target(row)
    source = await session.get(Source, target[0]) if target else None
    if target is None or source is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This can't be accepted: its book has gone. Dismiss it."
        )
    if _joined(source.title, source.subtitle) != target[1]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: the title has changed since it was suggested. Dismiss it.",
        )
    try:
        record = await session.get(
            IsbndbRecord, uuid.UUID(str(p["edition_id"])), with_for_update=True
        )
    except (KeyError, ValueError):
        record = None
    asked = (
        isbndb_titles.to_suggest(
            source.title,
            source.subtitle,
            record.title,
            record.subtitle,
            source.title_by_person,
            False,
        )
        if record
        else None
    )
    if asked is None or (asked.title, asked.subtitle) != (p.get("title"), p.get("subtitle")):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: ISBNdb's title has changed since it was suggested. "
            "Dismiss it.",
        )
    record.title_accepted = True


async def _show_isbndb_author(session, row: Suggestion) -> None:
    """Show ISBNdb's name after the book's credits on its pages
    (isbndb_authors.py): our credits aren't changed. 409 if the book has
    gone, ISBNdb no longer names them, or the credits name them now."""
    target = _author_target(row)
    source = await session.get(Source, target[0]) if target else None
    if target is None or source is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This can't be accepted: its book has gone. Dismiss it."
        )
    record = await session.get(IsbndbRecord, target[2], with_for_update=True)
    if record is None or target[1] not in await isbndb_authors.still_missing(
        session, source.id, record
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: ISBNdb no longer names them, or the book's credits "
            "do now. Dismiss it.",
        )
    if target[1] not in record.authors_accepted:
        # A new list, so the change is seen and saved.
        record.authors_accepted = [*record.authors_accepted, target[1]]


async def _add_isbndb_edition(session, row: Suggestion, hc: Hardcover) -> None:
    """Add the ISBN ISBNdb lists as an edition of the book, with the ISBN
    alone (isbndb_editions.py); then ask ISBNdb and Hardcover about it, as
    for one added by hand. 409 if the book has gone or the ISBN is an
    edition here now."""
    target = _edition_target(row)
    source = await session.get(Source, target[0], with_for_update=True) if target else None
    if target is None or source is None or source.kind != "book":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This can't be accepted: its book has gone. Dismiss it."
        )
    if await session.scalar(select(Edition.id).where(Edition.isbn13 == target[1])):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: that ISBN is an edition here already. Dismiss it.",
        )
    session.add(Edition(source_id=source.id, isbn13=target[1]))
    # Decided before ISBNdb is asked: asking sweeps the book's suggestions,
    # and one still open for an ISBN that's here now would go.
    row.status = "accepted"
    row.decided_at = func.now()
    await session.flush()
    await edition_covers.ask_for_isbn(
        session, target[1], hc.token, hc.transport, hc.isbndb_key, hc.isbndb_transport
    )


async def _tag_isbndb_book(session, row: Suggestion) -> None:
    """Tag the book with the cuisine or diet ISBNdb's subjects name
    (isbndb_subjects.py), as Edit tags on its page would; nothing to add if
    it has it now. 409 if the book or the tag has gone, or the book has
    as many tags as it may."""
    target = _book_tag_target(row)
    source = await session.get(Source, target[0], with_for_update=True) if target else None
    tag = await session.get(Tag, target[1]) if target else None
    if source is None or tag is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: its book or its tag has gone. Dismiss it.",
        )
    has = set(
        await session.scalars(select(SourceTag.tag_id).where(SourceTag.source_id == source.id))
    )
    if tag.id in has:
        return
    if len(has) >= tagging.MAX_TAGS:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This can't be accepted: the book has {tagging.MAX_TAGS} tags, as many as it may.",
        )
    session.add(SourceTag(source_id=source.id, tag_id=tag.id))


async def _decide(session, admin: User, row: Suggestion, outcome: str) -> SuggestionOut:
    row.status = outcome
    row.decided_by = admin.id
    row.decided_at = func.now()
    await session.commit()
    await session.refresh(row)
    return (await _out(session, admin, [row]))[0]


async def _has_tag(session, recipe_id: uuid.UUID, tag_id: uuid.UUID) -> bool:
    """The recipe has the tag, its own or its source's."""
    own = select(RecipeTag).where(RecipeTag.recipe_id == recipe_id, RecipeTag.tag_id == tag_id)
    inherited = (
        select(SourceTag)
        .join(Recipe, Recipe.source_id == SourceTag.source_id)
        .where(Recipe.id == recipe_id, SourceTag.tag_id == tag_id)
    )
    return bool(
        await session.scalar(select(own.exists()))
        or await session.scalar(select(inherited.exists()))
    )


def _together():
    """The open equipment suggestions, each with its recipe: what a
    moderator accepts together is those of them for one thing and one
    source's recipes. Only for recipes anyone can see, as the rules read
    them."""
    return (
        select(Suggestion)
        .join(Recipe, cast(Recipe.id, Text) == Suggestion.proposal["recipe_id"].astext)
        .where(
            Suggestion.kind == equipment_rules.KIND,
            Suggestion.status == "open",
            visibility.recipes_seen_by(None),
        )
    )


async def _needs_already(session, recipe_id: uuid.UUID, thing: Equipment) -> bool:
    """The recipe needs the thing already, or something that counts as it."""
    return bool(
        await session.scalar(
            select(EquipmentOption.id)
            .where(
                EquipmentOption.recipe_id == recipe_id,
                EquipmentOption.equipment_id.in_(kit.family(thing.id, name="needed_already")),
            )
            .limit(1)
        )
    )


@router.post("/{suggestion_id}/accept", response_model=SuggestionOut, dependencies=[SameOrigin])
async def accept(
    suggestion_id: uuid.UUID,
    body: Accept,
    admin: ModeratorUser,
    session: Session,
    hc: Hardcover,
) -> SuggestionOut:
    row = await _open_or_404(session, admin, suggestion_id)
    # Applied as the moderator's edit, marked with what suggested it.
    await history.via(session, f"suggestion:{row.id}")
    if row.kind == "tag":
        target = _tag_target(row)
        recipe = await session.get(Recipe, target[0]) if target else None
        tag = await session.get(Tag, target[1]) if target else None
        if recipe is None or tag is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This can't be accepted: its recipe or its tag has gone. Dismiss it.",
            )
        # Already there, its own or its source's: nothing to add.
        if not await _has_tag(session, recipe.id, tag.id):
            session.add(RecipeTag(recipe_id=recipe.id, tag_id=tag.id))
        return await _decide(session, admin, row, "accepted")
    if row.kind == "allergen":
        await _record_allergen(session, row)
        return await _decide(session, admin, row, "accepted")
    if row.kind == equipment_rules.KIND:
        target = _equipment_target(row)
        recipe = await session.get(Recipe, target[0]) if target else None
        thing = await session.get(Equipment, target[1]) if target else None
        if recipe is None or thing is None or not thing.listed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This can't be accepted: its recipe or its equipment has gone. Dismiss it.",
            )
        if thing.assumed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"This can't be accepted: {needs.assumed_message(thing)} Dismiss it.",
            )
        # Added after what the recipe needs already, and nothing said of
        # whether that's all: the rule knew one thing (Ray's equipment
        # spec, 2026-11-15). Needed already, there's nothing to add.
        await needs.add(session, recipe, thing)
        return await _decide(session, admin, row, "accepted")
    if row.kind == isbndb_titles.KIND:
        await _show_isbndb_title(session, row)
        return await _decide(session, admin, row, "accepted")
    if row.kind == isbndb_editions.KIND:
        await _add_isbndb_edition(session, row, hc)
        return await _decide(session, admin, row, "accepted")
    if row.kind == isbndb_subjects.KIND:
        await _tag_isbndb_book(session, row)
        return await _decide(session, admin, row, "accepted")
    if row.kind == isbndb_authors.KIND:
        await _show_isbndb_author(session, row)
        return await _decide(session, admin, row, "accepted")
    if row.kind in title_rules.KINDS:
        await _change_title(session, row)
        return await _decide(session, admin, row, "accepted")
    ids = _ids(row)
    found = [await session.get(Ingredient, i) for i in ids] if ids else []
    if row.kind not in ACTIONABLE or len(found) != 2 or None in found:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted here: an ingredient it names has gone. Dismiss it.",
        )
    a, b = found
    decision = row.proposal.get("decision")
    try:
        if row.kind == "merge":
            keep = body.keep or row.proposal.get("keep_name")
            if keep not in ("a", "b"):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "Say which name to keep."
                )
            kept, dropped = (a, b) if keep == "a" else (b, a)
            await ingredients.merge(session, dropped, kept)
        elif decision in ("a_under_b", "b_under_a"):
            child, parent = (a, b) if decision == "a_under_b" else (b, a)
            await ingredients.set_parent(session, child, parent)
        else:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "This suggestion doesn't say which counts as which."
            )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return await _decide(session, admin, row, "accepted")


@router.post("/{suggestion_id}/dismiss", response_model=SuggestionOut, dependencies=[SameOrigin])
async def dismiss(
    suggestion_id: uuid.UUID, admin: ModeratorUser, session: Session
) -> SuggestionOut:
    row = await _open_or_404(session, admin, suggestion_id)
    return await _decide(session, admin, row, "dismissed")


async def _record_allergen(session, row: Suggestion) -> None:
    """Record a suggested allergen on its ingredient, beside what it records."""
    target = _allergen_target(row)
    ingredient = await session.get(Ingredient, target[0]) if target else None
    if target is None or ingredient is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: its ingredient has gone. Dismiss it.",
        )
    own = {
        a.allergen: a.status
        for a in await session.scalars(
            select(IngredientAllergen).where(IngredientAllergen.ingredient_id == ingredient.id)
        )
    }
    try:
        await allergens.record(session, ingredient, {**own, target[1]: target[2]})
    except allergens.Unknown as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{exc} Dismiss it.") from None


class Ids(BaseModel):
    ids: list[uuid.UUID]


class Done(BaseModel):
    done: int
    # Decided already, gone, hidden, or not an allergen suggestion.
    skipped: int


@router.post("/{suggestion_id}/accept-source", response_model=Done, dependencies=[SameOrigin])
async def accept_for_source(
    suggestion_id: uuid.UUID, admin: ModeratorUser, session: Session
) -> Done:
    """Accept an equipment suggestion and every other of the same thing
    for its source's recipes. For a book about one appliance, which files a
    suggestion for each of its recipes (equipment_rules.py), where one
    decision is all of them. Only from a suggestion whose reason is the
    source's: where nothing says it of the source, a recipe's own title is
    read one at a time ("Grilled Cheese")."""
    row = await _open_or_404(session, admin, suggestion_id)
    target = _equipment_target(row)
    recipe = await session.get(Recipe, target[0]) if target else None
    thing = await session.get(Equipment, target[1]) if target else None
    if not equipment_rules.of_its_source(row.reason):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This one is about its own recipe, not its source: accept it by itself.",
        )
    if recipe is None or thing is None or not thing.listed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This can't be accepted: its recipe or its equipment has gone. Dismiss it.",
        )
    if thing.assumed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This can't be accepted: {needs.assumed_message(thing)} Dismiss it.",
        )
    rows = list(
        await session.scalars(
            _together()
            .where(
                Recipe.source_id == recipe.source_id,
                Suggestion.proposal["equipment_id"].astext == str(thing.id),
            )
            .with_for_update(of=Suggestion)
        )
    )
    done = 0
    for each in rows:
        its = _equipment_target(each)
        its_recipe = await session.get(Recipe, its[0]) if its else None
        if its_recipe is None:
            continue
        # Each is the moderator's edit, marked with what suggested it.
        await history.via(session, f"suggestion:{each.id}")
        await needs.add(session, its_recipe, thing)
        each.status, each.decided_by, each.decided_at = "accepted", admin.id, func.now()
        done += 1
    await session.commit()
    return Done(done=done, skipped=len(rows) - done)


@router.post("/{suggestion_id}/accept-family", response_model=Done, dependencies=[SameOrigin])
async def accept_for_family(
    suggestion_id: uuid.UUID, admin: ModeratorUser, session: Session
) -> Done:
    """Accept a "counts as" suggestion and every other open one of its
    family: the rules by name file one for each member (name_families.py),
    57 for Cheese, and the family was looked at whole before it was listed
    there. One whose ingredient counts as something else by now is left
    open, for a decision of its own: taking it here would undo what
    someone set since."""
    row = await _open_or_404(session, admin, suggestion_id)
    family = _family(row)
    if family is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This one isn't one of a family: accept it by itself."
        )
    rows = list(
        await session.scalars(
            _of_families(admin)
            .where(Suggestion.proposal["family_id"].astext == str(family))
            .with_for_update()
        )
    )
    done = 0
    for each in rows:
        ids = _ids(each)
        found = [await session.get(Ingredient, i) for i in ids] if ids else []
        if len(found) != 2 or None in found or each.proposal.get("decision") != "a_under_b":
            continue
        child, parent = found
        if child.parent_id not in (None, parent.id):
            continue
        # Each is the moderator's edit, marked with what suggested it.
        await history.via(session, f"suggestion:{each.id}")
        try:
            async with session.begin_nested():
                await ingredients.set_parent(session, child, parent)
        except ValueError:
            continue
        each.status, each.decided_by, each.decided_at = "accepted", admin.id, func.now()
        done += 1
    await session.commit()
    return Done(done=done, skipped=len(rows) - done)


@router.post("/accept-allergens", response_model=Done, dependencies=[SameOrigin])
async def accept_allergens(body: Ids, admin: ModeratorUser, session: Session) -> Done:
    """Accept many allergen suggestions at once: a page of likely ones."""
    rows = list(
        await session.scalars(
            select(Suggestion)
            .where(
                Suggestion.id.in_(body.ids),
                Suggestion.kind == "allergen",
                Suggestion.status == "open",
            )
            .with_for_update()
        )
    )
    rows = await _visible(session, admin, rows)
    done = 0
    for row in rows:
        await history.via(session, f"suggestion:{row.id}")
        try:
            async with session.begin_nested():
                await _record_allergen(session, row)
        except HTTPException:
            continue
        row.status, row.decided_by, row.decided_at = "accepted", admin.id, func.now()
        done += 1
    await session.commit()
    return Done(done=done, skipped=len(set(body.ids)) - done)


@router.post("/accept-capitals", response_model=Done, dependencies=[SameOrigin])
async def accept_capitals(body: Ids, admin: ModeratorUser, session: Session) -> Done:
    """Accept many capitals suggestions at once, titles' and subtitles':
    the page a moderator has looked over. *Ray, 2026-12-07*, of about 150
    on the live site. Not a lost apostrophe's, which is a guess about a
    name to be looked at one by one."""
    rows = list(
        await session.scalars(
            select(Suggestion)
            .where(
                Suggestion.id.in_(body.ids),
                Suggestion.kind.in_(title_rules.CAPITALS),
                Suggestion.status == "open",
            )
            .with_for_update()
        )
    )
    rows = await _visible(session, admin, rows)
    done = 0
    for row in rows:
        await history.another_change(session, f"suggestion:{row.id}")
        try:
            async with session.begin_nested():
                await _change_title(session, row)
                # Written now, under this suggestion's name: a book's title
                # and subtitle are two changes, not one stamped with the last.
                # (The next one's stamp would flush it too, by autoflush, but
                # before it's restamped only by the order of those calls.)
                await session.flush()
        except HTTPException:
            continue
        row.status, row.decided_by, row.decided_at = "accepted", admin.id, func.now()
        done += 1
    await session.commit()
    return Done(done=done, skipped=len(set(body.ids)) - done)


class Suggested(BaseModel):
    suggested: int


@router.post("/allergens", response_model=Suggested, dependencies=[SameOrigin])
async def suggest_allergens(admin: AdminUser, session: Session) -> Suggested:
    """Suggest allergens from ingredients' names (allergen_rules.py)."""
    return Suggested(suggested=await allergen_rules.suggest(session))


@router.post("/equipment", response_model=Suggested, dependencies=[SameOrigin])
async def suggest_equipment(admin: AdminUser, session: Session) -> Suggested:
    """Suggest equipment for the recipes that have none recorded, from
    their titles, tags and sources (equipment_rules.py)."""
    new = await equipment_rules.sweep(session)
    await session.commit()
    return Suggested(suggested=new)


@router.post("/families", response_model=Suggested, dependencies=[SameOrigin])
async def suggest_families(admin: AdminUser, session: Session) -> Suggested:
    """Suggest what counts as what among ingredients, from the families
    their names put them in (name_families.py)."""
    new = await name_families.sweep(session)
    await session.commit()
    return Suggested(suggested=new)


@router.post("/titles", response_model=Suggested, dependencies=[SameOrigin])
async def suggest_titles(admin: AdminUser, session: Session) -> Suggested:
    """Suggest fixes to books' titles: capitals, and a lost apostrophe
    (title_rules.py); ISBNdb's titles that aren't plainly ours
    (isbndb_titles.py); authors ISBNdb names that ours don't
    (isbndb_authors.py); printed editions it lists that we don't have
    (isbndb_editions.py); and cuisines and diets its subjects name
    (isbndb_subjects.py)."""
    new = (
        await title_rules.sweep(session)
        + await isbndb_titles.sweep(session)
        + await isbndb_authors.sweep(session)
        + await isbndb_editions.sweep(session)
        + await isbndb_subjects.sweep(session)
    )
    await session.commit()
    return Suggested(suggested=new)
