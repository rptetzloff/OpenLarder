"""A cover's color, taken once from its image (Ray's redesign spec,
2026-12-08, its 2.4): a book's spine on a shelf and the bar beside its
recipes are drawn in it. Where there's no image, or no color taken from it
yet, the page draws its own from the title (web/src/coverColor.ts).

Taken when routers/covers.py fetches an image to serve it, which is once per
Cloudflare cache; and for covers Cloudflare already holds, when an
administrator asks (POST /api/covers/colors), a number at a time.

The color is the commonest of six the image is reduced to (median cut, on a
24 by 36 copy): what the eye takes the cover to be, which for a white cover
with a photograph on it is white. An average was the other way, and gave
the muddy brown of every photograph of food.

Stored by the cover's address (models/covers.py), so it is only ever beside
the image it came from: ISBNdb's covers are shown on the site's pages only,
and so are their colors. isbndb.forget deletes those with the rest.
"""

import io
import logging
from collections.abc import Iterable

from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openlarder.models import CoverColor

log = logging.getLogger(__name__)

# A cover is never this big; anything bigger is refused before decoding.
MOST_PIXELS = 25_000_000
SMALL = (24, 36)
SHADES = 6


def taken(image: bytes) -> str | None:
    """The cover's color as "#rrggbb", or None for what isn't an image."""
    try:
        with Image.open(io.BytesIO(image)) as picture:
            if picture.width * picture.height > MOST_PIXELS:
                return None
            # A JPEG decodes at an eighth of its size or less: enough here.
            picture.draft("RGB", (SMALL[0] * 4, SMALL[1] * 4))
            small = picture.convert("RGB").resize(SMALL)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None
    reduced = small.quantize(colors=SHADES, method=Image.Quantize.MEDIANCUT)
    _, commonest = max(reduced.getcolors() or [(0, 0)])
    palette = reduced.getpalette() or [0, 0, 0]
    red, green, blue = palette[commonest * 3 : commonest * 3 + 3]
    return f"#{red:02x}{green:02x}{blue:02x}"


async def remember(session: AsyncSession, path: str, image: bytes) -> str | None:
    """The color of the cover served at path, taken and kept; committed.
    Never raises: a color is never worth a cover not being shown."""
    color = taken(image)
    if color is None:
        return None
    try:
        statement = insert(CoverColor).values(path=path, color=color)
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=[CoverColor.path],
                set_={"color": color, "taken_at": statement.excluded.taken_at},
            )
        )
        await session.commit()
    except Exception:  # noqa: BLE001 - logged, and the cover is served regardless
        log.exception("couldn't keep the color of %s", path)
        await session.rollback()
        return None
    return color


async def of(session: AsyncSession, paths: Iterable[str | None]) -> dict[str, str]:
    """The colors known of these covers, by address."""
    wanted = {p for p in paths if p}
    if not wanted:
        return {}
    rows = await session.execute(
        select(CoverColor.path, CoverColor.color).where(CoverColor.path.in_(wanted))
    )
    return dict(rows.all())


async def forget_isbndb(session: AsyncSession) -> None:
    """Every color taken from one of ISBNdb's covers (isbndb.forget)."""
    await session.execute(delete(CoverColor).where(CoverColor.path.like("/covers/isbndb/%")))
