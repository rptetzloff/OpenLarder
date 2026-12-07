"""Books put on a shelf by their ISBNs, pasted as a batch (routers/shelf.py,
POST /api/shelf/isbn). *Ray, 2026-12-06: "bulk add books to shelf or want
list"; asked: one choice of have or want a batch; a book not here is added
from Open Library and asked to be indexed; a member's waits for review.*"""

from sqlalchemy import text

from fake_openlibrary import PINK_CAKE
from openlarder.routers import shelf
from test_shelf import _shelf_named

PATH = "/api/shelf/isbn"


async def _shelf(who) -> dict[str, tuple[str, str | None]]:
    return {
        b["title"]: (b["state"], b["edition_id"])
        for s in (await who.get("/api/shelf")).json()["shelves"]
        if s["mine"]
        for b in s["books"]
    }


async def test_a_book_not_here_is_added_and_asked_for(people, adb, openlib) -> None:
    ann, bo = await people("ann"), await people("bo")
    done = await ann.post(PATH, json={"isbn": "978-0-393-54111-3", "state": "have"})
    assert done.status_code == 200, done.text
    out = done.json()
    assert (out["outcome"], out["title"], out["isbn13"]) == (
        "new",
        "Love Is a Pink Cake",
        PINK_CAKE,
    )
    # On Ann's shelf, at that edition.
    edition = str(
        await adb.scalar(text("SELECT id FROM editions WHERE isbn13 = :i"), {"i": PINK_CAKE})
    )
    assert await _shelf(ann) == {"Love Is a Pink Cake": ("have", edition)}
    # A member's: waiting for review, as a contributor's is.
    review, by = (
        await adb.execute(
            text("SELECT review, created_by FROM sources WHERE id = :s"), {"s": out["source_id"]}
        )
    ).one()
    assert review == "pending"
    assert str(by) == str(await adb.scalar(text("SELECT id FROM users WHERE display_name = 'ann'")))
    # Asked to be indexed, by Ann; not linked until it's published.
    request = (
        await adb.execute(text("SELECT title, author, source_id, votes, status FROM book_requests"))
    ).one()
    assert tuple(request) == ("Love Is a Pink Cake", "Claire Ptak", None, 1, "open")

    # Bo can't see it yet: told it's waiting, and Open Library isn't asked.
    asked = len(openlib.requests)
    waiting = (await bo.post(PATH, json={"isbn": PINK_CAKE, "state": "want"})).json()
    assert waiting == {
        "isbn13": PINK_CAKE,
        "outcome": "waiting",
        "source_id": None,
        "title": None,
        "shelf_id": None,
        "shelf_name": None,
        "state": None,
        "choices": [],
    }
    assert len(openlib.requests) == asked
    assert await _shelf(bo) == {}


async def test_a_moderators_is_published_and_the_request_linked(people, adb, openlib) -> None:
    mo = await people("mo", role="moderator")
    out = (await mo.post(PATH, json={"isbn": PINK_CAKE})).json()
    assert out["outcome"] == "new"
    assert await adb.scalar(text("SELECT review FROM sources")) == "published"
    assert str(await adb.scalar(text("SELECT source_id FROM book_requests"))) == out["source_id"]


async def test_one_asked_for_already_gets_a_vote(people, client, adb, openlib) -> None:
    ann = await people("ann")
    asked = await client.post("/api/requests", json={"isbn": PINK_CAKE, "title": "Pink Cake"})
    assert asked.status_code == 200
    await ann.post(PATH, json={"isbn": PINK_CAKE})
    assert await adb.scalar(text("SELECT count(*) FROM book_requests")) == 1
    assert await adb.scalar(text("SELECT votes FROM book_requests")) == 2


async def test_a_book_here_goes_on_at_that_edition(people, adb, openlib) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    added = await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert added.status_code == 201
    edition = str(await adb.scalar(text("SELECT id FROM editions")))
    asked = len(openlib.requests)

    # Wanted first: no edition.
    out = (await ann.post(PATH, json={"isbn": "0393541118", "state": "want"})).json()
    assert (out["outcome"], out["shelf_name"], out["state"]) == ("added", "My shelf", "want")
    assert await _shelf(ann) == {"Love Is a Pink Cake": ("want", None)}
    # Then had, at the ISBN's edition.
    assert (await ann.post(PATH, json={"isbn": PINK_CAKE})).json()["outcome"] == "added"
    assert await _shelf(ann) == {"Love Is a Pink Cake": ("have", edition)}
    # Again: already. And a want list pasted after doesn't undo having it.
    assert (await ann.post(PATH, json={"isbn": PINK_CAKE})).json()["outcome"] == "already"
    again = (await ann.post(PATH, json={"isbn": PINK_CAKE, "state": "want"})).json()
    assert (again["outcome"], again["state"]) == ("already", "have")
    assert await _shelf(ann) == {"Love Is a Pink Cake": ("have", edition)}
    # None of it asked Open Library, and nothing was asked to be indexed.
    assert len(openlib.requests) == asked
    assert await adb.scalar(text("SELECT count(*) FROM book_requests")) == 0


