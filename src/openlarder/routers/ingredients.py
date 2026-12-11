"""Canonical ingredients: the list, the recipes that use one, and fixing them.

Reading is public, like the rest of the catalog. The list is ordered by how
many recipes use each ingredient, so the ones worth checking come first,
and can be narrowed by name, or by another name, as someone types.
Renaming, merging and deleting are for admins.

An ingredient's page lists the recipes using it, the top rated first, A to
Z or by book, and narrowed by a word of their titles; says how many sources
those are in; and names the ingredients most often in a recipe with it
(*Ray's redesign spec, 2026-12-08, its 3.5; asked whether to build "Most
often with", which the spec calls unasked for: "Build both"*). Each of
those is counted as a search counts a use: a recipe using butter or
anything that counts as butter. What it leaves out is the ingredient's own
family and what it counts as, which every one of its recipes has.
"""

import uuid
from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Row, exists, func, or_, select, true
from sqlalchemy.orm import aliased

from openlarder import (
    cover_colors,
    edition_covers,
    fdc,
    ingredients,
    isbndb_titles,
    shops,
    substitutions,
    title_order,
    title_rank,
    visibility,
    web,
    wikidata,
)
from openlarder import recipes as recipe_entries
from openlarder.auth import ModeratorUser, SameOrigin, Viewer
from openlarder.author_names import shown_name
from openlarder.db import Session
from openlarder.models import (
    Author,
    Edition,
    Episode,
    FdcFood,
    Ingredient,
    IngredientAlias,
    IngredientOption,
    Issue,
    Recipe,
    RecipeIngredient,
    RecipeLocation,
    Source,
    SourceCredit,
    Substitution,
    WebPage,
)
from openlarder.producers import ProducerCard
from openlarder.producers import for_ingredient as producers_of
from openlarder.routers.allergens import IngredientAllergenOut, for_ingredient
from openlarder.routers.substitutions import SwapOut, swap_out
from openlarder.wikidata import WikidataTransport

router = APIRouter(prefix="/api/ingredients", tags=["ingredients"])

PAGE = 100
# How many ingredients "Most often with" names. Five, not the drawing's
# three: the first ones are what most recipes have (butter, garlic), and
# the next two are where two ingredients' lists start to differ.
MOST_WITH = 5

# How an ingredient's or a piece of equipment's recipes are ordered.
Order = Literal["rated", "title", "book"]


class IngredientParent(BaseModel):
    id: uuid.UUID
    name: str


class IngredientSummary(BaseModel):
    id: uuid.UUID
    name: str
    recipes: int
    # What it comes under, if the viewer can see that, and its other names
    # ("Spring Onion (UK)"), for the Ingredients page.
    parent: IngredientParent | None = None
    aliases: list[str] = []


class IngredientList(BaseModel):
    ingredients: list[IngredientSummary]
    total: int


class UsedBy(BaseModel):
    id: uuid.UUID
    title: str
    source_id: uuid.UUID
    source_title: str
    pages: list[str]
    # Where it is, for a listing to say so: the source's kind, its newest
    # cover, who it credits, and for a magazine's recipe its issue, a show's
    # its episode and time, a website's or social account's its site.
    source_kind: str = "book"
    cover_url: str | None = None
    # That cover's color (cover_colors.py), for the bar beside the recipe;
    # none where it hasn't been taken, and the page draws one of its own.
    cover_color: str | None = None
    authors: list[str] = []
    issue: str | None = None
    episode: str | None = None
    at: str | None = None
    site: str | None = None
    # On an ingredient's page: the line naming it, as the source writes it.
    line: str | None = None
    # Its rating (routers/ratings.py): the average, one to five, and how
    # many gave one.
    spoons: float | None = None
    ratings: int = 0


class AliasOut(BaseModel):
    id: uuid.UUID
    name: str


class Related(BaseModel):
    id: uuid.UUID
    name: str


