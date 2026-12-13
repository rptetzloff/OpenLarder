"""Books' details and covers from ISBNdb, kept apart and shown only on the
site's own pages (isbndb.py, edition_covers.py, routers/covers.py,
migration 0095). *Ray, 2026-12-08.*"""

import io
import zipfile

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from fake_isbndb import JPEG, KEY, open_librarys_book
from fake_openlibrary import PINK_CAKE
from openlarder import isbndb
from openlarder.main import app
from test_dumps import store  # noqa: F401  (the fixture, fed to a test below)


@pytest.fixture
async def outside(configure):
    """A program, not the site's pages: no Sec-Fetch-Site."""
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        yield c


async def _edition(adb, isbn13=PINK_CAKE) -> str:
    return str(await adb.scalar(text("SELECT id FROM editions WHERE isbn13 = :i"), {"i": isbn13}))


# Reading its answers


@pytest.mark.parametrize(
    ("book", "expected"),
    [
        (
            {"title": "Pantry Bread", "title_long": "Pantry Bread: 100+ Easy Loaves"},
            ("Pantry Bread", "100+ Easy Loaves"),
        ),
        # A subtitle run on with nothing between stays in the title.
        (
            {"title_long": "Slow Suppers Recipes for Long Evenings"},
            ("Slow Suppers Recipes for Long Evenings", None),
        ),
        # Only the first ": " parts them.
        (
            {"title_long": "Harbour Kitchen: More Good Things: Bold Recipes"},
            ("Harbour Kitchen", "More Good Things: Bold Recipes"),
        ),
        ({"title": "  Greens  "}, ("Greens", None)),
    ],
)
def test_a_title_and_its_subtitle(book, expected) -> None:
    r = isbndb.record(book)
    assert (r.title, r.subtitle) == expected


def test_the_rest_of_a_record() -> None:
    r = isbndb.record(
        {
            "title": "X",
            "date_published": "2020-03-01",
            "pages": 288,
            "authors": ["Ann Author", " ", "Co  Writer"],
            "image": "https://images.isbndb.com/covers/1.jpg",
            "publisher": " Norton ",
        }
    )
    assert (r.published_year, r.pages, r.authors, r.publisher) == (
        2020,
        288,
        ["Ann Author", "Co Writer"],
        "Norton",
    )
    assert r.image_url == "https://images.isbndb.com/covers/1.jpg"
    odd = isbndb.record(
        {"title": "X", "date_published": "c. 1990", "pages": 0, "image": "https://evil/x.jpg"}
    )
    assert (odd.published_year, odd.pages, odd.image_url) == (None, None, None)


# Asked when a book is added, kept apart


