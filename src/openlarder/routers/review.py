"""Review: moderators approve what contributors add, or send it back with
a reason (migration 0041). *Ray, 2026-11-10:* each book and recipe on its
own, with an "approve all" for a book; one sent back waits for its
contributor to fix it, and is waiting again once they change it.

Also the contributor's side: what of theirs is waiting or was sent back,
and the agreement they accept before adding anything.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.orm import aliased

from openlarder import (
    agreement,
    equipment_rules,
    isbndb_authors,
    isbndb_editions,
    isbndb_subjects,
    isbndb_titles,
    title_rules,
    trust,
    visibility,
)
from openlarder.auth import CurrentUser, ModeratorUser, SameOrigin
from openlarder.db import Session
from openlarder.models import (
    CuisineSuggestion,
    Equipment,
    EquipmentOption,
    Ingredient,
    IngredientOption,
    Proposal,
    Recipe,
    Source,
    User,
)
from openlarder.routers.auth import Config

router = APIRouter(tags=["review"])
WAITING = ("pending", "returned")


class Named(BaseModel):
    id: uuid.UUID
    name: str


class Item(BaseModel):
    id: uuid.UUID
    title: str
    review: str
    review_note: str | None
    by: str | None
    created_at: datetime
    # A recipe's ingredients no published recipe uses yet: new to the
    # catalog with it, for a moderator to keep or merge into another.
    new_ingredients: list[Named] = []
    # And its equipment that isn't in the list, the same way.
    new_equipment: list[Named] = []


class Group(BaseModel):
    """A source, and its recipes waiting for review."""

    source: Item
    kind: str
    recipes: list[Item]


class Queue(BaseModel):
    groups: list[Group]
    # Waiting for a moderator: books and recipes (not those sent back) and
    # proposed changes.
    pending: int


async def _names(session, ids) -> dict[uuid.UUID, str | None]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(
        (await session.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all()
    )


def _item(row: Source | Recipe, names) -> Item:
    return Item(
        id=row.id,
        title=row.title,
        review=row.review,
        review_note=row.review_note,
        by=names.get(row.created_by),
        created_at=row.created_at,
    )


async def _new_ingredients(session, recipe_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Named]]:
    """Each recipe's ingredients that no published recipe of a public,
    published source uses: the ones it brings into the catalog. The matching
    flow's last step (SCOPING.md): a moderator keeps each, or merges it into
    the ingredient it's another name for."""
    if not recipe_ids:
        return {}
    used = aliased(IngredientOption)
    public = (
        select(used.id)
        .join(Recipe, Recipe.id == used.recipe_id)
        .join(Source, Source.id == Recipe.source_id)
        .where(
            used.ingredient_id == Ingredient.id,
            Recipe.review == "published",
            Source.review == "published",
            Source.private.is_(False),
        )
    )
    rows = await session.execute(
        select(IngredientOption.recipe_id, Ingredient.id, Ingredient.name)
        .distinct()
        .join(Ingredient, Ingredient.id == IngredientOption.ingredient_id)
        .where(IngredientOption.recipe_id.in_(recipe_ids), ~exists(public))
        .order_by(IngredientOption.recipe_id, Ingredient.name)
    )
    found: dict[uuid.UUID, list[Named]] = {}
    for recipe_id, ingredient_id, name in rows:
        found.setdefault(recipe_id, []).append(Named(id=ingredient_id, name=name))
    return found


async def _groups(session, source_filter, recipe_filter) -> list[Group]:
    recipes = list(
        await session.scalars(
            select(Recipe).where(recipe_filter).order_by(Recipe.created_at).limit(500)
        )
    )
    sources = list(
        await session.scalars(
            select(Source)
            .where(or_(source_filter, Source.id.in_({r.source_id for r in recipes})))
            .order_by(Source.created_at)
            .limit(500)
        )
    )
    names = await _names(session, [r.created_by for r in recipes] + [s.created_by for s in sources])
    new = await _new_ingredients(session, [r.id for r in recipes])
    new_kit = await _new_equipment(session, [r.id for r in recipes])
    by_source: dict[uuid.UUID, list[Item]] = {}
    for r in recipes:
        item = _item(r, names)
        item.new_ingredients = new.get(r.id, [])
        item.new_equipment = new_kit.get(r.id, [])
        by_source.setdefault(r.source_id, []).append(item)
    return [
        Group(source=_item(s, names), kind=s.kind, recipes=by_source.get(s.id, [])) for s in sources
    ]