class FdcLink(BaseModel):
    fdc_id: int
    description: str
    data_type: str
    category: str | None
    url: str


class WikidataLink(BaseModel):
    id: str
    label: str | None
    url: str


class Counted(BaseModel):
    """Something a list of recipes has, and how many of them have it."""

    id: uuid.UUID
    name: str
    recipes: int


class IngredientOut(BaseModel):
    id: uuid.UUID
    name: str
    # Other names lines are matched by: names it had, and ingredients merged in.
    aliases: list[AliasOut]
    # Broader and narrower: cheese above cheddar, aged cheddar below it.
    parent: Related | None
    children: list[Related]
    recipes: list[UsedBy]
    # Recipes using exactly this ingredient.
    total: int
    # How many the list holds in all: those using it, or with under, those
    # using it or anything under it; of those, the ones whose title has
    # the words asked for.
    listed_total: int = 0
    # Recipes using it or anything under it, as search counts them.
    family_total: int
    # The sources those are in, and how many of them are books.
    sources: int = 0
    books: int = 0
    # The ingredients most often in a recipe with it or anything under it,
    # each with how many recipes use both: the ones a search with the two
    # puts first. Not what is only its alternative on a line.
    most_with: list[Counted] = []
    # What can stand in for it.
    swaps: list[SwapOut]
    # What a Shop link searches a grocer for, when it isn't the name.
    shopping_term: str | None = None
    # The same food in USDA FoodData Central and Wikidata (fdc.py).
    fdc: FdcLink | None = None
    wikidata: WikidataLink | None = None
    # Other ingredients linked to the same record: likely the same
    # ingredient, to merge.
    same_records: list[Related] = []
    # What it records about allergens, or inherits from a broader one
    # (allergens.py); shown with allergens.NOTICE.
    allergens: list[IngredientAllergenOut] = []
    # Producers that supply it, or a broader ingredient it's under: at most
    # two (producers.py).
    producers: list[ProducerCard] = []


def contains_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def recipes_where(
    session: Session,
    *conditions: ColumnElement[bool],
    offset: int,
    limit: int | None = None,
    by_rating: bool = False,
    a_to_z: bool = False,
    title: tuple[Sequence[str], str] | None = None,
    nearer: Sequence[ColumnElement] = (),
    last: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[UsedBy], int]:
    """A page of the recipes meeting the conditions, by book then title,
    with their pages, and how many there are in all. by_rating: the rated
    ones first, best first (routers/ratings.py), then the rest that way.
    a_to_z: by title, then book.
    title: the words of a title search and the search as typed; the
    closest titles first (title_rank.py), then by title. nearer: with
    title, what orders the recipes before their titles do. last: what puts
    a recipe after all the others, whatever else orders them."""
    total = await session.scalar(select(func.count()).select_from(Recipe).where(*conditions))
    query = (
        select(Recipe.id, Recipe.title, Source.id, Source.title)
        .join(Source, Source.id == Recipe.source_id)
        .where(*conditions)
    )
    order = [title_order.key(Source.title), title_order.key(Recipe.title), Recipe.id]
    if a_to_z:
        order = [title_order.key(Recipe.title), title_order.key(Source.title), Recipe.id]
    if by_rating or title:
        # Here, not at the top: routers/ratings.py loads this module.
        from openlarder.routers.ratings import best_first, rated

        ratings = rated()
        query = query.outerjoin(ratings, ratings.c.recipe_id == Recipe.id)
        if title:
            order = [
                *nearer,
                *title_rank.order(*title, best_first(ratings)),
                title_order.key(Recipe.title),
                title_order.key(Source.title),
                Recipe.id,
            ]
        if by_rating:
            order = [*best_first(ratings), *order]
    rows = (
        await session.execute(query.order_by(*last, *order).offset(offset).limit(limit or PAGE))
    ).all()
    return await with_pages(session, rows), total or 0


