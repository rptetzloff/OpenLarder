"""Tags: course, cuisine, diet and technique, on sources and recipes.

Tags come from a fixed list per kind, which only admins add to (migration
0032 starts it). A source's tags are its recipes' too: a gluten-free book
tags every recipe in it. Whoever may change a source's recipes may tag the
source and its recipes (visibility.may_edit): admins, and for a family
collection its owner and its group's editors. *Ray, 2026-11-09.*
"""

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder import isbndb_subjects, visibility
from openlarder.auth import CurrentUser, ModeratorUser, SameOrigin
from openlarder.countries import COUNTRIES
from openlarder.cuisine_naming import NoCuisine, name_cuisine
from openlarder.db import Session
from openlarder.models import RecipeTag, Source, SourceTag, Tag, TagKind
from openlarder.routers.recipes import _catalog_write, _editable_source, _recipe_or_404
from openlarder.tagging import (
    MAX_TAGS,
    RecipeTagOut,
    TagOut,
    cuisines,
    order,
    recipe_tags,
    source_tags,
    tag_out,
)

router = APIRouter(tags=["tags"])


@router.get("/api/tags", response_model=list[TagOut])
async def list_tags(session: Session) -> list[TagOut]:
    """Every tag, diet first, then course, cuisine and technique, A to Z."""
    return [tag_out(t) for t in await session.scalars(select(Tag).order_by(*order()))]


class NewTag(BaseModel):
    kind: TagKind
    name: str = Field(max_length=60)


@router.post(
    "/api/tags",
    response_model=TagOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[SameOrigin],
)
async def add_tag(body: NewTag, admin: ModeratorUser, session: Session) -> TagOut:
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give the tag a name.")
    countries: list[str] = []
    # A cuisine is named as one typed for a book is (cuisine_naming.py):
    # "morocco" adds Moroccan, of Morocco (*Ray, 2026-12-06*).
    if body.kind == TagKind.CUISINE:
        try:
            named = name_cuisine(name, await cuisines(session))
        except NoCuisine as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        if named.existing:
            raise HTTPException(status.HTTP_409_CONFLICT, f"“{named.name}” is a tag already.")
        name, countries = named.name, list(named.countries)
    taken = await session.scalar(
        select(Tag).where(Tag.kind == body.kind, func.lower(Tag.name) == name.lower())
    )
    if taken is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"“{taken.name}” is a tag already.")
    tag = Tag(kind=body.kind, name=name, countries=countries)
    session.add(tag)
    await session.commit()
    return tag_out(tag)


class TagsIn(BaseModel):
    tags: list[uuid.UUID] = Field(default=[], max_length=MAX_TAGS)


async def _known(session: AsyncSession, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    wanted = list(dict.fromkeys(ids))
    found = set(await session.scalars(select(Tag.id).where(Tag.id.in_(wanted))))
    if missing := [i for i in wanted if i not in found]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"No such tag: {missing[0]}.")
    return wanted


@router.put(
    "/api/recipes/{recipe_id}/tags", response_model=list[RecipeTagOut], dependencies=[SameOrigin]
)
async def set_recipe_tags(
    recipe_id: uuid.UUID, body: TagsIn, user: CurrentUser, session: Session
) -> list[RecipeTagOut]:
    """The recipe's own tags, all of them: any not given are taken off. Its
    source's come with it regardless."""
    recipe = await _recipe_or_404(session, recipe_id, user)
    source = await _editable_source(session, recipe.source_id, user)
    # A contributor tags only their own recipes while they wait for review.
    _catalog_write(user, source, recipe)
    wanted = await _known(session, body.tags)
    await session.execute(delete(RecipeTag).where(RecipeTag.recipe_id == recipe.id))
    session.add_all(RecipeTag(recipe_id=recipe.id, tag_id=t) for t in wanted)
    await session.commit()
    return await recipe_tags(session, recipe)


@router.put("/api/sources/{source_id}/tags", response_model=list[TagOut], dependencies=[SameOrigin])
async def set_source_tags(
    source_id: uuid.UUID, body: TagsIn, user: CurrentUser, session: Session
) -> list[TagOut]:
    """The source's tags, all of them, which every recipe in it has too."""
    source: Source = await _editable_source(session, source_id, user)
    _catalog_write(user, source)
    if not visibility.may_tag_source(user, source):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only a moderator can change a published source's tags."
        )
    wanted = await _known(session, body.tags)
    await session.execute(delete(SourceTag).where(SourceTag.source_id == source.id))
    session.add_all(SourceTag(source_id=source.id, tag_id=t) for t in wanted)
    await session.flush()
    # A cuisine or diet ISBNdb's subjects suggested that it has now goes.
    await isbndb_subjects.sweep(session, only=[source.id])
    await session.commit()
    return await source_tags(session, source.id)


# A cuisine's countries (migration 0087): where its books go on a map of
# someone's cookbooks. *Ray, 2026-12-06: each cuisine names its countries,
# set by moderators; a regional one several.*


class Country(BaseModel):
    code: str
    name: str


class CuisineOut(BaseModel):
    id: uuid.UUID
    name: str
    countries: list[Country]


class CountriesIn(BaseModel):
    countries: list[str] = Field(default=[], max_length=len(COUNTRIES))


def _countries(codes: list[str]) -> list[Country]:
    """As the list has them, A to Z by name."""
    ranked = {code: n for n, code in enumerate(COUNTRIES)}
    return [
        Country(code=c, name=COUNTRIES[c])
        for c in sorted(set(codes), key=lambda c: ranked.get(c, len(ranked)))
        if c in COUNTRIES
    ]


def cuisine_out(tag: Tag) -> CuisineOut:
    return CuisineOut(id=tag.id, name=tag.name, countries=_countries(tag.countries))


@router.get("/api/countries", response_model=list[Country])
async def list_countries() -> list[Country]:
    """Every country a cuisine can name, A to Z by name (countries.py)."""
    return [Country(code=code, name=name) for code, name in COUNTRIES.items()]


@router.get("/api/cuisines", response_model=list[CuisineOut])
async def list_cuisines(session: Session) -> list[CuisineOut]:
    """Every cuisine, A to Z, with its countries."""
    found = await session.scalars(
        select(Tag).where(Tag.kind == TagKind.CUISINE).order_by(func.lower(Tag.name))
    )
    return [cuisine_out(t) for t in found]


@router.put(
    "/api/cuisines/{tag_id}/countries", response_model=CuisineOut, dependencies=[SameOrigin]
)
async def set_cuisine_countries(
    tag_id: uuid.UUID, body: CountriesIn, moderator: ModeratorUser, session: Session
) -> CuisineOut:
    """The cuisine's countries, all of them: any not given are taken off."""
    tag = await session.get(Tag, tag_id)
    if tag is None or tag.kind != TagKind.CUISINE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such cuisine.")
    codes = [c.strip().upper() for c in body.countries]
    if unknown := [c for c in codes if c not in COUNTRIES]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"No such country: {unknown[0]}."
        )
    tag.countries = [c.code for c in _countries(codes)]
    await session.commit()
    return cuisine_out(tag)
