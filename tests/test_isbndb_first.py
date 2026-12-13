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


async def test_a_members_book_from_a_shelf_is_suggested_nothing_while_it_waits(
    people, adb, openlib, ib
) -> None:
    """Its record names another ISBN and another author; a moderator is
    asked about neither until the book is approved."""
    ann = await people("ann")
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=[{"isbn": "9780306406164", "binding": "Paperback"}])
    done = await ann.post("/api/shelf/isbn", json={"isbn": ONLY_ISBNDB, "state": "have"})
    assert done.json()["outcome"] == "new"
    assert (await _book(adb, done.json()["source_id"])).review == "pending"
    assert await adb.scalar(text("SELECT count(*) FROM suggestions")) == 0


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


# Another printing joins the book ISBNdb says it's of (*Ray, 2026-12-13:
# "Join it"*; books.same_by_isbndb). Before, each was a second book.

PAPERBACK = "9780306406164"
THIRD = "9780306406171"
WAITING = "Someone has added that book already; it's waiting for review."


def _other(*isbns: str) -> list[dict]:
    return [{"isbn": i, "binding": "Paperback"} for i in isbns]


async def _editions(adb, source_id: str) -> list[tuple]:
    rows = await adb.execute(
        text(
            "SELECT isbn13, publisher, published_year FROM editions WHERE source_id = :s"
            " ORDER BY isbn13"
        ),
        {"s": source_id},
    )
    return [tuple(r) for r in rows]


async def _open_edition_suggestions(adb) -> int:
    return await adb.scalar(
        text("SELECT count(*) FROM suggestions WHERE kind = 'isbndb_edition' AND status = 'open'")
    )


async def test_an_isbn_a_book_heres_record_lists_joins_that_book(people, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=_other(PAPERBACK))
    first = await _add(mo, ONLY_ISBNDB)
    assert first.json()["joined"] is False
    book = first.json()["id"]
    # Until someone adds it, it's a moderator's to decide.
    assert await _open_edition_suggestions(adb) == 1
    ib.add(PAPERBACK, **{**HARBOUR, "title": "Harbour Kitchen, New Edition", "publisher": "Quay"})
    added = await _add(mo, PAPERBACK)
    assert added.status_code == 201, added.text
    assert added.json() == {"id": book, "via": "isbndb", "joined": True}
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 1
    # The ISBN alone: its publisher and year stay ISBNdb's, kept apart.
    assert await _editions(adb, book) == [
        (ONLY_ISBNDB, "Tidewater", 2019),
        (PAPERBACK, None, None),
    ]
    assert (await _book_title(adb, book)) == "Harbour Kitchen"
    assert ib.asked == [[ONLY_ISBNDB], [PAPERBACK]]
    assert await adb.scalar(text("SELECT count(*) FROM isbndb_records WHERE found")) == 2
    assert await _open_edition_suggestions(adb) == 0


async def _book_title(adb, source_id: str) -> str:
    return await adb.scalar(text("SELECT title FROM sources WHERE id = :s"), {"s": source_id})


async def test_an_isbn_whose_own_record_lists_a_book_here_joins_it(
    people, adb, openlib, ib
) -> None:
    """The book here is Open Library's, with no record of ISBNdb's saying
    anything: the new ISBN's does."""
    mo = await people("mo", role="moderator")
    book = (await _add(mo, PINK_CAKE)).json()["id"]
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=_other(PINK_CAKE))
    added = await _add(mo, ONLY_ISBNDB)
    assert added.json() == {"id": book, "via": "isbndb", "joined": True}
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 1
    # The book is still ours, and its new edition is the ISBN alone, so
    # nothing of ISBNdb's is in what the dumps take.
    kept = (
        await adb.execute(text("SELECT title, from_isbndb FROM sources WHERE id = :s"), {"s": book})
    ).one()
    assert tuple(kept) == ("Love Is a Pink Cake", False)
    assert (ONLY_ISBNDB, None, None) in await _editions(adb, book)