async def with_pages(
    session: Session, rows: Sequence[Row[tuple[uuid.UUID, str, uuid.UUID, str]]]
) -> list[UsedBy]:
    """(recipe ID, title, book ID, book title) rows, in order, with their
    pages and where they are."""
    if not rows:
        return []
    recipe_ids = [r[0] for r in rows]
    source_ids = list({r[2] for r in rows})
    pages: dict[uuid.UUID, list[str]] = {}
    issues: dict[uuid.UUID, str] = {}
    episodes: dict[uuid.UUID, tuple[str, str | None]] = {}
    sites: dict[uuid.UUID, str] = {}
    for recipe_id, page, label, season, number, title, at, url in await session.execute(
        select(
            RecipeLocation.recipe_id,
            RecipeLocation.page,
            Issue.label,
            Episode.season,
            Episode.number,
            Episode.title,
            RecipeLocation.at_seconds,
            WebPage.url,
        )
        .outerjoin(Issue, Issue.id == RecipeLocation.issue_id)
        .outerjoin(Episode, Episode.id == RecipeLocation.episode_id)
        .outerjoin(WebPage, WebPage.id == RecipeLocation.web_page_id)
        .where(RecipeLocation.recipe_id.in_(recipe_ids))
        .order_by(RecipeLocation.page)
    ):
        if page is not None:
            pages.setdefault(recipe_id, []).append(page)
        if label is not None:
            issues[recipe_id] = label
        if season is not None or number is not None or title is not None:
            episodes[recipe_id] = (
                recipe_entries.episode_name(season, number, title),
                recipe_entries.clock(at) if at is not None else None,
            )
        if url is not None:
            sites[recipe_id] = web.site(url)
    kinds = dict(
        (
            await session.execute(select(Source.id, Source.kind).where(Source.id.in_(source_ids)))
        ).all()
    )
    credited: dict[uuid.UUID, list[str]] = {}
    for source_id, printed, name in await session.execute(
        select(SourceCredit.source_id, SourceCredit.credited_as, Author.name)
        .join(Author, Author.id == SourceCredit.author_id)
        .where(SourceCredit.source_id.in_(source_ids))
        .order_by(SourceCredit.source_id, SourceCredit.position)
    ):
        credited.setdefault(source_id, []).append(shown_name(printed, name))
    covers: dict[uuid.UUID, str] = {}
    for source_id, *cover in await session.execute(
        select(Edition.source_id, *edition_covers.COLUMNS)
        .where(Edition.source_id.in_(source_ids))
        .order_by(Edition.source_id, Edition.published_year.desc().nulls_last())
    ):
        # The newest edition with a cover stands for the book.
        shown = edition_covers.url(*cover)
        if shown and source_id not in covers:
            covers[source_id] = shown
    colors = await cover_colors.of(session, covers.values())
    # Here, not at the top: routers/ratings.py loads this module.
    from openlarder.routers.ratings import averages

    rated = await averages(session, recipe_ids)
    # ISBNdb's title where the book's page shows it (isbndb_titles.py).
    named = await isbndb_titles.shown_titles(session, source_ids)
    return [
        UsedBy(
            id=r,
            title=t,
            source_id=b,
            source_title=named.get(b, bt),
            pages=pages.get(r, []),
            source_kind=kinds[b],
            cover_url=covers.get(b),
            cover_color=colors.get(covers.get(b, "")),
            authors=credited.get(b, []),
            issue=issues.get(r),
            episode=episodes.get(r, (None, None))[0],
            at=episodes.get(r, (None, None))[1],
            site=sites.get(r),
            spoons=rated[r][0] if r in rated else None,
            ratings=rated[r][1] if r in rated else 0,
        )
        for r, t, b, bt in rows
    ]


