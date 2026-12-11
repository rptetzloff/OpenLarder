"""Search: what can I make from these books with what I have?

Public, like the rest of the catalog. Three things narrow it, alone or
together: ingredients you have, words typed, and books.

**Ingredients you have** rank recipes rather than filter them strictly. A
recipe is found if any of its lines is covered. Recipes needing nothing
else come first, then the more of the recipe you have ("you have 5 of its
7" before "1 of 2"), then the fewer lines still needed; each lists what
it's missing. *Ray, 2026-11-08: "I have three
cookbooks pulled out... I have these ingredients".* A line is covered when
any of its options is one of your ingredients or one under it in the
hierarchy, so cheese covers "Aged Cheddar", and "Butter or Margarine" is
covered by either. Salt, pepper, sugar and water are left out of lines by
the entry rules, so they never count as missing. A line citing another
recipe is a component to make, not something you have, and counts as
missing.

**Only what you can make** (`missing_max`; *Ray, 2026-11-14*): with
ingredients or a larder, keeps the recipes missing at most that many lines:
0 for those you have everything for, or 1 or 2. What counts as missing is
as above, and doesn't change. Without ingredients it has nothing to count,
and does nothing.

**Words typed** (`q`) must each be somewhere in the recipe, ignoring case;
accents count, as they do for ingredients. A word is in a recipe when it's
in its title, in the name of an ingredient on one of its lines (or another
name the ingredient goes by), or in its source's title: what the live index
counts (search_index.py), so "See them all" there shows as many as it said.
~~Title words must all appear in the title.~~ *Until 2026-12-11 only the
title was read, and the index counted recipes this didn't find.* The
ingredient is the one named, not what counts as it: "cheese" finds a line
of Cheese and one of Cream Cheese, not one of Cheddar.

The recipes with every word in the title come first, the closest titles
first of those (title_rank.py): the words as whole words, then beginning a
word, then inside one. Then those that need an ingredient's name for a
word, and last those found by their source's title. Each of the last two
kinds says which of its ingredients the words are in (`found_in`). With
ingredients you have too, all that only orders recipes level on what you
have.

**Your shelves** (routers/shelf.py): only the books you have, on any of
your shelves or those shared with you, or on those of them named (not
those ordered or wanted), with any sources chosen too.

**Saved** (routers/saved.py): only the recipes you've saved, or that are
on a list shared with you.

**Sources**: a recipe in any of them. IDs that name no ingredient or source now,
as after a merge, are left out of the search and reported, so an old link
still finds what it can. An ingredient's own page lists exactly the recipes
matched to it; this is the broader search.

**Equipment** (*Ray's equipment spec, 2026-11-15*) filters, where
ingredients rank. `needs`: only recipes needing each thing named, or
something that counts as it, so a mixer finds the recipes needing a stand
mixer; "Stand mixer or Hand mixer" needs either. Enough to search by, by
itself: "what can I make with my ice cream maker?". `no_equipment`: recipes
needing one are left out, as `without` leaves out an ingredient: a need
offering something else stays. A recipe whose equipment isn't recorded
needs nothing anyone knows of: `needs` never finds it and `no_equipment`
never hides it. Each hit says what it needs.

**Only what you have the equipment for** (`equipment=mine`; routers/
equipment_lists.py): recipes with a need you can't meet are left out. A
need is met by any of its choices, and by a thing of yours that counts as
one: a stand mixer meets "Mixer". What you want doesn't count, nor what
isn't matched. Narrowed as a larder is, to some lists (`equipment_list`), to
some things (`equipment_item`: only these), or less some
(`equipment_without`). A recipe whose equipment isn't recorded stays in,
"because hiding them would hide most of the catalog at first" (the spec):
those come after the ones whose equipment is known, and are counted. One
with needs listed and nobody having said the list is whole is judged on the
needs it has. Enough to search by, as a larder is.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, case, exists, func, or_, select, union
from sqlalchemy.orm import aliased

from openlarder import equipment as kit
from openlarder import needs as recipe_needs
from openlarder import title_order, title_rank, visibility
from openlarder.auth import Viewer
from openlarder.db import Session
from openlarder.ingredients import family, rooted_ancestry, rooted_family
from openlarder.models import (
    Equipment,
    EquipmentOption,
    Ingredient,
    IngredientAlias,
    IngredientOption,
    LarderItem,
    LarderList,
    Recipe,
    RecipeEquipment,
    RecipeIngredient,
    RecipeTag,
    Source,
    SourceTag,
    Tag,
)
from openlarder.routers.equipment_lists import had as equipment_had
from openlarder.routers.ingredients import (
    UsedBy,
    contains_pattern,
    recipes_where,
    with_pages,
)
from openlarder.routers.larder import seen_list_ids
from openlarder.routers.ratings import best_first, rated
from openlarder.routers.saved import saved_recipe_ids
from openlarder.routers.shelf import MAX_SHELVES, NotMine, not_on_shelves, shelf_source_ids
from openlarder.tagging import MAX_TAGS

router = APIRouter(prefix="/api/search", tags=["search"])

MAX_INGREDIENTS = 30
# Pieces of equipment to need, or to leave out, in one search.
MAX_EQUIPMENT = 30
# Larder lists or things named in one search.
MAX_LARDER_PICKS = 200
MAX_WORDS = 10
MAX_SOURCES = 10
# Results a page holds: the wireframe's short page, numbered (Ray,
# 2026-11-08).
PAGE = 20


class Named(BaseModel):
    id: uuid.UUID
    name: str


class Hit(UsedBy):
    # With ingredients: how many of the recipe's lines you have, of how
    # many, and the lines you don't, as the book names them.
    have: int | None = None
    lines: int | None = None
    needs: list[str] = []
    # Which of the ingredients you have it uses, in the order you gave them.
    uses: list[str] = []
    # What it can't be made without, each need as its recipe's page words
    # it ("Stand mixer or Hand mixer"). `needs` above was taken, by lines.
    equipment: list[str] = []
    # Whether its equipment is recorded: a need listed, or nothing special
    # said. Kept to what someone has the equipment for, one that isn't is
    # there all the same, and says so.
    equipment_recorded: bool = False
    # Searched by words its title hasn't all of: the ingredients on its
    # lines with one of those words in a name, A to Z. Empty when the
    # title has them all, or the source's title is where the rest are.
    found_in: list[str] = []


Kind = Literal[
    "book",
    "website",
    "magazine",
    "newspaper",
    "tv_show",
    "podcast",
    "video_channel",
    "social",
    "packaging",
    "family",
]


class Found(BaseModel):
    # The sources searched within, if any were, in the order asked.
    sources: list[Named]
    # The ingredients searched for, in the order asked.
    ingredients: list[Named]
    # Those you don't have or want: recipes needing one are left out.
    without: list[Named] = []
    # Ingredient and source IDs asked for that name nothing now.
    missing: list[uuid.UUID]
    missing_sources: list[uuid.UUID]
    # Equipment every recipe found needs, and equipment none of them does,
    # in the order asked; and the IDs asked for that name nothing now.
    needing: list[Named] = []
    no_equipment: list[Named] = []
    missing_equipment: list[uuid.UUID] = []
    # The tags searched for, in the order asked, and those that are gone.
    tags: list[Named] = []
    missing_tags: list[uuid.UUID] = []
    # The words searched for, tidied.
    q: str
    recipes: list[Hit]
    total: int
    # Recipes a page holds, so a listing can number its pages.
    per_page: int = 0
    # Searched with the viewer's larder: how many of its items counted
    # (have or running low, matched to an ingredient).
    larder_items: int | None = None
    # Kept to the viewer's shelves: how many books they have on them (on
    # those named, if some are).
    shelf_books: int | None = None
    # Kept to what the viewer has the equipment for: how many of their
    # things counted (had, and matched), and how many of the recipes found
    # have no equipment recorded, so are there without having been judged.
    equipment_items: int | None = None
    unrecorded: int | None = None


def words_of(typed: str) -> list[str]:
    """The words of what was typed, each once, in the order typed."""
    return list(dict.fromkeys(typed.casefold().split()))


def _named(pattern: str):
    """An ingredient goes by a name with the word in it: its own, or
    another it has (an alias, whatever its region)."""
    return or_(
        Ingredient.name.ilike(pattern, escape="\\"),
        Ingredient.id.in_(
            select(IngredientAlias.ingredient_id).where(
                IngredientAlias.name.ilike(pattern, escape="\\")
            )
        ),
    )


def reads(word: str, viewer):
    """Where a word can be in a recipe: (its title, the name of an
    ingredient on one of its lines, its source's title)."""
    pattern = contains_pattern(word)
    return (
        Recipe.title.ilike(pattern, escape="\\"),
        Recipe.id.in_(
            select(IngredientOption.recipe_id).where(
                IngredientOption.ingredient_id.in_(select(Ingredient.id).where(_named(pattern)))
            )
        ),
        Recipe.source_id.in_(
            select(Source.id).where(
                Source.title.ilike(pattern, escape="\\"), visibility.sources_seen_by(viewer)
            )
        ),
    )


def has_words(words: list[str], viewer):
    """The recipes with each word somewhere (the module's docstring), and
    what puts the nearest first: every word in the title, then an
    ingredient's name needed for one, then the source's title."""
    read = [reads(word, viewer) for word in words]
    conditions = [or_(*places) for places in read]
    nearest = case(
        (and_(*(title for title, _, _ in read)), 0),
        (and_(*(or_(title, ingredient) for title, ingredient, _ in read)), 1),
        else_=2,
    )
    return conditions, nearest


async def _found_in(session: Session, hits: list["Hit"], words: list[str]) -> None:
    """Say, on each hit whose title hasn't every word, which of its
    ingredients the missing words are in."""
    found: dict[uuid.UUID, set[str]] = {}
    for word in words:
        without = [h.id for h in hits if word not in h.title.casefold()]
        if not without:
            continue
        for recipe_id, name in await session.execute(
            select(IngredientOption.recipe_id, Ingredient.name)
            .join(Ingredient, Ingredient.id == IngredientOption.ingredient_id)
            .where(IngredientOption.recipe_id.in_(without), _named(contains_pattern(word)))
            .distinct()
        ):
            found.setdefault(recipe_id, set()).add(name)
    for hit in hits:
        hit.found_in = sorted(found.get(hit.id, ()), key=str.casefold)


def _too_many(n: int, limit: int, what: str) -> None:
    if n > limit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Search with at most {limit} {what}."
        )


