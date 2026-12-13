"""Adding a book by its ISBN asks ISBNdb first, and makes the book from its
record; Open Library is for an ISBN ISBNdb doesn't know (books.py,
routers/sources.py, routers/shelf.py, migration 0102). *Ray, 2026-12-13:
"I'd actually prefer isbndb check first over open library".*"""

import io
import zipfile

from sqlalchemy import text

from fake_openlibrary import PINK_CAKE
from openlarder import isbndb
from openlarder.routers.sources import NEITHER_HAS_IT
from test_dumps import store  # noqa: F401  (the fixture, fed to a test below)

# The standard's worked example: Open Library's fake has no book for it.
ONLY_ISBNDB = "9780306406157"
HARBOUR = {
    "title": "Harbour Kitchen",
    "title_long": "Harbour Kitchen: Bold Recipes",
    "authors": ["Hana Harbour", "Ann Author", "Hana Harbour"],
    "publisher": "Tidewater",
    "date_published": "2019-04-01",
}


async def _add(c, raw: str):
    return await c.post("/api/sources", json={"isbn": raw})


async def _book(adb, source_id: str):
    return (
        await adb.execute(
            text(
                "SELECT s.title, s.subtitle, s.from_isbndb, s.open_library_work_id, s.review,"
                " e.isbn13, e.publisher, e.published_year, e.open_library_edition_id,"
                " (SELECT array_agg(c.credited_as ORDER BY c.position) FROM source_credits c"
                "   WHERE c.source_id = s.id) AS credits"
                " FROM sources s JOIN editions e ON e.source_id = s.id WHERE s.id = :s"
            ),
            {"s": source_id},
        )
    ).one()