@router.get("", response_model=IngredientList)
async def list_ingredients(
    session: Session,
    viewer: Viewer,
    q: str = "",
    offset: int = Query(0, ge=0),
    # "uses": the most used first; "name": A to Z.
    sort: Literal["uses", "name"] = "uses",
    # Only those that come under nothing, to browse from the top.
    top: bool = False,
    # Only the ingredients with exactly these names, as names are matched
    # (case, plurals and punctuation aside): the front page's example
    # searches find theirs in one request.
    name: Annotated[list[str] | None, Query(max_length=20)] = None,
    # Count the recipes using anything under each one too, and order by
    # that: what a search finds when it's chosen (cheese finds cheddar).
    under: bool = False,
) -> IngredientList:
    named: list[ColumnElement[bool]] = [visibility.ingredients_seen_by(viewer)]
    if name:
        named.append(Ingredient.match_key.in_({ingredients.match_key(n) for n in name}))
    if top:
        # A parent the viewer can't see counts as none.
        # Not correlated: it asks of every ingredient, not the outer one.
        visible = (
            select(Ingredient.id).where(visibility.ingredients_seen_by(viewer)).correlate(None)
        )
        parent = aliased(Ingredient)
        named.append(
            Ingredient.parent_id.is_(None)
            | ~exists().where(parent.id == Ingredient.parent_id, parent.id.in_(visible))
        )
    if q.strip():
        like = contains_pattern(" ".join(q.split()))
        named.append(
            Ingredient.name.ilike(like, escape="\\")
            | exists().where(
                IngredientAlias.ingredient_id == Ingredient.id,
                IngredientAlias.name.ilike(like, escape="\\"),
            )
        )
    uses = select(
        IngredientOption.ingredient_id,
        func.count(func.distinct(IngredientOption.recipe_id)).label("n"),
    ).where(IngredientOption.ingredient_id.is_not(None), visibility.options_seen_by(viewer))
    if q.strip() or name:
        # Counting only the ingredients that match what's typed: the picker
        # asks at every keystroke, and counting all of them first made each
        # answer as slow as the whole list.
        uses = uses.where(IngredientOption.ingredient_id.in_(select(Ingredient.id).where(*named)))
    uses = uses.group_by(IngredientOption.ingredient_id).subquery()
    if under:
        # The families of what's typed, and no others, for the reason
        # above. Measured 2026-11-17 on the check's database with 7,000
        # ingredients and 300,000 lines: a letter matching 5,252 took 0.22
        # seconds where the count above takes 0.13; a word matching 875,
        # 0.08 for 0.06.
        tree = ingredients.rooted_family(name="under_each", where=named)
        uses = (
            select(
                tree.c.root.label("ingredient_id"),
                func.count(func.distinct(IngredientOption.recipe_id)).label("n"),
            )
            .join(IngredientOption, IngredientOption.ingredient_id == tree.c.id)
            .where(visibility.options_seen_by(viewer))
            .group_by(tree.c.root)
            .subquery()
        )
    query = (
        select(Ingredient.id, Ingredient.name, func.coalesce(uses.c.n, 0), Ingredient.parent_id)
        .outerjoin(uses, uses.c.ingredient_id == Ingredient.id)
        .where(*named)
    )
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    order = (
        (func.lower(Ingredient.name), Ingredient.id)
        if sort == "name"
        else (func.coalesce(uses.c.n, 0).desc(), func.lower(Ingredient.name))
    )
    rows = (await session.execute(query.order_by(*order).offset(offset).limit(PAGE))).all()
    parents = {
        i: IngredientParent(id=i, name=n)
        for i, n in await session.execute(
            select(Ingredient.id, Ingredient.name).where(
                Ingredient.id.in_({p for *_, p in rows if p}),
                visibility.ingredients_seen_by(viewer),
            )
        )
    }
    aliases: dict[uuid.UUID, list[str]] = {}
    for i, name, region in await session.execute(
        select(IngredientAlias.ingredient_id, IngredientAlias.name, IngredientAlias.region)
        .where(IngredientAlias.ingredient_id.in_([r[0] for r in rows]))
        .order_by(IngredientAlias.ingredient_id, func.lower(IngredientAlias.name))
    ):
        aliases.setdefault(i, []).append(f"{name} ({region})" if region else name)
    return IngredientList(
        ingredients=[
            IngredientSummary(
                id=i, name=n, recipes=c, parent=parents.get(p), aliases=aliases.get(i, [])
            )
            for i, n, c, p in rows
        ],
        total=total or 0,
    )