async def _new_equipment(session, recipe_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Named]]:
    """Each recipe's equipment that isn't in the list and that no published
    recipe of a public, published source needs: what it brings in, as
    _new_ingredients finds its ingredients (*Ray's equipment spec,
    2026-11-15: a new thing "goes through the same review"; Ray,
    2026-11-16: equipment is treated as ingredients are*). A moderator
    keeps each, which leaves it a thing its recipes brought and not one of
    the list's, or merges it into the thing it's another name for."""
    if not recipe_ids:
        return {}
    needed = aliased(EquipmentOption)
    public = (
        select(needed.id)
        .join(Recipe, Recipe.id == needed.recipe_id)
        .join(Source, Source.id == Recipe.source_id)
        .where(
            needed.equipment_id == Equipment.id,
            Recipe.review == "published",
            Source.review == "published",
            Source.private.is_(False),
        )
    )
    rows = await session.execute(
        select(EquipmentOption.recipe_id, Equipment.id, Equipment.name)
        .distinct()
        .join(Equipment, Equipment.id == EquipmentOption.equipment_id)
        .where(
            EquipmentOption.recipe_id.in_(recipe_ids),
            Equipment.listed.is_(False),
            ~exists(public),
        )
        .order_by(EquipmentOption.recipe_id, Equipment.name)
    )
    found: dict[uuid.UUID, list[Named]] = {}
    for recipe_id, equipment_id, name in rows:
        found.setdefault(recipe_id, []).append(Named(id=equipment_id, name=name))
    return found


@router.get("/api/review", response_model=Queue)
async def queue(moderator: ModeratorUser, session: Session) -> Queue:
    """Everything waiting or sent back, by source, oldest first."""
    groups = await _groups(
        session,
        Source.review.in_(WAITING),
        Recipe.review.in_(WAITING),
    )
    pending = (
        (await session.scalar(select(func.count()).where(Source.review == "pending")))
        + await session.scalar(select(func.count()).where(Recipe.review == "pending"))
        + await session.scalar(select(func.count()).where(Proposal.status == "open"))
        # Cuisines members suggest (routers/cuisine_suggestions.py), of a
        # source still anyone's to see.
        + await session.scalar(
            select(func.count())
            .select_from(CuisineSuggestion)
            .join(Source, Source.id == CuisineSuggestion.source_id)
            .where(visibility.sources_seen_by(None))
        )
    )
    return Queue(groups=groups, pending=pending)


class Decision(BaseModel):
    action: Literal["approve", "return"]
    # Why it's sent back; the contributor reads it.
    note: str | None = Field(default=None, max_length=500)


def _decide(row: Source | Recipe, body: Decision, moderator: User) -> None:
    if row.review == "published":
        raise HTTPException(status.HTTP_409_CONFLICT, "That's published already.")
    if body.action == "return":
        note = " ".join((body.note or "").split())
        if not note:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Say what needs fixing, for the contributor."
            )
        row.review, row.review_note = "returned", note
    else:
        row.review, row.review_note = "published", None
    row.reviewed_by, row.reviewed_at = moderator.id, func.now()


async def _source(session, source_id: uuid.UUID) -> Source:
    source = await session.get(Source, source_id, with_for_update=True)
    if source is None or source.kind == "family":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such source.")
    return source


@router.post("/api/review/sources/{source_id}", response_model=Item, dependencies=[SameOrigin])
async def decide_source(
    source_id: uuid.UUID, body: Decision, moderator: ModeratorUser, session: Session
) -> Item:
    source = await _source(session, source_id)
    _decide(source, body, moderator)
    # Publishing it links the requests for it (migration 0050); they stay
    # open until someone marks them done (Ray, 2026-11-10).
    if body.action == "approve":
        # Anyone can see it now: its title is read as a new book's is, and
        # its published recipes' for the equipment they suggest.
        await session.flush()
        await title_rules.sweep(session, only=[source.id])
        await isbndb_titles.sweep(session, only=[source.id])
        await isbndb_authors.sweep(session, only=[source.id])
        await isbndb_editions.sweep(session, only=[source.id])
        await isbndb_subjects.sweep(session, only=[source.id])
        await equipment_rules.sweep(session, sources=[source.id])
    await session.commit()
    await session.refresh(source)
    return _item(source, await _names(session, [source.created_by]))


