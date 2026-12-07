"""Flagged recipes: listing flags, and dealing with them.

Admins see every flag; anyone signed in sees the flags on recipes they
added. Dealing with a flag is marking it fixed, after changing the recipe,
or dismissing it as wrong, with a reason; either records who and when, so
review can take the history over. Only an admin or whoever added the recipe
may deal with its flags. *Ray, 2026-11-07.*
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from openlarder import ingredients, lines, needs, title_order, typos, visibility
from openlarder.auth import CurrentUser, SameOrigin
from openlarder.db import Session
from openlarder.models import (
    FlagKind,
    Ingredient,
    IngredientOption,
    Recipe,
    RecipeFlag,
    RecipeIngredient,
    Source,
    User,
)

router = APIRouter(tags=["flags"])
# Twenty-five at a time (Ray's round 4 list, B5, 2026-11-14): 104 flags were a
# page of 9,975px on a phone.
PAGE = 25


class RecipeRef(BaseModel):
    id: uuid.UUID
    title: str
    source_id: uuid.UUID
    source_title: str


class FlagOut(BaseModel):
    id: uuid.UUID
    kind: str
    detail: str | None
    created_at: datetime
    resolved_at: datetime | None
    resolution: str | None
    note: str | None
    recipe: RecipeRef


class FlagPage(BaseModel):
    flags: list[FlagOut]
    # Open flags in this view, by kind, for the filter's counts.
    open_by_kind: dict[str, int]
    total: int


class Resolve(BaseModel):
    resolution: Literal["fixed", "dismissed"]
    note: str | None = Field(default=None, max_length=500)


def _visible(user: User, scope: str):
    """The recipes whose flags this person may see in this view."""
    if scope == "all":
        if not user.may_edit:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a moderator can see every flag.")
        return None
    return Recipe.created_by == user.id


def _out(flag: RecipeFlag, recipe: Recipe, book: Source) -> FlagOut:
    return FlagOut(
        id=flag.id,
        kind=flag.kind,
        detail=flag.detail,
        created_at=flag.created_at,
        resolved_at=flag.resolved_at,
        resolution=flag.resolution,
        note=flag.note,
        recipe=RecipeRef(
            id=recipe.id, title=recipe.title, source_id=book.id, source_title=book.title
        ),
    )


@router.get("/api/flags", response_model=FlagPage)
async def list_flags(
    user: CurrentUser,
    session: Session,
    scope: Literal["all", "mine"] = "mine",
    state: Literal["open", "dealt_with"] = "open",
    kind: FlagKind | None = None,
    offset: int = Query(0, ge=0),
) -> FlagPage:
    mine = _visible(user, scope)
    base = (
        select(RecipeFlag, Recipe, Source)
        .join(Recipe, Recipe.id == RecipeFlag.recipe_id)
        .join(Source, Source.id == Recipe.source_id)
        .where(visibility.recipes_seen_by(user))
    )
    if mine is not None:
        base = base.where(mine)
    counts_query = (
        select(RecipeFlag.kind, func.count())
        .join(Recipe, Recipe.id == RecipeFlag.recipe_id)
        .where(RecipeFlag.resolved_at.is_(None), visibility.recipes_seen_by(user))
        .group_by(RecipeFlag.kind)
    )
    if mine is not None:
        counts_query = counts_query.where(mine)
    open_by_kind = dict((await session.execute(counts_query)).all())

    filtered = base.where(
        RecipeFlag.resolved_at.is_(None) if state == "open" else RecipeFlag.resolved_at.is_not(None)
    )
    if kind is not None:
        filtered = filtered.where(RecipeFlag.kind == kind.value)
    total = await session.scalar(select(func.count()).select_from(filtered.subquery())) or 0
    rows = (
        await session.execute(
            filtered.order_by(
                title_order.key(Source.title), title_order.key(Recipe.title), RecipeFlag.created_at
            )
            .offset(offset)
            .limit(PAGE)
        )
    ).all()
    return FlagPage(
        flags=[_out(f, r, w) for f, r, w in rows], open_by_kind=open_by_kind, total=total
    )


@router.get("/api/recipes/{recipe_id}/flags", response_model=list[FlagOut])
async def recipe_flags(recipe_id: uuid.UUID, user: CurrentUser, session: Session) -> list[FlagOut]:
    """A recipe's flags, open first, for whoever may deal with them; others see none."""
    recipe = await session.get(Recipe, recipe_id)
    if recipe is None or not await visibility.can_see(
        session, user, await session.get_one(Source, recipe.source_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such recipe.")
    if not (user.may_edit or recipe.created_by == user.id):
        return []
    book = await session.get(Source, recipe.source_id)
    flags = (
        await session.scalars(
            select(RecipeFlag)
            .where(RecipeFlag.recipe_id == recipe_id)
            .order_by(RecipeFlag.resolved_at.nulls_first(), RecipeFlag.created_at)
        )
    ).all()
    return [_out(f, recipe, book) for f in flags]


@router.post("/api/flags/{flag_id}/resolve", response_model=FlagOut, dependencies=[SameOrigin])
async def resolve(
    flag_id: uuid.UUID, body: Resolve, user: CurrentUser, session: Session
) -> FlagOut:
    flag = await session.get(RecipeFlag, flag_id)
    recipe = await session.get(Recipe, flag.recipe_id) if flag else None
    if recipe is None or not await visibility.can_see(
        session, user, await session.get_one(Source, recipe.source_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such flag.")
    if not (user.may_edit or recipe.created_by == user.id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only a moderator or whoever added the recipe can do that."
        )
    if flag.resolved_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That flag has already been dealt with.")
    note = " ".join((body.note or "").split()) or None
    if body.resolution == "dismissed" and not note:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Say why the flag is wrong, so it can be checked.",
        )
    flag.resolution = body.resolution
    flag.note = note
    flag.resolved_by = user.id
    flag.resolved_at = func.now()
    await session.commit()
    await session.refresh(flag)
    return _out(flag, recipe, await session.get(Source, recipe.source_id))


async def _mean_equipment(session, recipe: Recipe, written: str, meant: str) -> None:
    """Make a recipe's need of the thing written so a need of the one
    meant, which is in the list. The thing written goes if no recipe needs
    it any more (needs.sweep)."""
    held = await needs.held_by(session, ingredients.match_key(meant))
    if held is None or held[0].assumed or not held[0].listed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"There's no “{meant}” in the equipment list any more. Dismiss it.",
        )
    target, wrong = held[0], ingredients.match_key(written)
    now = (await needs.of_recipes(session, [recipe.id])).get(recipe.id, [])
    if not any(thing.match_key == wrong for _, _, things in now for thing in things):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The recipe doesn't need “{written}” now. Mark it fixed, or dismiss it.",
        )
    typed = [
        needs.as_typed(detail, [target if thing.match_key == wrong else thing for thing in things])
        for _, detail, things in now
    ]
    await needs.write(session, recipe, typed, None)


@router.post("/api/flags/{flag_id}/apply", response_model=FlagOut, dependencies=[SameOrigin])
async def apply(flag_id: uuid.UUID, user: CurrentUser, session: Session) -> FlagOut:
    """Make the change a possible-typo flag suggests: the line is changed to
    the suggested name and matched to it, the misspelled ingredient goes if
    nothing else uses it, and the flag is marked fixed (typos.py). The same
    for a flag on equipment that isn't in the list: the need becomes one of
    the thing suggested."""
    flag = await session.get(RecipeFlag, flag_id, with_for_update=True)
    recipe = await session.get(Recipe, flag.recipe_id) if flag else None
    if recipe is None or not await visibility.can_see(
        session, user, await session.get_one(Source, recipe.source_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such flag.")
    if not visibility.may_change_recipe(user, recipe):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only a moderator can change a published recipe."
        )
    suggests = (FlagKind.POSSIBLE_TYPO.value, FlagKind.EQUIPMENT_TYPO.value)
    found = typos.parse(flag.detail) if flag.kind in suggests else None
    if found is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That flag has no change to make.")
    if flag.resolved_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That flag has already been dealt with.")
    written, meant = found
    if flag.kind == FlagKind.EQUIPMENT_TYPO.value:
        await _mean_equipment(session, recipe, written, meant)
        flag.resolution, flag.note = "fixed", f"Changed to “{meant}”."
        flag.resolved_by, flag.resolved_at = user.id, func.now()
        await session.commit()
        await session.refresh(flag)
        return _out(flag, recipe, await session.get(Source, recipe.source_id))
    target = (await ingredients.known_ids(session, {ingredients.match_key(meant)})).get(
        ingredients.match_key(meant)
    )
    if target is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"There's no ingredient “{meant}” any more. Dismiss it."
        )
    changed, left = False, set()
    for line in await session.scalars(
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_id == recipe.id)
        .order_by(RecipeIngredient.position)
    ):
        fixed = typos.corrected(line.original_text, written, meant)
        if fixed is None:
            continue
        rank = 1 + [o.name for o in lines.options(line.original_text)].index(written)
        option = await session.scalar(
            select(IngredientOption).where(
                IngredientOption.recipe_ingredient_id == line.id, IngredientOption.rank == rank
            )
        )
        if option is not None and option.ingredient_id not in (None, target):
            left.add(option.ingredient_id)
            option.ingredient_id = target
        line.original_text = fixed
        changed = True
        break
    if not changed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The recipe has no “{written}” now. Mark it fixed, or dismiss it.",
        )
    await session.flush()
    for ingredient_id in left:
        old = await session.get(Ingredient, ingredient_id)
        if old is not None:
            try:
                await ingredients.remove(session, old)
            except ingredients.InUse:
                pass
    flag.resolution, flag.note = "fixed", f"Changed to “{meant}”."
    flag.resolved_by, flag.resolved_at = user.id, func.now()
    await session.commit()
    await session.refresh(flag)
    return _out(flag, recipe, await session.get(Source, recipe.source_id))