@router.get("", response_model=Found)
async def search(
    session: Session,
    viewer: Viewer,
    ingredient: Annotated[list[uuid.UUID] | None, Query()] = None,
    q: str = Query("", max_length=200),
    source: Annotated[list[uuid.UUID] | None, Query()] = None,
    # Only these kinds of source: books, websites and so on.
    kind: Annotated[list[Kind] | None, Query()] = None,
    # Ingredients you don't have or want (Ray, 2026-11-08).
    without: Annotated[list[uuid.UUID] | None, Query()] = None,
    # Recipes with all of these tags, their own or their source's.
    tag: Annotated[list[uuid.UUID] | None, Query()] = None,
    # Only recipes needing all of this equipment (or what counts as it), and
    # none needing any of that.
    needing: Annotated[list[uuid.UUID] | None, Query(alias="needs")] = None,
    no_equipment: Annotated[list[uuid.UUID] | None, Query()] = None,
    # Only what you have the equipment for: "mine" is the one value (Ray's
    # equipment spec, 2026-11-15). Narrowed as a larder is.
    equipment: Literal["mine"] | None = None,
    equipment_list: Annotated[list[uuid.UUID] | None, Query()] = None,
    equipment_item: Annotated[list[uuid.UUID] | None, Query()] = None,
    equipment_without: Annotated[list[uuid.UUID] | None, Query()] = None,
    # With what's in your larder, as well as any ingredients chosen: each
    # thing counts as itself and everything above it (Chipotle Hot Sauce is
    # hot sauce too). Ray, 2026-11-10. Narrowed to some lists (larder_list),
    # to some things (larder_item: only these), or less some (larder_without),
    # for a pantry the size of a restaurant's.
    larder: bool = False,
    larder_list: Annotated[list[uuid.UUID] | None, Query()] = None,
    larder_item: Annotated[list[uuid.UUID] | None, Query()] = None,
    larder_without: Annotated[list[uuid.UUID] | None, Query()] = None,
    # Only the books you have on your shelves (routers/shelf.py); on some of
    # them, if shelf_list names some (Ray, 2026-12-06: "Search can keep to
    # one shelf or more").
    shelf: bool = False,
    shelf_list: Annotated[list[uuid.UUID] | None, Query()] = None,
    # Only recipes from books not yours (routers/shelf.py, not_on_shelves):
    # "have", those you don't have; "shelf", those on none of your shelves;
    # of the shelves in shelf_list, if it names some. Books only: nothing
    # else goes on a shelf.
    not_mine: NotMine | None = None,
    # Only the recipes you've saved (routers/saved.py).
    saved: bool = False,
    # "rating": the rated recipes first, best first, then the rest as they'd
    # come anyway (routers/ratings.py). Ray, 2026-11-12.
    sort: Literal["match", "rating"] = "match",
    missing_max: int | None = Query(
        None,
        ge=0,
        le=2,
        description=(
            "With ingredients or a larder: only recipes missing at most this many lines."
            " 0 keeps those you have everything for. Left out, ingredients rank recipes"
            " and don't filter them."
        ),
    ),
    offset: int = Query(0, ge=0),
) -> Found:
    stocked: list[uuid.UUID] = []
    if (shelf or not_mine) and viewer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to search your shelf.")
    if shelf and not_mine:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Your books, or those not yours: not both."
        )
    _too_many(len(shelf_list or []), MAX_SHELVES, "shelves")
    shelves = (shelf_list or []) if shelf or not_mine else []
    if saved and viewer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to search your saved recipes.")
    if larder:
        if viewer is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to search with your larder.")
        for given, what in (
            (larder_list, "lists"),
            (larder_item, "things"),
            (larder_without, "things to leave out"),
        ):
            _too_many(len(given or []), MAX_LARDER_PICKS, f"larder {what}")
        stocked = await larder_ingredients(
            session, viewer, larder_list or [], larder_item or [], larder_without or []
        )
    mine = equipment == "mine"
    had: list[uuid.UUID] = []
    if mine:
        if viewer is None:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Sign in to search with your equipment."
            )
        for given, what in (
            (equipment_list, "lists"),
            (equipment_item, "things"),
            (equipment_without, "things to leave out"),
        ):
            _too_many(len(given or []), MAX_LARDER_PICKS, f"equipment {what}")
        had = await equipment_had(
            session, viewer, equipment_list or [], equipment_item or [], equipment_without or []
        )
    asked = list(dict.fromkeys(ingredient or []))
    unwanted = list(dict.fromkeys(without or []))
    words = words_of(q)
    picked = list(dict.fromkeys(source or []))
    tagged = list(dict.fromkeys(tag or []))
    wanted_kit = list(dict.fromkeys(needing or []))
    unwanted_kit = list(dict.fromkeys(no_equipment or []))
    if (
        not asked
        and not words
        and not tagged
        and not larder
        and not saved
        and not wanted_kit
        and not mine
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an ingredient, a tag or equipment, or type a word to look for.",
        )
    _too_many(len(asked), MAX_INGREDIENTS, "ingredients")
    _too_many(len(words), MAX_WORDS, "words")
    _too_many(len(picked), MAX_SOURCES, "sources")
    _too_many(len(unwanted), MAX_INGREDIENTS, "ingredients to leave out")
    _too_many(len(tagged), MAX_TAGS, "tags")
    _too_many(len(wanted_kit), MAX_EQUIPMENT, "pieces of equipment")
    _too_many(len(unwanted_kit), MAX_EQUIPMENT, "pieces of equipment to leave out")

    found_names = await session.execute(
        select(Ingredient.id, Ingredient.name).where(
            Ingredient.id.in_(asked + unwanted), visibility.ingredients_seen_by(viewer)
        )
    )
    names = {i: n for i, n in found_names}
    found_titles = await session.execute(
        select(Source.id, Source.title).where(
            Source.id.in_(picked), visibility.sources_seen_by(viewer)
        )
    )
    titles = {i: t for i, t in found_titles}
    tag_names = dict(
        (await session.execute(select(Tag.id, Tag.name).where(Tag.id.in_(tagged)))).all()
    )
    tags_known = [i for i in tagged if i in tag_names]
    # A thing that isn't in the list is named only to someone who sees a
    # recipe needing it; to anyone else it's one that's gone.
    kit_names = dict(
        (
            await session.execute(
                select(Equipment.id, Equipment.name).where(
                    Equipment.id.in_(wanted_kit + unwanted_kit),
                    visibility.equipment_seen_by(viewer),
                )
            )
        ).all()
    )
    kit_needed = [i for i in wanted_kit if i in kit_names]
    kit_left_out = [i for i in unwanted_kit if i in kit_names]
    known = [i for i in asked if i in names]
    books = [i for i in picked if i in titles]
    found = Found(
        sources=[Named(id=i, name=titles[i]) for i in books],
        ingredients=[Named(id=i, name=names[i]) for i in known],
        without=[Named(id=i, name=names[i]) for i in unwanted if i in names],
        missing=[i for i in asked + unwanted if i not in names],
        missing_sources=[i for i in picked if i not in titles],
        needing=[Named(id=i, name=kit_names[i]) for i in kit_needed],
        no_equipment=[Named(id=i, name=kit_names[i]) for i in kit_left_out],
        missing_equipment=[
            i for i in dict.fromkeys(wanted_kit + unwanted_kit) if i not in kit_names
        ],
        tags=[Named(id=i, name=tag_names[i]) for i in tags_known],
        missing_tags=[i for i in tagged if i not in tag_names],
        q=" ".join(q.split()),
        recipes=[],
        total=0,
        # Read at call time, so a test can shrink it.
        per_page=PAGE,
    )
    if shelf:
        found.shelf_books = await session.scalar(
            select(func.count()).select_from(shelf_source_ids(viewer, shelves).subquery())
        )
        if not found.shelf_books:
            return found
    if larder:
        found.larder_items = len(stocked)
        if not stocked and not known:
            return found
    if mine:
        found.equipment_items = len(had)
    # Everything asked for is gone: nothing left to search by.
    if (
        not known
        and not words
        and not tags_known
        and not stocked
        and not saved
        and not kit_needed
        and not mine
    ):
        return found
    conditions, nearest = has_words(words, viewer) if words else ([], None)
    conditions.append(visibility.recipes_seen_by(viewer))
    if kind:
        conditions.append(Recipe.source_id.in_(select(Source.id).where(Source.kind.in_(kind))))
    if books:
        conditions.append(Recipe.source_id.in_(books))
    if shelf:
        conditions.append(Recipe.source_id.in_(shelf_source_ids(viewer, shelves)))
    if not_mine:
        conditions.append(
            Recipe.source_id.in_(
                select(Source.id).where(
                    Source.kind == "book", not_on_shelves(Source.id, viewer, not_mine, shelves)
                )
            )
        )
    if saved:
        conditions.append(Recipe.id.in_(saved_recipe_ids(viewer)))
    for t in tags_known:
        conditions.append(
            exists().where(RecipeTag.recipe_id == Recipe.id, RecipeTag.tag_id == t)
            | Recipe.source_id.in_(select(SourceTag.source_id).where(SourceTag.tag_id == t))
        )
    left_out = [i for i in unwanted if i in names]
    if left_out:
        conditions.append(~_needs_any(left_out))
    for n, thing in enumerate(kit_needed):
        conditions.append(_can_use(thing, n))
    if kit_left_out:
        conditions.append(~_cant_do_without(kit_left_out))
    # Kept to what they have the equipment for, the recipes nobody has
    # recorded equipment for come last: they're there unjudged.
    last = [~_recorded()] if mine else []
    if mine:
        conditions.append(~_cant_meet(had))
    by_rating = sort == "rating"
    title = (words, found.q) if words else None
    nearer = [nearest] if words else []
    if stocked:
        found.recipes, found.total = await _best_match(
            session,
            known,
            conditions,
            offset,
            upward=stocked,
            by_rating=by_rating,
            title=title,
            nearer=nearer,
            missing_max=missing_max,
            last=last,
        )
    elif not known:
        page, found.total = await recipes_where(
            session,
            *conditions,
            offset=offset,
            limit=PAGE,
            by_rating=by_rating,
            title=title,
            nearer=nearer,
            last=last,
        )
        found.recipes = [Hit(**r.model_dump()) for r in page]
    else:
        found.recipes, found.total = await _best_match(
            session,
            known,
            conditions,
            offset,
            by_rating=by_rating,
            title=title,
            nearer=nearer,
            missing_max=missing_max,
            last=last,
        )
    if words:
        await _found_in(session, found.recipes, words)
    if mine:
        # The same search over again, kept to the recipes with nothing
        # recorded: only its count is wanted.
        unjudged = [*conditions, ~_recorded()]
        if stocked or known:
            _, found.unrecorded = await _best_match(
                session, known, unjudged, 0, upward=stocked, missing_max=missing_max, count=True
            )
        else:
            found.unrecorded = await session.scalar(
                select(func.count()).select_from(Recipe).where(*unjudged)
            )
    listed = await recipe_needs.of_recipes(session, [r.id for r in found.recipes])
    said = set(
        await session.scalars(
            select(Recipe.id).where(
                Recipe.id.in_([r.id for r in found.recipes]), Recipe.equipment_checked
            )
        )
    )
    for hit in found.recipes:
        hit.equipment = [
            recipe_needs.as_typed(detail, things) for _, detail, things in listed.get(hit.id, [])
        ]
        hit.equipment_recorded = bool(hit.equipment) or hit.id in said
    return found


