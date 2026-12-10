"""Covers from Hardcover beside Open Library's (hardcover.py,
edition_covers.py, routers/covers.py). *Ray, 2026-12-06: Hardcover's are
"way better covers generally".*"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from fake_hardcover import JPEG, PNG, TOKEN
from fake_openlibrary import PINK_CAKE
from openlarder import hardcover

UK = "9781399611329"


async def _edition(adb, isbn13=PINK_CAKE):
    return str(await adb.scalar(text("SELECT id FROM editions WHERE isbn13 = :i"), {"i": isbn13}))


async def test_a_book_added_shows_hardcovers_cover(people, client, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    url = hc.add(PINK_CAKE)
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    # Asked once, by ISBN, with the token.
    assert hc.asked == [[PINK_CAKE]] and hc.auth == {f"Bearer {TOKEN}"}
    edition = await _edition(adb)
    served = f"/covers/hc/{edition}-{hardcover.digest(url)}.jpg"

    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == served
    assert page["hardcover_cover_url"] == served
    assert (
        page["open_library_cover_url"].startswith("/covers/")
        and "/hc/" not in (page["open_library_cover_url"])
    )
    assert page["cover_choice"] is None
    listed = (await client.get("/api/sources")).json()
    assert [b["cover_url"] for b in listed["sources"] if b["id"] == book] == [served]

    # Served from here, kept for good, as Hardcover asks of a site with ads.
    r = await client.get(served)
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, JPEG, "image/jpeg")
    assert "immutable" in r.headers["cache-control"]
    assert hc.fetched == [url]
    # Not under another address: the digest names the image.
    for wrong in (
        f"/covers/hc/{edition}-0000000000000000.jpg",
        f"/covers/hc/00000000-0000-0000-0000-000000000000-{hardcover.digest(url)}.jpg",
    ):
        gone = await client.get(wrong)
        assert (gone.status_code, gone.headers["cache-control"]) == (404, "no-store")


async def test_a_png_is_served_as_one(people, client, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    url = hc.add(PINK_CAKE, png=True)
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    r = await client.get(f"/covers/hc/{await _edition(adb)}-{hardcover.digest(url)}.jpg")
    assert (r.content, r.headers["content-type"]) == (PNG, "image/png")


async def test_open_librarys_where_hardcover_has_none(people, client, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == page["open_library_cover_url"] is not None
    assert page["hardcover_cover_url"] is None
    # Asked, and remembered as asked.
    assert await adb.scalar(text("SELECT hardcover_checked_at IS NOT NULL FROM editions"))


async def test_nothing_is_asked_without_a_token(people, adb, openlib) -> None:
    mo = await people("mo", role="moderator")
    assert (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).status_code == 201
    assert await adb.scalar(text("SELECT hardcover_checked_at FROM editions")) is None


async def test_a_book_is_added_when_hardcover_fails(people, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    hc.fail_with = 503
    assert (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).status_code == 201
    # Not asked, then: asked again later.
    assert await adb.scalar(text("SELECT hardcover_checked_at FROM editions")) is None


async def test_one_pasted_on_a_shelf_is_asked_too(people, adb, openlib, hc) -> None:
    ann = await people("ann")
    hc.add(PINK_CAKE)
    assert (await ann.post("/api/shelf/isbn", json={"isbn": PINK_CAKE})).json()["outcome"] == "new"
    assert (
        await adb.scalar(text("SELECT hardcover_cover_url FROM editions")) == hc.covers[PINK_CAKE]
    )


async def test_a_moderator_chooses_the_cover(people, client, adb, openlib, hc) -> None:
    mo, con = await people("mo", role="moderator"), await people("con", role="contributor")
    hc.add(PINK_CAKE)
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    edition = await _edition(adb)

    async def shown():
        return (await client.get(f"/api/sources/{book}")).json()["editions"][0]

    first = await shown()
    path = f"/api/editions/{edition}/cover"
    assert (await con.put(path, json={"choice": "open_library"})).status_code == 403
    assert (await mo.put(path, json={"choice": "somewhere"})).status_code == 422
    assert (await mo.put(path, json={"choice": "open_library"})).status_code == 204
    assert (await shown())["cover_url"] == first["open_library_cover_url"]
    assert (await mo.put(path, json={"choice": "none"})).status_code == 204
    assert (await shown())["cover_url"] is None
    assert (await mo.put(path, json={"choice": None})).status_code == 204
    assert (await shown())["cover_url"] == first["hardcover_cover_url"]
    # A choice of one it hasn't got shows the other, not nothing.
    await adb.execute(text("UPDATE editions SET open_library_cover_id = NULL"))
    await mo.put(path, json={"choice": "open_library"})
    assert (await shown())["cover_url"] == first["hardcover_cover_url"]
    # In the edit history, as the moderator's.
    newest = (await client.get(f"/api/sources/{book}/history")).json()
    assert any(h["by"] == "mo" for h in newest)
    bad = await mo.put(
        "/api/editions/00000000-0000-0000-0000-000000000000/cover", json={"choice": None}
    )
    assert bad.status_code == 404


async def test_an_administrator_asks_for_the_rest(people, adb, openlib, hc) -> None:
    mo, ad = await people("mo", role="moderator"), await people("ad", role="admin")
    openlib.add_edition(UK, title="Love Is a Pink Cake (UK)")
    # Added before there was a token: never asked.
    await hc_off(mo, adb)
    hc.add(UK)
    assert (await mo.get("/api/covers")).status_code == 403
    before = (await ad.get("/api/covers")).json()
    assert before == {
        "configured": True,
        "editions": 2,
        "asked": 0,
        "with_cover": 0,
        "isbndb_configured": False,
        "isbndb_asked": 0,
        "isbndb_found": 0,
        "isbndb_day": 0,
        "isbndb_last": None,
        # Open Library's cover of one of them (test_cover_colors.py).
        "covers_shown": 1,
        "colors_taken": 0,
    }
    assert (await mo.post("/api/covers/hardcover")).status_code == 403
    after = (await ad.post("/api/covers/hardcover")).json()
    assert after == {
        "configured": True,
        "editions": 2,
        "asked": 2,
        "with_cover": 1,
        "isbndb_configured": False,
        "isbndb_asked": 0,
        "isbndb_found": 0,
        "isbndb_day": 0,
        "isbndb_last": None,
        "covers_shown": 2,
        "colors_taken": 0,
    }
    assert sorted(hc.asked[-1]) == sorted([PINK_CAKE, UK])


async def hc_off(mo, adb):
    """Both books in, as they'd be with no token: never asked."""
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    await mo.post("/api/sources", json={"isbn": UK})
    await adb.execute(
        text("UPDATE editions SET hardcover_checked_at = NULL, hardcover_cover_url = NULL")
    )


