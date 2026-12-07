"""An ISBN of an Open Library work that has been split here asks whoever
adds it which book it's of (books.py, book_split.family). *Ray, 2026-12-06:
ask whoever adds it.* And an edition joining a book already here leaves that
book's adder and review alone."""

from sqlalchemy import text

from fake_openlibrary import PINK_CAKE

UK = "9781399611329"
THIRD = "9780306406157"


async def _edition(adb, isbn13):
    return str(await adb.scalar(text("SELECT id FROM editions WHERE isbn13 = :i"), {"i": isbn13}))


async def _source_of(adb, isbn13):
    return str(
        await adb.scalar(text("SELECT source_id FROM editions WHERE isbn13 = :i"), {"i": isbn13})
    )


async def test_a_new_edition_leaves_the_book_as_it_was(people, adb, openlib) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    con = await people("con", role="contributor")
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    openlib.add_edition(UK, title="Love Is a Pink Cake (UK)")
    openlib.add_edition(THIRD)

    async def adder_and_review():
        return tuple(
            (
                await adb.execute(
                    text(
                        "SELECT u.display_name, s.review FROM sources s"
                        " JOIN users u ON u.id = s.created_by WHERE s.id = :s"
                    ),
                    {"s": book},
                )
            ).one()
        )

    # A member pasting it on her shelf: on her shelf at that edition; the
    # book still Mo's and published.
    out = (await ann.post("/api/shelf/isbn", json={"isbn": UK})).json()
    assert (out["outcome"], out["source_id"]) == ("added", book)
    assert await adder_and_review() == ("mo", "published")
    shelved = [
        b["edition_id"] for s in (await ann.get("/api/shelf")).json()["shelves"] for b in s["books"]
    ]
    assert shelved == [await _edition(adb, UK)]
    # Nor is the book asked for: it's here.
    assert await adb.scalar(text("SELECT count(*) FROM book_requests")) == 0

    # A contributor adding one on Sources: the same.
    r = await con.post("/api/sources", json={"isbn": THIRD})
    assert (r.status_code, r.json()["id"]) == (201, book)
    assert await adder_and_review() == ("mo", "published")


async def test_an_isbn_of_a_split_work_asks_which(people, adb, openlib) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    old = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    openlib.add_edition(UK, title="Love Is a Pink Cake (UK)", publish_date="2023")
    assert (await mo.post("/api/sources", json={"isbn": UK})).json()["id"] == old
    split = await mo.post(
        f"/api/sources/{old}/split",
        json={"editions": [await _edition(adb, UK)], "title": "Pink Cake UK"},
    )
    new = split.json()["id"]
    openlib.add_edition(THIRD)

    # On Sources: asked, with both, and their editions to tell them by.
    asked = await mo.post("/api/sources", json={"isbn": THIRD})
    assert asked.status_code == 409
    detail = asked.json()["detail"]
    assert detail["message"].endswith("Which is it an edition of?")
    assert [(c["id"], c["title"]) for c in detail["choices"]] == [
        (old, "Love Is a Pink Cake"),
        (new, "Pink Cake UK"),
    ]
    assert detail["choices"][1]["editions"] == [
        f"Love Is a Pink Cake (UK) · Norton & Company, Incorporated, W. W. · 2023 · {UK}"
    ]
    assert (
        await adb.scalar(text("SELECT count(*) FROM editions WHERE isbn13 = :i"), {"i": THIRD}) == 0
    )
    # A book that isn't one of them asks again.
    other = await mo.post("/api/sources/websites", json={"address": "https://example.com/"})
    again = await mo.post("/api/sources", json={"isbn": THIRD, "into": other.json()["id"]})
    assert (again.status_code, "choices" in again.json()["detail"]) == (409, True)

    # On a shelf: the same question, as that line's outcome.
    out = (await ann.post("/api/shelf/isbn", json={"isbn": THIRD})).json()
    assert out["outcome"] == "which"
    assert [c["id"] for c in out["choices"]] == [old, new]
    out = (await ann.post("/api/shelf/isbn", json={"isbn": THIRD, "into": new})).json()
    assert (out["outcome"], out["source_id"]) == ("added", new)
    assert await _source_of(adb, THIRD) == new

    # Merged back, it's one book again, and nothing asks.
    await mo.post(f"/api/sources/{new}/merge", json={"into": old})
    openlib.add_edition("9780000000002")
    r = await mo.post("/api/sources", json={"isbn": "9780000000002"})
    assert (r.status_code, r.json()["id"]) == (201, old)


async def test_a_book_split_twice_offers_all_three(people, adb, openlib) -> None:
    mo = await people("mo", role="moderator")
    old = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    for isbn13 in (UK, THIRD):
        openlib.add_edition(isbn13)
        await mo.post("/api/sources", json={"isbn": isbn13})
    first = await mo.post(
        f"/api/sources/{old}/split",
        json={
            "editions": [await _edition(adb, UK), await _edition(adb, THIRD)],
            "title": "Second",
        },
    )
    second = await mo.post(
        f"/api/sources/{first.json()['id']}/split",
        json={"editions": [await _edition(adb, THIRD)], "title": "Third"},
    )
    assert second.status_code == 200, second.text
    openlib.add_edition("9780000000002")
    detail = (await mo.post("/api/sources", json={"isbn": "9780000000002"})).json()["detail"]
    assert [c["title"] for c in detail["choices"]] == ["Love Is a Pink Cake", "Second", "Third"]