async def test_what_isnt_a_book_open_library_knows(people, client, openlib) -> None:
    ann = await people("ann")
    unknown = (await ann.post(PATH, json={"isbn": "9780306406157"})).json()
    assert unknown["outcome"] == "not_found"
    assert (await ann.post(PATH, json={"isbn": "12345"})).status_code == 422
    openlib.fail_with = 503
    assert (await ann.post(PATH, json={"isbn": "9781399611329"})).status_code == 502
    assert (await client.post(PATH, json={"isbn": PINK_CAKE})).status_code == 401
    assert await _shelf(ann) == {}


async def test_a_member_adds_so_many_new_books_a_day(people, openlib, monkeypatch) -> None:
    monkeypatch.setattr(shelf, "NEW_PER_DAY", 1)
    openlib.add_edition("9781399611329", title="Love Is a Pink Cake (UK)")
    ann, mo = await people("ann"), await people("mo", role="moderator")
    assert (await ann.post(PATH, json={"isbn": PINK_CAKE})).json()["outcome"] == "new"
    over = await ann.post(PATH, json={"isbn": "9781399611329"})
    assert over.status_code == 429
    # A moderator isn't limited.
    openlib.add_edition("9780306406157", title="Another")
    assert (await mo.post(PATH, json={"isbn": "9780306406157"})).status_code == 200


async def test_no_agreement_is_needed_for_this(people, openlib) -> None:
    """Ray, 2026-12-06: an exception to "everyone who adds to the catalog
    accepts the contributor agreement first", since nothing in a book from
    Open Library is their own writing."""
    cy = await people("cy", agreed=False)
    assert (await cy.post("/api/sources", json={"isbn": PINK_CAKE})).status_code == 403
    assert (await cy.post(PATH, json={"isbn": PINK_CAKE})).json()["outcome"] == "new"


async def test_a_batch_goes_to_the_shelf_chosen(people, adb, openlib) -> None:
    """Ray, 2026-12-06: shelves in places, and ordered. A book already on
    another of her shelves stays there, raised if the batch is nearer had."""
    mo, ann, bo = await people("mo", role="moderator"), await people("ann"), await people("bo")
    assert (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).status_code == 201
    openlib.add_edition("9781399611329", title="Another Cake")
    kitchen, loft = await _shelf_named(ann, "Kitchen"), await _shelf_named(ann, "Loft")

    out = (await ann.post(PATH, json={"isbn": PINK_CAKE, "state": "want", "shelf_id": loft})).json()
    assert (out["outcome"], out["shelf_name"], out["state"]) == ("added", "Loft", "want")
    # Pasted onto the kitchen, as ordered: it stays in the loft, ordered now.
    moved = (
        await ann.post(PATH, json={"isbn": PINK_CAKE, "state": "ordered", "shelf_id": kitchen})
    ).json()
    assert (moved["outcome"], moved["shelf_name"], moved["state"]) == ("added", "Loft", "ordered")
    # Wanted again: it stays ordered.
    kept = (await ann.post(PATH, json={"isbn": PINK_CAKE, "state": "want"})).json()
    assert (kept["outcome"], kept["shelf_name"], kept["state"]) == ("already", "Loft", "ordered")
    # Another edition, new to OpenLarder, of the same work: the same book,
    # so it's where the book is, already. (It said "new" until #253, and
    # sent Mo's published book back for review as Ann's.)
    new = (
        await ann.post(
            PATH, json={"isbn": "9781399611329", "shelf_id": kitchen, "state": "ordered"}
        )
    ).json()
    assert (new["outcome"], new["shelf_name"], new["state"]) == ("already", "Loft", "ordered")
    # Not onto a shelf she can't change.
    assert (await bo.post(PATH, json={"isbn": PINK_CAKE, "shelf_id": loft})).status_code == 404