@router.post("/api/review/recipes/{recipe_id}", response_model=Item, dependencies=[SameOrigin])
async def decide_recipe(
    recipe_id: uuid.UUID,
    body: Decision,
    moderator: ModeratorUser,
    session: Session,
    settings: Config,
) -> Item:
    recipe = await session.get(Recipe, recipe_id, with_for_update=True)
    if recipe is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such recipe.")
    _decide(recipe, body, moderator)
    if body.action == "approve":
        await session.flush()
        # Enough approved now to be trusted (trust.py)?
        await trust.consider(session, recipe.created_by, settings)
        # Anyone can see it now, if its source is published: what its title
        # suggests it needs goes to the queue (equipment_rules.py).
        await equipment_rules.sweep(session, recipes=[recipe.id])
    await session.commit()
    await session.refresh(recipe)
    return _item(recipe, await _names(session, [recipe.created_by]))


class Approved(BaseModel):
    source: bool
    recipes: int


@router.post(
    "/api/review/sources/{source_id}/approve-all",
    response_model=Approved,
    dependencies=[SameOrigin],
)
async def approve_all(
    source_id: uuid.UUID, moderator: ModeratorUser, session: Session, settings: Config
) -> Approved:
    """The source, if it's waiting, and every recipe of it that's waiting;
    those sent back stay with their contributor."""
    source = await _source(session, source_id)
    makers = set(
        await session.scalars(
            select(Recipe.created_by).where(
                Recipe.source_id == source_id, Recipe.review == "pending"
            )
        )
    )
    published_source = source.review == "pending"
    if published_source:
        _decide(source, Decision(action="approve"), moderator)
    result = await session.execute(
        update(Recipe)
        .where(Recipe.source_id == source.id, Recipe.review == "pending")
        .values(
            review="published", review_note=None, reviewed_by=moderator.id, reviewed_at=func.now()
        )
    )
    await session.flush()
    for maker in makers:
        await trust.consider(session, maker, settings)
    if published_source:
        await title_rules.sweep(session, only=[source.id])
        await isbndb_titles.sweep(session, only=[source.id])
        await isbndb_authors.sweep(session, only=[source.id])
        await isbndb_editions.sweep(session, only=[source.id])
        await isbndb_subjects.sweep(session, only=[source.id])
    # Its recipes are published now, whether or not the source just was.
    await equipment_rules.sweep(session, sources=[source.id])
    await session.commit()
    return Approved(source=published_source, recipes=result.rowcount)


# The contributor's side


@router.get("/api/account/contributions", response_model=list[Group])
async def mine(user: CurrentUser, session: Session) -> list[Group]:
    """What you've added that's waiting for review or was sent back."""
    return await _groups(
        session,
        (Source.created_by == user.id) & Source.review.in_(WAITING),
        (Recipe.created_by == user.id) & Recipe.review.in_(WAITING),
    )


class AgreementOut(BaseModel):
    version: str
    points: list[str]


@router.get("/api/agreement", response_model=AgreementOut)
async def read_agreement() -> AgreementOut:
    return AgreementOut(version=agreement.VERSION, points=agreement.POINTS)


class Accept(BaseModel):
    version: str


@router.post("/api/account/agreement", status_code=204, dependencies=[SameOrigin])
async def accept(body: Accept, user: CurrentUser, session: Session) -> None:
    """Accept the agreement as it reads now; an older version's acceptance
    doesn't count, so the page asks again."""
    if body.version != agreement.VERSION:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The agreement has changed. Read it again before accepting."
        )
    user.agreed_at, user.agreed_version = func.now(), agreement.VERSION
    await session.commit()


class TrustOut(BaseModel):
    trusted: bool
    # earned, granted, withheld, or none yet.
    trust: str | None
    recipes: int
    books: int
    needs_recipes: int
    needs_books: int


@router.get("/api/account/trust", response_model=TrustOut)
async def my_trust(user: CurrentUser, session: Session, settings: Config) -> TrustOut:
    """How near you are to adding without waiting for review (trust.py)."""
    return TrustOut(**(await trust.progress(session, user, settings)).__dict__)