async def as_signed_out(session, ingredient_id: uuid.UUID) -> IngredientOut | None:
    """The ingredient as someone signed out gets it from the route below,
    with the first page of its recipes, or None when they don't (only
    recipes that aren't everyone's use it, or it isn't there): what the
    server may write into a page before the browser does (pages.py)."""
    try:
        return await get_ingredient(
            ingredient_id, session, None, offset=0, under=False, order="rated", q="", limit=PAGE
        )
    except HTTPException as refused:
        if refused.status_code != status.HTTP_404_NOT_FOUND:
            raise
        return None


@router.get("/{ingredient_id}", response_model=IngredientOut)
async def get_ingredient(
    ingredient_id: uuid.UUID,
    session: Session,
    viewer: Viewer,
    offset: int = Query(0, ge=0),
    # List the recipes using anything under it too (Ray's wireframe:
    # "counting what's under it", with "Only this exact ingredient").
    under: bool = False,
    order: Order = "rated",
    # Only the recipes whose title has these words, as typed.
    q: str = Query("", max_length=200),
    limit: int = Query(PAGE, ge=1, le=PAGE),
) -> IngredientOut:
    ingredient = await session.scalar(
        select(Ingredient).where(
            Ingredient.id == ingredient_id, visibility.ingredients_seen_by(viewer)
        )
    )
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such ingredient.")
    exactly = IngredientOption.ingredient_id == ingredient_id
    named = (
        IngredientOption.ingredient_id.in_(ingredients.family(ingredient_id)) if under else exactly
    )
    typed = " ".join(q.split())
    recipes, listed_total = await recipes_where(
        session,
        Recipe.id.in_(select(IngredientOption.recipe_id).where(named)),
        visibility.recipes_seen_by(viewer),
        *titled(typed),
        offset=offset,
        limit=limit,
        by_rating=order == "rated",
        a_to_z=order == "title",
    )
    total = listed_total
    if under or typed:
        total = await session.scalar(
            select(func.count(func.distinct(IngredientOption.recipe_id))).where(
                exactly, visibility.options_seen_by(viewer)
            )
        )
    # Each listed recipe's line naming it, the first if several do.
    written: dict[uuid.UUID, str] = {}
    if recipes:
        for recipe_id, text in await session.execute(
            select(RecipeIngredient.recipe_id, RecipeIngredient.original_text)
            .join(IngredientOption, IngredientOption.recipe_ingredient_id == RecipeIngredient.id)
            .where(RecipeIngredient.recipe_id.in_([r.id for r in recipes]), named)
            .order_by(RecipeIngredient.recipe_id, RecipeIngredient.position)
        ):
            written.setdefault(recipe_id, text)
    for r in recipes:
        r.line = written.get(r.id)
    aliases = await session.execute(
        select(IngredientAlias.id, IngredientAlias.name)
        .where(IngredientAlias.ingredient_id == ingredient_id)
        .order_by(func.lower(IngredientAlias.name))
    )
    parent = await session.scalar(
        select(Ingredient).where(
            Ingredient.id == ingredient.parent_id, visibility.ingredients_seen_by(viewer)
        )
    )
    children = await session.execute(
        select(Ingredient.id, Ingredient.name)
        .where(Ingredient.parent_id == ingredient_id, visibility.ingredients_seen_by(viewer))
        .order_by(func.lower(Ingredient.name))
    )
    children = [Related(id=i, name=n) for i, n in children]
    family_total = total
    if children:
        family_total = await session.scalar(
            select(func.count(func.distinct(IngredientOption.recipe_id))).where(
                IngredientOption.ingredient_id.in_(ingredients.family(ingredient_id)),
                visibility.options_seen_by(viewer),
            )
        )
    sources, books = await across(
        session,
        select(IngredientOption.recipe_id).where(
            IngredientOption.ingredient_id.in_(ingredients.family(ingredient_id))
        ),
        viewer,
    )
    food = await session.get(FdcFood, ingredient.fdc_id) if ingredient.fdc_id else None
    same = []
    linked = [
        column == value
        for column, value in (
            (Ingredient.fdc_id, ingredient.fdc_id),
            (Ingredient.wikidata_id, ingredient.wikidata_id),
        )
        if value is not None
    ]
    if linked:
        same = [
            Related(id=i, name=n)
            for i, n in await session.execute(
                select(Ingredient.id, Ingredient.name)
                .where(
                    Ingredient.id != ingredient.id,
                    or_(*linked),
                    visibility.ingredients_seen_by(viewer),
                )
                .order_by(func.lower(Ingredient.name))
                .limit(20)
            )
        ]
    return IngredientOut(
        id=ingredient.id,
        name=ingredient.name,
        shopping_term=ingredient.shopping_term,
        fdc=_fdc_link(food) if food else None,
        wikidata=(
            WikidataLink(
                id=ingredient.wikidata_id,
                label=ingredient.wikidata_label,
                url=wikidata.item_url(ingredient.wikidata_id),
            )
            if ingredient.wikidata_id
            else None
        ),
        same_records=same,
        allergens=await for_ingredient(session, ingredient.id, viewer),
        producers=await producers_of(session, ingredient.id),
        aliases=[AliasOut(id=a, name=n) for a, n in aliases],
        parent=Related(id=parent.id, name=parent.name) if parent else None,
        children=children,
        recipes=recipes,
        total=total or 0,
        listed_total=listed_total,
        family_total=family_total or 0,
        sources=sources,
        books=books,
        most_with=await _most_with(session, ingredient_id, viewer),
        swaps=[
            swap_out(s)
            for s in await substitutions.listed(
                session, Substitution.from_ingredient_id == ingredient_id
            )
        ],
    )


