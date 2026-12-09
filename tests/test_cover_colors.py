"""A cover's color, taken from its image and kept by its address
(cover_colors.py, models/covers.py, routers/covers.py). *Ray's redesign
spec, 2026-12-08*, its 2.4."""

import io

import httpx2
import pytest
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from openlarder import cover_colors, isbndb
from openlarder.main import app
from openlarder.routers.covers import covers_transport

TERRACOTTA, GREEN = (0xB5, 0x53, 0x2C), (0x2E, 0x4A, 0x3B)


def _picture(main, other, fmt="PNG", size=(60, 90)) -> bytes:
    """Mostly one color, with a block of another in its top corner."""
    picture = Image.new("RGB", size, main)
    picture.paste(other, (0, 0, size[0] // 3, size[1] // 4))
    out = io.BytesIO()
    picture.save(out, fmt)
    return out.getvalue()


# Taking it


def test_the_color_is_the_one_most_of_the_cover_is() -> None:
    assert cover_colors.taken(_picture(TERRACOTTA, GREEN)) == "#b5532c"
    assert cover_colors.taken(_picture(GREEN, TERRACOTTA)) == "#2e4a3b"


def test_a_jpeg_comes_out_near_its_color() -> None:
    # A JPEG isn't exact; within a few steps of each channel is the claim.
    hex_color = cover_colors.taken(_picture(TERRACOTTA, GREEN, fmt="JPEG", size=(300, 450)))
    got = tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    assert all(abs(a - b) <= 6 for a, b in zip(got, TERRACOTTA, strict=True)), hex_color


@pytest.mark.parametrize("bytes_", [b"", b"\xff\xd8\xff\xe0not-really-a-jpeg", b"<html>"])
def test_what_isnt_an_image_has_no_color(bytes_) -> None:
    assert cover_colors.taken(bytes_) is None


@pytest.mark.parametrize(
    ("path", "color"),
    [
        ("https://elsewhere/1.jpg", "#aabbcc"),
        ("/covers/1-M.jpg", "red"),
        ("/covers/1-M.jpg", "#ABC"),
    ],
)
async def test_the_database_refuses_what_isnt_a_color_of_ours(adb, path, color) -> None:
    with pytest.raises(IntegrityError):
        await adb.execute(
            text("INSERT INTO cover_colors (path, color) VALUES (:p, :c)"), {"p": path, "c": color}
        )


# Kept when a cover is served, and sent with the book


class Covers:
    def __init__(self, image: bytes) -> None:
        self.image = image
        self.asked = 0

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.asked += 1
        return httpx2.Response(200, content=self.image, headers={"content-type": "image/jpeg"})


@pytest.fixture
def served(configure) -> Covers:
    fake = Covers(_picture(TERRACOTTA, GREEN))
    app.dependency_overrides[covers_transport] = lambda: httpx2.MockTransport(fake.handle)
    return fake


@pytest.fixture
async def pink_cake(adb) -> str:
    source = await adb.scalar(text("INSERT INTO sources (title) VALUES ('Pink Cake') RETURNING id"))
    await adb.execute(
        text("INSERT INTO editions (source_id, open_library_cover_id) VALUES (:s, 14125211)"),
        {"s": source},
    )
    return str(source)


async def _listed(client, source_id: str) -> dict:
    found = (await client.get("/api/sources", params={"limit": 100})).json()["sources"]
    return next(s for s in found if s["id"] == source_id)


async def test_a_served_cover_gives_the_book_its_color(client, served, pink_cake) -> None:
    before = await _listed(client, pink_cake)
    assert before["cover_url"] == "/covers/14125211-M.jpg"
    assert before["cover_color"] is None
    assert (await client.get("/covers/14125211-M.jpg")).status_code == 200
    assert (await _listed(client, pink_cake))["cover_color"] == "#b5532c"


async def test_a_cover_that_isnt_an_image_is_served_without_one(client, served, pink_cake) -> None:
    served.image = b"\xff\xd8\xff\xe0not-really-a-jpeg"
    response = await client.get("/covers/14125211-M.jpg")
    assert response.status_code == 200
    assert response.content == served.image
    assert (await _listed(client, pink_cake))["cover_color"] is None


async def test_a_new_cover_is_a_new_color(client, adb, served, pink_cake) -> None:
    await client.get("/covers/14125211-M.jpg")
    # Another cover for the edition: its address is new, and so is its color.
    await adb.execute(text("UPDATE editions SET open_library_cover_id = 999"))
    listed = await _listed(client, pink_cake)
    assert (listed["cover_url"], listed["cover_color"]) == ("/covers/999-M.jpg", None)
    served.image = _picture(GREEN, TERRACOTTA)
    await client.get("/covers/999-M.jpg")
    assert (await _listed(client, pink_cake))["cover_color"] == "#2e4a3b"


# ISBNdb's: on the site's pages only, and forgotten with the rest


@pytest.fixture
async def outside(configure):
    """A program, not the site's pages: no Sec-Fetch-Site."""
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        yield c


async def test_a_color_from_isbndbs_cover_is_the_sites_only(
    client, outside, adb, pink_cake
) -> None:
    edition = await adb.scalar(text("SELECT id FROM editions"))
    await adb.execute(
        text(
            "INSERT INTO isbndb_records (edition_id, found, authors, image_url)"
            " VALUES (:e, true, '{}', 'https://images.isbndb.com/covers/1.jpg')"
        ),
        {"e": edition},
    )
    site = await _listed(client, pink_cake)
    assert site["cover_url"].startswith("/covers/isbndb/")
    await adb.execute(
        text("INSERT INTO cover_colors (path, color) VALUES (:p, '#123456'), (:o, '#654321')"),
        {"p": site["cover_url"], "o": "/covers/14125211-M.jpg"},
    )
    assert (await _listed(client, pink_cake))["cover_color"] == "#123456"
    # A program is shown Open Library's cover, and that cover's color.
    program = await _listed(outside, pink_cake)
    assert (program["cover_url"], program["cover_color"]) == ("/covers/14125211-M.jpg", "#654321")
    await isbndb.forget(adb)
    left = (await adb.execute(text("SELECT path FROM cover_colors"))).scalars().all()
    assert left == ["/covers/14125211-M.jpg"]


# Taken for the covers Cloudflare already holds


async def test_an_administrator_has_the_rest_taken(people, adb, served, pink_cake) -> None:
    mo, ad = await people("mo", role="moderator"), await people("ad", role="admin")
    assert (await mo.post("/api/covers/colors")).status_code == 403
    before = (await ad.get("/api/covers")).json()
    assert (before["covers_shown"], before["colors_taken"]) == (1, 0)
    after = (await ad.post("/api/covers/colors")).json()
    assert (after["covers_shown"], after["colors_taken"]) == (1, 1)
    assert served.asked == 1
    # Nothing left to take: nothing is fetched again.
    await ad.post("/api/covers/colors")
    assert served.asked == 1