async def test_a_book_isbndb_knows_is_made_from_its_record(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(ONLY_ISBNDB, **HARBOUR)
    asked_of_open_library = len(openlib.requests)
    added = await _add(mo, "0-306-40615-2")
    assert added.status_code == 201, added.text
    assert added.json()["via"] == "isbndb"
    book = await _book(adb, added.json()["id"])
    assert (book.title, book.subtitle, book.from_isbndb) == (
        "Harbour Kitchen",
        "Bold Recipes",
        True,
    )
    # Each author once, in ISBNdb's order.
    assert book.credits == ["Hana Harbour", "Ann Author"]
    assert (book.isbn13, book.publisher, book.published_year) == (ONLY_ISBNDB, "Tidewater", 2019)
    assert (book.open_library_work_id, book.open_library_edition_id) == (None, None)
    # Asked once, and that answer kept apart as any book's is; Open Library
    # not at all.
    assert ib.asked == [[ONLY_ISBNDB]]
    assert len(openlib.requests) == asked_of_open_library
    kept = (await adb.execute(text("SELECT found, title, pages FROM isbndb_records"))).one()
    assert tuple(kept) == (True, "Harbour Kitchen", 240)


async def test_isbndb_is_asked_before_open_library_has_its_say(people, adb, openlib, ib) -> None:
    """Both know this one. Before, the book was Open Library's "Love Is a
    Pink Cake"."""
    mo = await people("mo", role="moderator")
    ib.add(PINK_CAKE)
    asked_of_open_library = len(openlib.requests)
    added = await _add(mo, PINK_CAKE)
    assert (added.status_code, added.json()["via"]) == (201, "isbndb")
    book = await _book(adb, added.json()["id"])
    assert (book.title, book.subtitle, book.from_isbndb) == (
        "Pink Cake",
        "Bakes for Every Day",
        True,
    )
    assert len(openlib.requests) == asked_of_open_library


async def test_open_library_is_for_what_isbndb_does_not_know(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    added = await _add(mo, PINK_CAKE)
    assert (added.status_code, added.json()["via"]) == (201, "open_library")
    book = await _book(adb, added.json()["id"])
    assert (book.title, book.from_isbndb) == ("Love Is a Pink Cake", False)
    assert book.open_library_work_id
    # ISBNdb's "no" is kept too, from the one asking.
    assert ib.asked == [[PINK_CAKE]]
    assert await adb.scalar(text("SELECT found FROM isbndb_records")) is False


async def test_isbndb_not_answering_does_not_stop_a_book_being_added(
    people, adb, openlib, ib
) -> None:
    mo = await people("mo", role="moderator")
    ib.add(PINK_CAKE)
    ib.fail_with = 500
    added = await _add(mo, PINK_CAKE)
    assert (added.status_code, added.json()["via"]) == (201, "open_library")
    assert (await _book(adb, added.json()["id"])).title == "Love Is a Pink Cake"


async def test_a_record_without_a_title_makes_no_book(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(ONLY_ISBNDB, title="", title_long="")
    refused = await _add(mo, ONLY_ISBNDB)
    assert (refused.status_code, refused.json()["detail"]) == (404, NEITHER_HAS_IT)
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 0


async def test_an_isbn_neither_knows_says_both_were_asked(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    refused = await _add(mo, ONLY_ISBNDB)
    assert (refused.status_code, refused.json()["detail"]) == (404, NEITHER_HAS_IT)
    assert ib.asked == [[ONLY_ISBNDB]]


async def test_a_book_already_here_asks_nobody(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(ONLY_ISBNDB, **HARBOUR)
    first = (await _add(mo, ONLY_ISBNDB)).json()["id"]
    again = await _add(mo, "0306406152")
    assert (again.status_code, again.json()["detail"]["source_id"]) == (409, first)
    assert ib.asked == [[ONLY_ISBNDB]]


async def test_a_contributors_book_from_isbndb_waits_for_review(
    people, adb, openlib, ib, client
) -> None:
    con = await people("con", role="contributor")
    ib.add(ONLY_ISBNDB, **HARBOUR)
    added = (await _add(con, ONLY_ISBNDB)).json()["id"]
    assert (await _book(adb, added)).review == "pending"
    assert (await client.get(f"/api/sources/{added}")).status_code == 404


async def test_an_author_is_the_one_of_that_name_already_here(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    made = await mo.post(
        "/api/sources/manual", json={"title": "Earlier Book", "authors": ["Ann Author"]}
    )
    assert made.status_code == 200, made.text
    ib.add(ONLY_ISBNDB, **HARBOUR)
    await _add(mo, ONLY_ISBNDB)
    assert await adb.scalar(text("SELECT count(*) FROM authors WHERE name = 'Ann Author'")) == 1


# The shelf's batch of ISBNs adds a book the same way


async def test_a_shelfs_isbn_is_added_from_isbndb_too(people, adb, openlib, ib) -> None:
    ann = await people("ann")
    ib.add(ONLY_ISBNDB, **HARBOUR)
    asked_of_open_library = len(openlib.requests)
    done = await ann.post("/api/shelf/isbn", json={"isbn": ONLY_ISBNDB, "state": "have"})
    assert done.status_code == 200, done.text
    out = done.json()
    assert (out["outcome"], out["title"]) == ("new", "Harbour Kitchen")
    book = await _book(adb, out["source_id"])
    assert (book.from_isbndb, book.review, book.credits) == (
        True,
        "pending",
        ["Hana Harbour", "Ann Author"],
    )
    assert ib.asked == [[ONLY_ISBNDB]]
    assert len(openlib.requests) == asked_of_open_library
    # Asked to be indexed, under the title and authors it was added with.
    asked = (await adb.execute(text("SELECT title, author FROM book_requests"))).one()
    assert tuple(asked) == ("Harbour Kitchen", "Hana Harbour, Ann Author, Hana Harbour")


async def test_a_shelfs_isbn_falls_back_to_open_library(people, adb, openlib, ib) -> None:
    ann = await people("ann")
    done = await ann.post("/api/shelf/isbn", json={"isbn": PINK_CAKE, "state": "have"})
    assert (done.json()["outcome"], done.json()["title"]) == ("new", "Love Is a Pink Cake")
    assert ib.asked == [[PINK_CAKE]]
    unknown = await ann.post("/api/shelf/isbn", json={"isbn": ONLY_ISBNDB, "state": "have"})
    assert unknown.json()["outcome"] == "not_found"


# What the mark is for


async def test_a_book_from_isbndb_and_its_recipes_are_in_no_dump(
    store,  # noqa: F811
    people,
    adb,
) -> None:
    admin = await people("ada", admin=True)

    async def book(title: str, author: str, recipe: str, line: str) -> str:
        made = await admin.post("/api/sources/manual", json={"title": title, "authors": [author]})
        assert made.status_code == 200, made.text
        edition = await adb.scalar(
            text("SELECT id FROM editions WHERE source_id = :s"), {"s": made.json()["id"]}
        )
        added = await admin.post(
            f"/api/sources/{made.json()['id']}/recipes",
            json={
                "title": recipe,
                "editions": [{"edition_id": str(edition)}],
                "ingredients": [line],
            },
        )
        assert added.status_code == 201, added.text
        return made.json()["id"]

    await book("Plain Loaves", "Olive Ours", "Soda Bread", "Buttermilk")
    theirs = await book("Harbour Kitchen", "Hana Harbour", "Kelp Broth", "Dulse")
    await adb.execute(text("UPDATE sources SET from_isbndb = true WHERE id = :s"), {"s": theirs})
    built = await admin.post("/api/admin/dumps")
    assert built.status_code == 200, built.text
    assert (built.json()["counts"]["sources"], built.json()["counts"]["recipes"]) == (1, 1)
    everything = ""
    for content in store.files.values():
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            everything += "".join(z.read(inner).decode("utf-8") for inner in z.namelist())
    # The book, its author (credited on nothing else) and its recipe.
    for hidden in ("Harbour Kitchen", "Hana Harbour", "Kelp Broth"):
        assert hidden not in everything, hidden
    for shown in ("Plain Loaves", "Olive Ours", "Soda Bread"):
        assert shown in everything, shown
    assert "books whose details came from ISBNdb" in everything


async def test_forgetting_leaves_such_a_book_and_counts_it(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(ONLY_ISBNDB, **HARBOUR)
    added = (await _add(mo, ONLY_ISBNDB)).json()["id"]
    await _add(mo, PINK_CAKE)  # from Open Library: ISBNdb's fake has no such book
    assert await isbndb.copied(adb) == 1
    assert await isbndb.forget(adb) == 2
    assert await isbndb.copied(adb) == 1
    assert (await _book(adb, added)).title == "Harbour Kitchen"