def titled(typed: str) -> list[ColumnElement[bool]]:
    """The condition that a recipe's title has the words typed, as they
    were typed and whatever their case; none when nothing was."""
    return [Recipe.title.ilike(contains_pattern(typed), escape="\\")] if typed else []


async def across(session: Session, recipe_ids, viewer) -> tuple[int, int]:
    """How many sources the recipes are in, of those the viewer can see,
    and how many of those sources are books."""
    row = (
        await session.execute(
            select(
                func.count(func.distinct(Recipe.source_id)),
                func.count(func.distinct(Recipe.source_id)).filter(Source.kind == "book"),
            )
            .join(Source, Source.id == Recipe.source_id)
            .where(Recipe.id.in_(recipe_ids), visibility.recipes_seen_by(viewer))
        )
    ).one()
    return row[0] or 0, row[1] or 0


async def _most_with(session: Session, ingredient_id: uuid.UUID, viewer) -> list[Counted]:
    """The ingredients most often in a recipe with this one or anything
    under it, among the recipes the viewer can see. Each is counted with
    what's under it, as a search for it counts (butter's count has unsalted
    butter's recipes), so the number is how many a search with the two
    says use both.
    Left out: its own family and everything it counts as, which each of
    its recipes has by having it; and what is only ever its alternative on
    a line ("butter or margarine" doesn't put margarine with butter).

    Limits: an ingredient and one that counts as it can both be named
    (cheese, and cheddar under it), each with its own true count. And a
    recipe whose only use of the other is as this one's alternative isn't
    counted here, though a search with the two says it uses both.

    Timed on a made-up catalog of the live one's size (20,000 recipes,
    3,030 ingredients, 180,000 options), 2026-12-09: 33 to 57 ms for an
    ingredient in a tenth of the recipes, 21 ms for one in forty of them,
    most of that the list of what is under what. Not timed for one in half
    the recipes, nor on the live server."""
    own = ingredients.family(ingredient_id, name="with_own")
    above = ingredients.rooted_ancestry(ingredient_id, name="with_above")
    # Every ingredient with each one under it: (root, id).
    under = ingredients.rooted_family(name="with_under", where=[true()])
    it = aliased(IngredientOption)
    n = func.count(func.distinct(IngredientOption.recipe_id))
    rows = await session.execute(
        select(Ingredient.id, Ingredient.name, n)
        .join(under, under.c.root == Ingredient.id)
        .join(IngredientOption, IngredientOption.ingredient_id == under.c.id)
        .where(
            IngredientOption.recipe_id.in_(select(it.recipe_id).where(it.ingredient_id.in_(own))),
            IngredientOption.recipe_ingredient_id.not_in(
                select(it.recipe_ingredient_id).where(it.ingredient_id.in_(own))
            ),
            visibility.options_seen_by(viewer),
            # Its own family needs no leaving out: every line naming one of
            # them is a line of its own, left out above.
            Ingredient.id.not_in(select(above.c.id)),
        )
        .group_by(Ingredient.id, Ingredient.name)
        .order_by(n.desc(), func.lower(Ingredient.name), Ingredient.id)
        .limit(MOST_WITH)
    )
    return [Counted(id=i, name=name, recipes=count) for i, name, count in rows]


