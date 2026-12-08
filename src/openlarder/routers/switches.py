"""Switching the public API and the data dumps on and off, for
administrators (switches.py). Each switch is in the edit history, and
undoing it there is an administrator's too (routers/history.py)."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from openlarder import switches
from openlarder.auth import AdminUser, SameOrigin
from openlarder.db import Session
from openlarder.models import SiteSwitch, User

router = APIRouter(prefix="/api/admin/switches", tags=["admin"])


class SwitchOut(BaseModel):
    key: switches.Key
    label: str
    enabled: bool
    updated_at: datetime
    # Who last switched it; None while it's as it started, or they've gone.
    updated_by: str | None


class Enabled(BaseModel):
    enabled: bool


async def _out(session) -> list[SwitchOut]:
    rows = (
        await session.execute(
            select(SiteSwitch, User.display_name)
            .outerjoin(User, User.id == SiteSwitch.updated_by)
            .order_by(SiteSwitch.key)
        )
    ).all()
    return [
        SwitchOut(
            key=row.key,
            label=row.label,
            enabled=row.enabled,
            updated_at=row.updated_at,
            updated_by=name,
        )
        for row, name in rows
    ]


@router.get("", response_model=list[SwitchOut])
async def list_switches(admin: AdminUser, session: Session) -> list[SwitchOut]:
    return await _out(session)


@router.put("/{key}", response_model=list[SwitchOut], dependencies=[SameOrigin])
async def switch(
    key: switches.Key, body: Enabled, admin: AdminUser, session: Session
) -> list[SwitchOut]:
    await switches.set_to(session, key, body.enabled, admin.id)
    return await _out(session)
