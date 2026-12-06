"""Cuisines members suggest for a book (migration 0088). *Ray, 2026-12-06:
"we also need the ability to enter country/cuisine tags manually... I have a
book that is moroccan for example". Asked: any member, for any book;
moderators approve them in Review; a country typed becomes its cuisine.*

What's typed is named by cuisine_naming.py: a cuisine there is, a country
("india", Indian), an adjective ("moroccan"), or a new name as typed. A
moderator's own suggestion is applied at once (*Claude's choice*: they could
tag the book themselves, and would only approve it). Anyone else's waits in
Review, where a moderator may change its name before approving (*Ray: "admin
can override"*). Approving tags the book, adding the cuisine, with the
countries its name had, if there isn't one by that name yet; declining
drops it. Either way it's gone: the person who suggested it isn't told
(*Claude's choice*).

Only for a source anyone can see, published and not private: a private
collection's owner tags it themselves, and moderators never see it.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from openlarder import visibility
from openlarder.auth import CurrentUser, ModeratorUser, SameOrigin
from openlarder.countries import COUNTRIES
from openlarder.cuisine_naming import MAX_NAME, NoCuisine, name_cuisine
from openlarder.db import Session
from openlarder.models import CuisineSuggestion, Source, SourceTag, Tag, TagKind, User
from openlarder.tagging import TagOut, cuisines, source_tags

router = APIRouter(tags=["cuisines"])
# Waiting at once, per person: enough for a shelf's worth, not a flood.
MAX_WAITING = 50


class Typed(BaseModel):
    typed: str = Field(max_length=200)


class Country(BaseModel):
    code: str
    name: str


class Suggested(BaseModel):
    name: str
    countries: list[Country]
    # Applied already (a moderator's), or waiting.
    applied: bool
    # The book's tags, once applied.
    tags: list[TagOut] = []


def _countries(codes) -> list[Country]:
    return [Country(code=c, name=COUNTRIES.get(c, c)) for c in codes]


async def _public_source(session, source_id: uuid.UUID) -> Source:
    source = await session.scalar(
        select(Source).where(Source.id == source_id, visibility.sources_seen_by(None))
    )
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such source.")
    return source


async def _tag_named(session, name: str, countries: list[str]) -> Tag:
    """The cuisine by that name, or a new one of those countries."""
    tag = await session.scalar(
        select(Tag).where(Tag.kind == TagKind.CUISINE, func.lower(Tag.name) == name.lower())
    )
    if tag is None:
        tag = Tag(kind=TagKind.CUISINE, name=name, countries=countries)
        session.add(tag)
        await session.flush()
    return tag


async def _tag_source(session, source_id: uuid.UUID, tag: Tag) -> None:
    await session.execute(
        insert(SourceTag)
        .values(source_id=source_id, tag_id=tag.id)
        .on_conflict_do_nothing(index_elements=["source_id", "tag_id"])
    )


@router.post(
    "/api/sources/{source_id}/cuisines",
    response_model=Suggested,
    dependencies=[SameOrigin],
)
async def suggest(source_id: uuid.UUID, body: Typed, user: CurrentUser, session: Session):
    source = await _public_source(session, source_id)
    try:
        named = name_cuisine(body.typed, await cuisines(session))
    except NoCuisine as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    if named.existing and await session.scalar(
        select(func.count()).where(
            SourceTag.source_id == source.id, SourceTag.tag_id == named.existing
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, f"It's tagged {named.name} already.")
    countries = list(named.countries)
    if user.may_edit:
        await _tag_source(session, source.id, await _tag_named(session, named.name, countries))
        await session.commit()
        return Suggested(
            name=named.name,
            countries=_countries(countries),
            applied=True,
            tags=await source_tags(session, source.id),
        )
    waiting = await session.scalar(select(func.count()).where(CuisineSuggestion.user_id == user.id))
    if waiting >= MAX_WAITING:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"You have {MAX_WAITING} cuisines waiting already: once a moderator has"
            " looked at them, you can suggest more.",
        )
    added = await session.scalar(
        insert(CuisineSuggestion)
        .values(
            source_id=source.id,
            user_id=user.id,
            typed=" ".join(body.typed.split()),
            name=named.name,
            countries=countries,
        )
        .on_conflict_do_nothing(index_elements=["source_id", "name"])
        .returning(CuisineSuggestion.id)
    )
    if added is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{named.name} is suggested for it already.")
    await session.commit()
    return Suggested(name=named.name, countries=_countries(countries), applied=False)


@router.get("/api/sources/{source_id}/cuisines/suggested", response_model=list[str])
async def mine(source_id: uuid.UUID, user: CurrentUser, session: Session) -> list[str]:
    """The cuisines you've suggested for it that are waiting."""
    return list(
        await session.scalars(
            select(CuisineSuggestion.name)
            .join(Source, Source.id == CuisineSuggestion.source_id)
            .where(
                CuisineSuggestion.source_id == source_id,
                CuisineSuggestion.user_id == user.id,
                visibility.sources_seen_by(None),
            )
            .order_by(CuisineSuggestion.created_at)
        )
    )


class Waiting(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    source_title: str
    typed: str
    name: str
    countries: list[Country]
    # Whether a cuisine by that name is there already.
    exists: bool
    by: str | None
    created_at: datetime


@router.get("/api/review/cuisines", response_model=list[Waiting])
async def waiting(moderator: ModeratorUser, session: Session) -> list[Waiting]:
    """Oldest first; none for a source that has come to be hidden since."""
    known = {c.name.casefold() for c in await cuisines(session)}
    rows = await session.execute(
        select(CuisineSuggestion, Source.title, User.display_name)
        .join(Source, Source.id == CuisineSuggestion.source_id)
        .join(User, User.id == CuisineSuggestion.user_id)
        .where(visibility.sources_seen_by(None))
        .order_by(CuisineSuggestion.created_at, CuisineSuggestion.id)
    )
    return [
        Waiting(
            id=s.id,
            source_id=s.source_id,
            source_title=title,
            typed=s.typed,
            name=s.name,
            countries=_countries(s.countries),
            exists=s.name.casefold() in known,
            by=by,
            created_at=s.created_at,
        )
        for s, title, by in rows
    ]


class Decision(BaseModel):
    action: Literal["approve", "decline"]
    # The name to approve it as, if not the one suggested.
    name: str | None = Field(default=None, max_length=200)


@router.post("/api/review/cuisines/{suggestion_id}", status_code=204, dependencies=[SameOrigin])
async def decide(
    suggestion_id: uuid.UUID, body: Decision, moderator: ModeratorUser, session: Session
) -> None:
    found = await session.scalar(
        select(CuisineSuggestion)
        .join(Source, Source.id == CuisineSuggestion.source_id)
        .where(CuisineSuggestion.id == suggestion_id, visibility.sources_seen_by(None))
        .with_for_update(of=CuisineSuggestion)
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such suggestion.")
    if body.action == "approve":
        name = " ".join((body.name or found.name).split())
        if not name or len(name) > MAX_NAME:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Give the cuisine a name of at most {MAX_NAME} letters.",
            )
        # Renamed ("Persian" for Iranian), it keeps the countries it had.
        await _tag_source(
            session, found.source_id, await _tag_named(session, name, found.countries)
        )
    await session.delete(found)
    await session.commit()