# Fixing the list


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class MergeInto(BaseModel):
    into: uuid.UUID


class Named(BaseModel):
    id: uuid.UUID
    name: str


async def _ingredient_or_404(session: Session, ingredient_id: uuid.UUID) -> Ingredient:
    ingredient = await session.get(Ingredient, ingredient_id)
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such ingredient.")
    return ingredient


def _taken(exc: ingredients.Taken) -> HTTPException:
    # The other ingredient, so the page can offer to merge into it.
    other = exc.ingredient
    return HTTPException(
        status.HTTP_409_CONFLICT,
        {
            "message": f"“{other.name}” is already an ingredient, or another name for one.",
            "ingredient": {"id": str(other.id), "name": other.name},
        },
    )


@router.patch("/{ingredient_id}", response_model=Named, dependencies=[SameOrigin])
async def rename_ingredient(
    ingredient_id: uuid.UUID, body: Rename, admin: ModeratorUser, session: Session
) -> Named:
    ingredient = await _ingredient_or_404(session, ingredient_id)
    try:
        await ingredients.rename(session, ingredient, body.name)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except ingredients.Taken as exc:
        raise _taken(exc) from None
    await session.commit()
    return Named(id=ingredient.id, name=ingredient.name)


@router.post("/{ingredient_id}/merge", response_model=Named, dependencies=[SameOrigin])
async def merge_ingredient(
    ingredient_id: uuid.UUID, body: MergeInto, admin: ModeratorUser, session: Session
) -> Named:
    """Merge this ingredient into another; answers with the one that's left."""
    source = await _ingredient_or_404(session, ingredient_id)
    target = await _ingredient_or_404(session, body.into)
    try:
        await ingredients.merge(session, source, target)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    await session.commit()
    return Named(id=target.id, name=target.name)


@router.delete(
    "/{ingredient_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[SameOrigin]
)
async def delete_ingredient(
    ingredient_id: uuid.UUID, admin: ModeratorUser, session: Session
) -> Response:
    ingredient = await _ingredient_or_404(session, ingredient_id)
    try:
        await ingredients.remove(session, ingredient)
    except ingredients.InUse:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Something still uses this ingredient. Merge it into another instead.",
        ) from None
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{ingredient_id}/aliases/{alias_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[SameOrigin],
)
async def delete_alias(
    ingredient_id: uuid.UUID, alias_id: uuid.UUID, admin: ModeratorUser, session: Session
) -> Response:
    """Stop matching lines by this name. Lines already matched keep their
    ingredient; new ones written this way become an ingredient of their own."""
    alias = await session.get(IngredientAlias, alias_id)
    if alias is None or alias.ingredient_id != ingredient_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such name for this ingredient.")
    await session.delete(alias)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _fdc_link(food: FdcFood) -> FdcLink:
    return FdcLink(
        fdc_id=food.fdc_id,
        description=food.description,
        data_type=food.data_type,
        category=food.category,
        url=fdc.food_url(food.fdc_id),
    )