def _recorded():
    """A recipe's equipment is recorded when a need is listed or nothing
    special is said (needs.py): what its page doesn't call "not recorded
    yet"."""
    listed = aliased(RecipeEquipment)
    return or_(Recipe.equipment_checked, exists().where(listed.recipe_id == Recipe.id))


def _cant_meet(had: list[uuid.UUID]):
    """A recipe has a need someone can't meet when none of the need's
    choices is a thing they have, or one a thing of theirs counts as: with
    a stand mixer, "Mixer" is met, and so is "Stand mixer or Whisk"."""
    have = kit.ancestry(*had, name="had_equipment")
    need = aliased(RecipeEquipment)
    choice = aliased(EquipmentOption)
    return exists().where(
        need.recipe_id == Recipe.id,
        ~exists().where(choice.recipe_equipment_id == need.id, choice.equipment_id.in_(have)),
    )


async def larder_ingredients(
    session: Session,
    viewer,
    lists: list[uuid.UUID] = (),
    items: list[uuid.UUID] = (),
    without: list[uuid.UUID] = (),
) -> list[uuid.UUID]:
    """The ingredients the viewer's larder has (have or running low): their
    lists and those shared with them, of the ingredients they may see; only
    the things named, if some are, or else only the lists named, if some
    are; less the things left out."""
    query = (
        select(func.distinct(LarderItem.ingredient_id))
        .join(LarderList, LarderList.id == LarderItem.list_id)
        .join(Ingredient, Ingredient.id == LarderItem.ingredient_id)
        .where(
            LarderList.id.in_(seen_list_ids(viewer)),
            LarderItem.state.in_(("have", "low")),
            visibility.ingredients_seen_by(viewer),
        )
    )
    if items:
        query = query.where(LarderItem.id.in_(items))
    elif lists:
        query = query.where(LarderList.id.in_(lists))
    if without:
        query = query.where(LarderItem.id.not_in(without))
    return list(await session.scalars(query))