async def test_a_book_added_is_asked_about_and_kept_apart(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(PINK_CAKE)
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert ib.asked == [[PINK_CAKE]] and ib.auth == {KEY}
    row = (
        await adb.execute(
            text(
                "SELECT found, title, subtitle, publisher, published_year, pages, authors"
                " FROM isbndb_records"
            )
        )
    ).one()
    assert tuple(row) == (
        True,
        "Pink Cake",
        "Bakes for Every Day",
        "Norton",
        2023,
        240,
        ["Ann Author", "Co Writer"],
    )
    # Until 2026-12-13 nothing of it was copied into the book's own fields,
    # and this asserted that. Asked first now, the book is made from it
    # (test_isbndb_first.py), and marked.
    own = (
        await adb.execute(
            text(
                "SELECT subtitle, from_isbndb FROM sources s JOIN editions e ON e.source_id = s.id"
            )
        )
    ).one()
    assert tuple(own) == ("Bakes for Every Day", True)


async def test_one_it_doesnt_know_is_remembered_as_asked(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert tuple((await adb.execute(text("SELECT found, title FROM isbndb_records"))).one()) == (
        False,
        None,
    )


async def test_a_book_is_added_when_isbndb_fails(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.fail_with = 500
    r = await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert r.status_code == 201, r.text
    assert await adb.scalar(text("SELECT count(*) FROM isbndb_records")) == 0


async def test_nothing_is_asked_without_a_key(people, adb, openlib, hc) -> None:
    mo = await people("mo", role="moderator")
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert await adb.scalar(text("SELECT count(*) FROM isbndb_records")) == 0


# Its cover: first on the site's pages, never to a program


async def test_its_cover_comes_first_on_the_sites_pages_only(
    people, client, outside, adb, openlib, ib
) -> None:
    mo = await people("mo", role="moderator")
    record = ib.add(PINK_CAKE)
    # Open Library's book, so there's a cover of its for a program to be given.
    book = await open_librarys_book(mo, ib, adb, PINK_CAKE)
    edition = await _edition(adb)
    served = f"/covers/isbndb/{edition}-{isbndb.digest(record['image'])}.jpg"

    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == page["isbndb_cover_url"] == served
    listed = (await client.get("/api/sources")).json()["sources"]
    assert [b["cover_url"] for b in listed if b["id"] == book] == [served]

    # A program is given Open Library's, and nothing of ISBNdb's.
    theirs = (await outside.get(f"/api/sources/{book}")).json()["editions"][0]
    assert theirs["isbndb_cover_url"] is None
    assert theirs["cover_url"] == theirs["open_library_cover_url"] is not None
    listed = (await outside.get("/api/sources")).json()["sources"]
    assert [b["cover_url"] for b in listed if b["id"] == book] == [theirs["cover_url"]]

    r = await client.get(served)
    assert (r.status_code, r.content) == (200, JPEG)
    assert "immutable" in r.headers["cache-control"]
    wrong = await client.get(f"/covers/isbndb/{edition}-0000000000000000.jpg")
    assert (wrong.status_code, wrong.headers["cache-control"]) == (404, "no-store")


async def test_a_moderator_chooses_another_cover(people, client, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(PINK_CAKE)
    book = await open_librarys_book(mo, ib, adb, PINK_CAKE)
    edition = await _edition(adb)
    r = await mo.put(f"/api/editions/{edition}/cover", json={"choice": "open_library"})
    assert r.status_code == 204
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == page["open_library_cover_url"]
    await mo.put(f"/api/editions/{edition}/cover", json={"choice": "isbndb"})
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == page["isbndb_cover_url"] is not None


async def test_isbndbs_before_hardcovers_and_each_a_fallback(
    people, client, adb, openlib, ib
) -> None:
    mo = await people("mo", role="moderator")
    record = ib.add(PINK_CAKE)
    hc_url = ib.hardcover.add(PINK_CAKE)
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    edition = await _edition(adb)
    ours = f"/covers/isbndb/{edition}-{isbndb.digest(record['image'])}.jpg"
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["hardcover_cover_url"] is not None and hc_url
    assert page["cover_url"] == ours
    await mo.put(f"/api/editions/{edition}/cover", json={"choice": "hardcover"})
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == page["hardcover_cover_url"]
    # Open Library's chosen where it has none: the usual of the rest.
    await adb.execute(text("UPDATE editions SET open_library_cover_id = NULL"))
    await mo.put(f"/api/editions/{edition}/cover", json={"choice": "open_library"})
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["cover_url"] == ours


# Never in a dump


async def test_a_dump_has_nothing_of_it(store, people, adb, client) -> None:  # noqa: F811
    admin = await people("ada", admin=True)
    book = (
        await admin.post("/api/sources/manual", json={"title": "Greens", "authors": ["Yo"]})
    ).json()["id"]
    edition = await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    await adb.execute(
        text(
            "INSERT INTO isbndb_records (edition_id, found, title, subtitle, publisher, authors)"
            " VALUES (:e, true, 'Secret Title', 'Secret Subtitle', 'Secret House',"
            " ARRAY['Secret Writer'])"
        ),
        {"e": edition},
    )
    assert (await admin.post("/api/admin/dumps")).status_code == 200
    assert store.files
    for name, content in store.files.items():
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for inner in z.namelist():
                body = z.read(inner).decode("utf-8")
                assert "Secret" not in body, (name, inner)


# Asked for the rest, by an administrator


async def test_an_administrator_asks_for_the_rest(people, adb, openlib, ib) -> None:
    ada, mo = await people("ada", admin=True), await people("mo", role="moderator")
    await adb.execute(text("INSERT INTO sources (title) VALUES ('x')"))
    ib.add(PINK_CAKE)
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    await adb.execute(text("DELETE FROM isbndb_records"))
    assert (await mo.post("/api/covers/isbndb")).status_code == 403
    status = (await ada.post("/api/covers/isbndb")).json()
    assert (status["isbndb_configured"], status["isbndb_asked"], status["isbndb_found"]) == (
        True,
        1,
        1,
    )
    # For the overview: how many it was asked about in a day, and when last.
    assert status["isbndb_day"] == 1 and status["isbndb_last"]
    await adb.execute(text("UPDATE isbndb_records SET checked_at = now() - interval '25 hours'"))
    later = (await ada.get("/api/covers")).json()
    assert later["isbndb_day"] == 0 and later["isbndb_asked"] == 1
    assert later["isbndb_last"] < status["isbndb_last"]


async def test_without_a_key_the_button_says_so(people) -> None:
    ada = await people("ada", admin=True)
    r = await ada.post("/api/covers/isbndb")
    assert (r.status_code, r.json()["detail"]) == (
        409,
        "ISBNdb isn't set up: OPENLARDER_ISBNDB_KEY.",
    )


# Forgotten when the subscription ends


async def test_forgetting_deletes_it_all(people, client, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    record = ib.add(PINK_CAKE)
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    edition = await _edition(adb)
    await mo.put(f"/api/editions/{edition}/cover", json={"choice": "isbndb"})
    assert await isbndb.forget(adb) == 1
    assert await adb.scalar(text("SELECT count(*) FROM isbndb_records")) == 0
    assert await adb.scalar(text("SELECT cover_choice FROM editions")) is None
    page = (await client.get(f"/api/sources/{book}")).json()["editions"][0]
    assert page["isbndb_cover_url"] is None
    assert page["cover_url"] == page["open_library_cover_url"]
    served = f"/covers/isbndb/{edition}-{isbndb.digest(record['image'])}.jpg"
    assert (await client.get(served)).status_code == 404


async def test_the_database_refuses_another_sites_image(people, adb, openlib) -> None:
    mo = await people("mo", role="moderator")
    await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    edition = await _edition(adb)
    with pytest.raises(IntegrityError, match="ck_isbndb_records_image_url_theirs"):
        async with adb.begin_nested():
            await adb.execute(
                text(
                    "INSERT INTO isbndb_records (edition_id, found, authors, image_url)"
                    " VALUES (:e, true, '{}', 'https://evil.example/x.jpg')"
                ),
                {"e": edition},
            )
    with pytest.raises(IntegrityError, match="ck_isbndb_records_nothing_where_not_found"):
        async with adb.begin_nested():
            await adb.execute(
                text(
                    "INSERT INTO isbndb_records (edition_id, found, title, authors)"
                    " VALUES (:e, false, 'X', '{}')"
                ),
                {"e": edition},
            )
    with pytest.raises(IntegrityError, match="ck_editions_cover_choice_known"):
        async with adb.begin_nested():
            await adb.execute(text("UPDATE editions SET cover_choice = 'amazon'"))