class LinksIn(BaseModel):
    # Both, each time; None unlinks.
    fdc_id: int | None = None
    # A Wikidata ID, or a link to the item.
    wikidata: str | None = Field(None, max_length=300)


@router.put("/{ingredient_id}/links", response_model=Named, dependencies=[SameOrigin])
async def set_links(
    ingredient_id: uuid.UUID,
    body: LinksIn,
    admin: ModeratorUser,
    session: Session,
    transport: WikidataTransport,
) -> Named:
    """Link the ingredient to a FoodData Central food and a Wikidata item,
    or unlink it; answers with the ingredient."""
    ingredient = await session.scalar(
        select(Ingredient).where(
            Ingredient.id == ingredient_id, visibility.ingredients_seen_by(admin)
        )
    )
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such ingredient.")
    if body.fdc_id is not None and await session.get(FdcFood, body.fdc_id) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "No FoodData Central food has that ID here. Its generic foods are loaded from Admin.",
        )
    ingredient.fdc_id = body.fdc_id
    raw = (body.wikidata or "").strip()
    if not raw:
        ingredient.wikidata_id = ingredient.wikidata_label = None
    else:
        try:
            item = wikidata.parse_reference(raw)
        except wikidata.BadReference as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
        if item != ingredient.wikidata_id:
            try:
                found = await wikidata.labels([item], transport)
            except wikidata.Unavailable:
                raise HTTPException(
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                    "Wikidata didn't answer. Try again in a minute.",
                ) from None
            if item not in found:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"Wikidata has no item {item}."
                )
            ingredient.wikidata_id, ingredient.wikidata_label = item, found[item].label
    await session.commit()
    return Named(id=ingredient.id, name=ingredient.name)


class TermIn(BaseModel):
    # Nothing, or the name again: search for the name.
    term: str | None = Field(None, max_length=shops.MAX_TERM)


@router.put("/{ingredient_id}/shopping-term", response_model=Named, dependencies=[SameOrigin])
async def set_shopping_term(
    ingredient_id: uuid.UUID, body: TermIn, admin: ModeratorUser, session: Session
) -> Named:
    """What a Shop link searches a grocer for, when the name isn't what's
    on the shelf ("Egg": "eggs, large"); answers with the ingredient. One
    only a private recipe uses isn't a moderator's to change, or to learn
    of."""
    ingredient = await session.scalar(
        select(Ingredient).where(
            Ingredient.id == ingredient_id, visibility.ingredients_seen_by(admin)
        )
    )
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such ingredient.")
    ingredient.shopping_term = shops.shopping_term(body.term, ingredient.name)
    await session.commit()
    return Named(id=ingredient.id, name=ingredient.name)


class ParentIn(BaseModel):
    # None: under nothing.
    parent: uuid.UUID | None


@router.put("/{ingredient_id}/parent", response_model=Named, dependencies=[SameOrigin])
async def set_parent(
    ingredient_id: uuid.UUID, body: ParentIn, admin: ModeratorUser, session: Session
) -> Named:
    """Put this ingredient under another, or under nothing; answers with
    the ingredient."""
    ingredient = await _ingredient_or_404(session, ingredient_id)
    parent = await _ingredient_or_404(session, body.parent) if body.parent else None
    try:
        await ingredients.set_parent(session, ingredient, parent)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    await session.commit()
    return Named(id=ingredient.id, name=ingredient.name)