async def test_an_isbn_isbndb_puts_with_two_books_here_is_a_book_of_its_own(
    people, adb, openlib, ib
) -> None:
    mo = await people("mo", role="moderator")
    one = (await _add(mo, PINK_CAKE)).json()["id"]
    ib.add(PAPERBACK, **{**HARBOUR, "title": "Quay Kitchen"})
    two = (await _add(mo, PAPERBACK)).json()["id"]
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=_other(PINK_CAKE, PAPERBACK))
    added = await _add(mo, ONLY_ISBNDB)
    assert (added.status_code, added.json()["joined"]) == (201, False)
    assert added.json()["id"] not in (one, two)
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 3


async def test_a_join_leaves_the_books_adder_and_review_as_they_were(
    people, adb, openlib, ib
) -> None:
    con = await people("con", role="contributor")
    mo = await people("mo", role="moderator")
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=_other(PAPERBACK))
    book = (await _add(con, ONLY_ISBNDB)).json()["id"]
    before = (
        await adb.execute(text("SELECT review, created_by FROM sources WHERE id = :s"), {"s": book})
    ).one()
    assert before.review == "pending"
    ib.add(PAPERBACK, **HARBOUR)
    assert (await _add(mo, PAPERBACK)).json() == {"id": book, "via": "isbndb", "joined": True}
    after = (
        await adb.execute(text("SELECT review, created_by FROM sources WHERE id = :s"), {"s": book})
    ).one()
    assert tuple(after) == tuple(before)


async def test_a_book_waiting_for_review_is_not_joined_by_someone_who_cannot_see_it(
    people, adb, openlib, ib
) -> None:
    con = await people("con", role="contributor")
    dee = await people("dee", role="contributor")
    ann = await people("ann")
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=_other(PAPERBACK))
    book = (await _add(con, ONLY_ISBNDB)).json()["id"]
    ib.add(PAPERBACK, **HARBOUR)
    refused = await _add(dee, PAPERBACK)
    # As the book's own ISBN is answered: said to be waiting, not pointed to.
    assert (refused.status_code, refused.json()["detail"]) == (409, {"message": WAITING})
    shelved = await ann.post("/api/shelf/isbn", json={"isbn": PAPERBACK, "state": "have"})
    assert shelved.json()["outcome"] == "waiting"
    assert shelved.json()["source_id"] is None
    assert await _editions(adb, book) == [(ONLY_ISBNDB, "Tidewater", 2019)]
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 1
    # Whose it is can.
    assert (await _add(con, PAPERBACK)).json() == {"id": book, "via": "isbndb", "joined": True}


async def test_a_shelfs_isbn_joins_the_book_and_is_shelved_as_that_edition(
    people, adb, openlib, ib
) -> None:
    mo = await people("mo", role="moderator")
    ann = await people("ann")
    ib.add(ONLY_ISBNDB, **HARBOUR, other_isbns=_other(PAPERBACK))
    book = (await _add(mo, ONLY_ISBNDB)).json()["id"]
    ib.add(PAPERBACK, **HARBOUR)
    done = await ann.post("/api/shelf/isbn", json={"isbn": PAPERBACK, "state": "have"})
    assert done.status_code == 200, done.text
    out = done.json()
    # Put on the shelf as a book that was here, not as one new to the site.
    assert (out["outcome"], out["source_id"], out["title"]) == ("added", book, "Harbour Kitchen")
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 1
    shelved = await adb.scalar(
        text(
            "SELECT e.isbn13 FROM shelf_books b JOIN editions e ON e.id = b.edition_id"
            " WHERE b.source_id = :s"
        ),
        {"s": book},
    )
    assert shelved == PAPERBACK
    # Not asked to be indexed again as a new book is.
    assert await adb.scalar(text("SELECT count(*) FROM book_requests")) == 0
