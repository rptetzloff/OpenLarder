"""Takedown requests: the form on /takedown, and the administrators' page.

*Ray, 2026-12-06*, asked whether copyright takedowns should go to an email
address: "just have an admin page/form for it". Hardcover's terms ask a
site showing its covers to have a takedown policy (hardcover.py); the
Terms say what a request needs, and this is where it's sent.

Two kinds: something here copies the sender's work ("takedown"), or
something they added was taken down and they say it shouldn't have been
("mistake"). Anyone may send one, signed in or not, limited per day like
reports (routers/reports.py), with the same field people never see to
catch bots. Only administrators see them, since they hold a name and an
email address. What's done about one (a cover chosen away on the book's
Covers section, a record edited or removed) is done where it's shown; here
it's marked done or declined, saying what or why.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from openlarder import daily, usage
from openlarder.auth import AdminUser, SameOrigin, Viewer
from openlarder.db import Session
from openlarder.models import TakedownRequest, User
from openlarder.ratelimit import _address

router = APIRouter(tags=["takedowns"])
Kind = Literal["takedown", "mistake"]
State = Literal["open", "done", "declined"]
# Requests a day: more than a person with a real claim sends, as reports'.
ANONYMOUS_PER_DAY = 5
SIGNED_IN_PER_DAY = 20


class TakedownIn(BaseModel):
    kind: Kind
    work: str = Field(min_length=1, max_length=2000)
    pages: str = Field(min_length=1, max_length=4000)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    # The statement the Terms ask for; nothing is sent without it.
    good_faith: Literal[True]
    # Never shown to people; a bot fills it in.
    website: str | None = None


class Sent(BaseModel):
    ok: bool = True


def _tidy(text: str) -> str:
    """Runs of spaces as one, but the lines kept: pages come a line each."""
    return "\n".join(" ".join(line.split()) for line in text.strip().splitlines()).strip()


@router.post("/api/takedowns", response_model=Sent, status_code=201, dependencies=[SameOrigin])
async def send(body: TakedownIn, request: Request, session: Session, viewer: Viewer) -> Sent:
    if body.website:
        return Sent()
    sender = f"user:{viewer.id}" if viewer else f"ip:{usage.pseudonym(_address(request))}"
    limit = SIGNED_IN_PER_DAY if viewer else ANONYMOUS_PER_DAY
    if not await daily.take(session, "takedown", sender, limit):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"{limit} requests a day" + ("." if viewer else " without signing in."),
        )
    said = {k: _tidy(getattr(body, k)) for k in ("work", "pages", "name", "email")}
    if not all(said.values()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Every field is needed.")
    session.add(TakedownRequest(kind=body.kind, sender_id=viewer.id if viewer else None, **said))
    await session.commit()
    return Sent()


class TakedownOut(BaseModel):
    id: uuid.UUID
    kind: Kind
    work: str
    pages: str
    name: str
    email: str
    # The account's display name, if it was sent signed in.
    by: str | None
    status: State
    resolution: str | None
    created_at: datetime


class TakedownPage(BaseModel):
    requests: list[TakedownOut]
    counts: dict[str, int]


@router.get("/api/admin/takedowns", response_model=TakedownPage)
async def queue(admin: AdminUser, session: Session, state: State = "open") -> TakedownPage:
    rows = list(
        await session.scalars(
            select(TakedownRequest)
            .where(TakedownRequest.status == state)
            .order_by(
                TakedownRequest.created_at
                if state == "open"
                else TakedownRequest.resolved_at.desc()
            )
            .limit(200)
        )
    )
    names = dict(
        (
            await session.execute(
                select(User.id, User.display_name).where(
                    User.id.in_({r.sender_id for r in rows if r.sender_id})
                )
            )
        ).all()
    )
    counts = dict(
        (
            await session.execute(
                select(TakedownRequest.status, func.count()).group_by(TakedownRequest.status)
            )
        ).all()
    )
    return TakedownPage(
        requests=[
            TakedownOut(
                id=r.id,
                kind=r.kind,  # type: ignore[arg-type]
                work=r.work,
                pages=r.pages,
                name=r.name,
                email=r.email,
                by=names.get(r.sender_id),
                status=r.status,  # type: ignore[arg-type]
                resolution=r.resolution,
                created_at=r.created_at,
            )
            for r in rows
        ],
        counts=counts,
    )


class Decision(BaseModel):
    action: Literal["done", "declined"]
    note: str | None = Field(default=None, max_length=1000)


@router.post("/api/admin/takedowns/{request_id}", status_code=204, dependencies=[SameOrigin])
async def decide(request_id: uuid.UUID, body: Decision, admin: AdminUser, session: Session) -> None:
    row = await session.get(TakedownRequest, request_id, with_for_update=True)
    if row is None or row.status != "open":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such open request.")
    row.status = body.action
    row.resolution = " ".join((body.note or "").split()) or None
    row.resolved_by, row.resolved_at = admin.id, func.now()
    await session.commit()