def _needs_any(unwanted: list[uuid.UUID]):
    """A recipe needs one of these when a line of it names one (or one under
    it) and offers nothing else: "Butter or Coconut Oil" doesn't need butter.
    A sub-recipe as a choice is something else."""
    banned = family(*unwanted, name="unwanted")
    line = aliased(RecipeIngredient)
    banned_choice = aliased(IngredientOption)
    other_choice = aliased(IngredientOption)
    return exists().where(
        line.recipe_id == Recipe.id,
        exists().where(
            banned_choice.recipe_ingredient_id == line.id,
            banned_choice.ingredient_id.in_(banned),
        ),
        ~exists().where(
            other_choice.recipe_ingredient_id == line.id,
            or_(other_choice.ingredient_id.is_(None), other_choice.ingredient_id.not_in(banned)),
        ),
    )


def _can_use(wanted: uuid.UUID, n: int):
    """A recipe can use a thing when one of its needs is met by it, or by
    something that counts as it: asked for a mixer, a recipe needing "Stand
    mixer or Hand mixer" is one, and so is it asked for a stand mixer. n
    keeps the names apart when several things are asked for."""
    met = aliased(EquipmentOption)
    return exists().where(
        met.recipe_id == Recipe.id,
        met.equipment_id.in_(kit.family(wanted, name=f"needed_equipment_{n}")),
    )