async def test_a_moderator_asks_again_for_one_book(people, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    assert await adb.scalar(text("SELECT hardcover_cover_url FROM editions")) is None
    hc.add(PINK_CAKE)
    assert (await mo.post(f"/api/sources/{book}/covers/hardcover")).status_code == 204
    assert (
        await adb.scalar(text("SELECT hardcover_cover_url FROM editions")) == hc.covers[PINK_CAKE]
    )


async def test_without_a_token_the_buttons_say_so(people, adb) -> None:
    ad = await people("ad", role="admin")
    assert (await ad.get("/api/covers")).json()["configured"] is False
    r = await ad.post("/api/covers/hardcover")
    assert r.status_code == 409 and "OPENLARDER_HARDCOVER_TOKEN" in r.json()["detail"]


async def test_the_database_refuses_another_sites_image(adb, people, openlib) -> None:
    mo = await people("mo", role="moderator")
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    for change in (
        "hardcover_cover_url = 'https://example.com/cover.jpg'",
        "cover_choice = 'amazon'",
    ):
        with pytest.raises(IntegrityError):
            async with adb.begin_nested():
                await adb.execute(text(f"UPDATE editions SET {change}"))


async def test_a_recipes_and_an_ingredients_pages_show_it(people, client, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    url = hc.add(PINK_CAKE)
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    edition = await _edition(adb)
    made = await mo.post(
        f"/api/sources/{book}/recipes",
        json={
            "title": "Shakshuka",
            "editions": [{"edition_id": edition, "page": "12"}],
            "ingredients": ["eggs"],
        },
    )
    served = f"/covers/hc/{edition}-{hardcover.digest(url)}.jpg"
    recipe = (await client.get(f"/api/recipes/{made.json()['id']}")).json()
    assert [p["cover_url"] for p in recipe["pages"]] == [served]
    eggs = str(await adb.scalar(text("SELECT id FROM ingredients WHERE name ILIKE 'egg%' LIMIT 1")))
    used = (await client.get(f"/api/ingredients/{eggs}")).json()["recipes"]
    assert [r["cover_url"] for r in used] == [served]
