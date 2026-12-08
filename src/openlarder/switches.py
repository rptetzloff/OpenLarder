"""Whether the public API and the data dumps are open (migration 0094).

*Ray, 2026-12-08: "we need the option to turn off the public dumps and api
easily".* An administrator switches each on Admin; no redeploy.

**The API off** refuses every program reading /api from outside the site,
with a key or without (*Ray, 2026-12-08*), in ratelimit.py. The site's own
pages go on working, since they read the same API, and so do search
engines' verified crawlers, which read the pages. What tells a page's
request from a program's is a header a browser sets (Sec-Fetch-Site), and a
program can send it too: this closes the API to anyone using it as
documented, and is not a lock against someone set on copying a browser.
`/api/docs` says it's switched off.

**The dumps off** stops the weekly build, refuses building one from Admin,
and lists none at /data or /api/dumps. The files already built stay in the
bucket (*Ray, 2026-12-08*), so switching back on lists them again; anyone
who kept a file's address can still download it until the bucket's public
reading is turned off in Cloudflare. Pruning a year's old ones goes on.

**Read every ten seconds.** The rows are kept in the process for 10
seconds, so an outside request doesn't ask the database each time and
another worker sees a change within that; set() and reset() forget them at
once in the process that changed one. Ten, not shops' sixty: switching off
is wanted to take effect when it's pressed.
"""

import time
import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder.models import SiteSwitch

Key = Literal["api", "dumps"]
TTL = 10.0

_kept: tuple[float, dict[str, bool]] | None = None


def reset() -> None:
    """Forget the rows kept, so the next asking reads them again."""
    global _kept
    _kept = None


async def states(session: AsyncSession) -> dict[str, bool]:
    """Each switch's key and whether it's on. A switch with no row is on:
    the site was open before there were switches."""
    global _kept
    if _kept is None or time.monotonic() - _kept[0] > TTL:
        rows = (await session.execute(select(SiteSwitch.key, SiteSwitch.enabled))).all()
        _kept = (time.monotonic(), {"api": True, "dumps": True, **dict(rows)})
    return _kept[1]


async def is_on(session: AsyncSession, key: Key) -> bool:
    return (await states(session))[key]


async def set_to(session: AsyncSession, key: Key, enabled: bool, by: uuid.UUID) -> None:
    """Switch one, by an administrator, and commit."""
    row = await session.scalar(select(SiteSwitch).where(SiteSwitch.key == key))
    if row is None:
        raise LookupError(key)
    if row.enabled != enabled:
        row.enabled = enabled
        row.updated_by = by
        row.updated_at = datetime.now(UTC)
    await session.commit()
    reset()