def _cant_do_without(unwanted: list[uuid.UUID]):
    """A recipe can't do without one of these when a need of it names one
    (or something that counts as one) and offers nothing else: "Stand mixer
    or Whisk" can do without a stand mixer. As _needs_any is for
    ingredients."""
    banned = kit.family(*unwanted, name="unwanted_equipment")
    need = aliased(RecipeEquipment)
    banned_choice = aliased(EquipmentOption)
    other_choice = aliased(EquipmentOption)
    return exists().where(
        need.recipe_id == Recipe.id,
        exists().where(
            banned_choice.recipe_equipment_id == need.id,
            banned_choice.equipment_id.in_(banned),
        ),
        ~exists().where(
            other_choice.recipe_equipment_id == need.id,
            other_choice.equipment_id.not_in(banned),
        ),
    )


def _yours(down: list[uuid.UUID], up: list[uuid.UUID], name: str):
    """(root, id) for what you have: an ingredient chosen and everything
    under it (cheese finds cheddar), and a larder's thing and everything
    above it (chipotle hot sauce is hot sauce)."""
    parts = []
    if down:
        tree = rooted_family(*down, name=f"{name}_down")
        parts.append(select(tree.c.root, tree.c.id))
    if up:
        tree = rooted_ancestry(*up, name=f"{name}_up")
        parts.append(select(tree.c.root, tree.c.id))
    return (union(*parts) if len(parts) > 1 else parts[0]).subquery(name)


async def _best_match(
    session: Session,
    chosen: list[uuid.UUID],
    conditions,
    offset: int,
    upward: list[uuid.UUID] = (),
    by_rating: bool = False,
    title: tuple[list[str], str] | None = None,
    nearer=(),
    missing_max: int | None = None,
    last=(),
    count: bool = False,
):
    """Recipes covering any line with what you have: those using the most of
    your ingredients first, then by the share of their lines you have (so
    complete ones come first), fewest still needed, then book and title.
    *Ray, 2026-11-08:* frog's legs and garlic should put the recipes using
    both first; ranking by share alone put one-line garlic pastes there.
    by_rating: the rated ones first, best first, then the rest that way.
    title: the words searched for and the search as typed; recipes level
    on what you have come closest title first (title_rank.py), after
    `nearer`, which puts those with the words in the title before those
    found by an ingredient's or a source's name.
    missing_max: only those with at most this many lines not covered.
    last: what puts a recipe after all the others, whatever else orders
    them. count: only how many there are."""
    # Which of yours each match is under (or, from a larder, above): to count
    # how many of yours a recipe uses, and to say which.
    have = list(dict.fromkeys([*chosen, *upward]))
    roots = _yours(list(chosen), list(upward), "yours_by_root")
    yours = select(_yours(list(chosen), list(upward), "yours").c.id)
    used = (
        select(
            IngredientOption.recipe_id.label("recipe_id"),
            func.count(func.distinct(roots.c.root)).label("used"),
        )
        .join(roots, roots.c.id == IngredientOption.ingredient_id)
        .group_by(IngredientOption.recipe_id)
        .subquery()
    )
    covered = exists().where(
        IngredientOption.recipe_ingredient_id == RecipeIngredient.id,
        IngredientOption.ingredient_id.in_(yours),
    )
    # Only the lines of recipes using something you have: scoring every line
    # in the catalog and then dropping the recipes with none took most of a
    # search's time.
    candidates = select(IngredientOption.recipe_id).where(IngredientOption.ingredient_id.in_(yours))
    per_line = (
        select(
            RecipeIngredient.recipe_id.label("recipe_id"),
            case((covered, 1), else_=0).label("covered"),
        )
        .where(RecipeIngredient.recipe_id.in_(candidates))
        .subquery()
    )
    tally = (
        select(
            per_line.c.recipe_id,
            func.sum(per_line.c.covered).label("have"),
            func.count().label("lines"),
        )
        .group_by(per_line.c.recipe_id)
        .having(func.sum(per_line.c.covered) > 0)
        .subquery()
    )
    matching = (
        select(Recipe.id, Recipe.title, Source.id, Source.title, tally.c.have, tally.c.lines)
        .join(tally, tally.c.recipe_id == Recipe.id)
        .join(used, used.c.recipe_id == Recipe.id)
        .join(Source, Source.id == Recipe.source_id)
        .where(*conditions)
    )
    if missing_max is not None:
        matching = matching.where(tally.c.lines - tally.c.have <= missing_max)
    total = await session.scalar(select(func.count()).select_from(matching.subquery()))
    if count:
        return [], total or 0
    first, closest = (), [title_order.key(Source.title), title_order.key(Recipe.title)]
    if by_rating or title:
        ratings = rated()
        matching = matching.outerjoin(ratings, ratings.c.recipe_id == Recipe.id)
        if by_rating:
            first = best_first(ratings)
        if title:
            closest = [
                *nearer,
                *title_rank.order(*title, best_first(ratings)),
                title_order.key(Recipe.title),
                title_order.key(Source.title),
            ]
    rows = (
        await session.execute(
            matching.order_by(
                *last,
                *first,
                used.c.used.desc(),
                # True division: SQLAlchemy makes / between integers a real one.
                (tally.c.have / tally.c.lines).desc(),
                (tally.c.lines - tally.c.have).asc(),
                tally.c.have.desc(),
                *closest,
                Recipe.id,
            )
            .offset(offset)
            # Read at call time, so a test can shrink it.
            .limit(PAGE)
        )
    ).all()
    listed = await with_pages(session, [r[:4] for r in rows])
    needs: dict[uuid.UUID, list[str]] = {}
    if rows:
        for recipe_id, text in await session.execute(
            select(RecipeIngredient.recipe_id, RecipeIngredient.original_text)
            .where(RecipeIngredient.recipe_id.in_([r[0] for r in rows]), ~covered)
            .order_by(RecipeIngredient.recipe_id, RecipeIngredient.position)
        ):
            needs.setdefault(recipe_id, []).append(text)
    names = dict(
        (
            await session.execute(
                select(Ingredient.id, Ingredient.name).where(Ingredient.id.in_(have))
            )
        ).all()
    )
    using: dict[uuid.UUID, set[uuid.UUID]] = {}
    if rows:
        for recipe_id, root in await session.execute(
            select(IngredientOption.recipe_id, roots.c.root)
            .join(roots, roots.c.id == IngredientOption.ingredient_id)
            .where(IngredientOption.recipe_id.in_([r[0] for r in rows]))
            .distinct()
        ):
            using.setdefault(recipe_id, set()).add(root)
    hits = [
        Hit(
            **u.model_dump(),
            have=r[4],
            lines=r[5],
            needs=needs.get(u.id, []),
            uses=[names[i] for i in have if i in using.get(u.id, set())],
        )
        for u, r in zip(listed, rows, strict=True)
    ]
    return hits, total or 0
