"""A book you want (routers/shelf.py; migration 0078), or have ordered
(0089): states of a book on a shelf, beside a book you have. *Ray,
2026-11-14; 2026-12-06.*"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from test_larder import _group_of
from test_shelf import _book, _first, _mine, _on, _recipe


def _here(on_shelf) -> tuple[str | None, str | None]:
    [shelf] = on_shelf["shelves"]
    return shelf["state"], shelf["edition_id"]


async def test_a_book_is_wanted_ordered_or_had(people, adb) -> None:
    mo, ann, bo = await people("mo", role="moderator"), await people("ann"), await people("bo")
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    jolene, _ = await _book(mo, adb, "Jolene")

    wanted = await _on(ann, plenty, state="want")
    assert wanted.status_code == 200, wanted.text
    assert _here(wanted.json()) == ("want", None)
    shelf = await _first(ann)
    await _on(ann, jolene, shelf)
    assert await _mine(ann) == [("My shelf", "Jolene", "have"), ("My shelf", "Plenty", "want")]
    # Nobody else's.
    assert (await bo.get(f"/api/shelf/{plenty}")).json()["shelves"] == []

    # Ordered, the edition bought: the one row changes.
    ordered = (await _on(ann, plenty, shelf, state="ordered", edition_id=plenty_ed)).json()
    assert _here(ordered) == ("ordered", plenty_ed)
    # It's arrived.
    had = (await _on(ann, plenty, shelf, edition_id=plenty_ed)).json()
    assert _here(had) == ("have", plenty_ed)
    assert await adb.scalar(text("SELECT count(*) FROM shelf_books")) == 2

    # And back to wanting it (she gave it away): the edition goes.
    assert _here((await _on(ann, plenty, shelf, state="want", edition_id=plenty_ed)).json()) == (
        "want",
        None,
    )
    # Taken off, it's none of them.
    assert (await ann.delete(f"/api/shelf/shelves/{shelf}/books/{plenty}")).status_code == 204
    assert _here((await ann.get(f"/api/shelf/{plenty}")).json()) == (None, None)


async def test_a_wanted_book_takes_no_edition(people, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    wanted = await _on(ann, plenty, state="want", edition_id=plenty_ed)
    assert wanted.status_code == 200 and _here(wanted.json()) == ("want", None)
    # Nor will the database have one, whatever writes it.
    with pytest.raises(DBAPIError):
        async with adb.begin_nested():
            await adb.execute(
                text("UPDATE shelf_books SET edition_id = :e WHERE source_id = :s"),
                {"e": plenty_ed, "s": plenty},
            )
    with pytest.raises(DBAPIError):
        async with adb.begin_nested():
            await adb.execute(
                text("UPDATE shelf_books SET state = 'borrowed' WHERE source_id = :s"),
                {"s": plenty},
            )
    # An ordered one may: it's been bought.
    await adb.execute(
        text("UPDATE shelf_books SET state = 'ordered', edition_id = :e WHERE source_id = :s"),
        {"e": plenty_ed, "s": plenty},
    )


async def test_a_state_that_isnt_one_is_refused(people, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    plenty, _ = await _book(mo, adb, "Plenty")
    assert (await _on(ann, plenty, state="borrowed")).status_code == 422
    assert await _mine(ann) == []


async def test_only_a_book_can_be_wanted_and_only_one_you_can_see(people, adb) -> None:
    ann, bo = await people("ann"), await people("bo")
    site = await adb.scalar(
        text(
            "INSERT INTO sources (title, kind, host) VALUES ('Smitten', 'website', 'smitten.com')"
            " RETURNING id"
        )
    )
    box = (
        await bo.post("/api/sources/family", json={"title": "Bo's Box", "acknowledged": True})
    ).json()["id"]
    assert (await _on(ann, site, state="want")).status_code == 422
    assert (await _on(ann, box, state="want")).status_code == 404


async def test_search_with_your_shelf_leaves_wanted_and_ordered_books_out(people, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    jolene, jolene_ed = await _book(mo, adb, "Jolene")
    salt, salt_ed = await _book(mo, adb, "Salt")
    await _recipe(mo, plenty, plenty_ed, "Green Shakshuka")
    await _recipe(mo, jolene, jolene_ed, "Red Shakshuka")
    await _recipe(mo, salt, salt_ed, "Salted Shakshuka")
    await _on(ann, plenty)
    shelf = await _first(ann)
    await _on(ann, jolene, shelf, state="want")
    # Ordered isn't had until it's arrived (Ray, 2026-12-06).
    await _on(ann, salt, shelf, state="ordered")

    found = (await ann.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    # The count beside "Only books on my shelf" is of the books she has.
    assert found["shelf_books"] == 1
    assert [r["title"] for r in found["recipes"]] == ["Green Shakshuka"]

    # Once she has them, they're in.
    await _on(ann, jolene, shelf)
    await _on(ann, salt, shelf)
    found = (await ann.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert found["shelf_books"] == 3 and found["total"] == 3

    # With none had, the shelf is empty as far as search goes.
    for book, state in ((plenty, "want"), (jolene, "ordered"), (salt, "want")):
        await _on(ann, book, shelf, state=state)
    empty = (await ann.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert (empty["shelf_books"], empty["total"]) == (0, 0)


async def test_wanted_books_are_shared_with_the_shelf(people, adb) -> None:
    mo = await people("mo", role="moderator")
    ann, bob, cy, dee = (
        await people("ann"),
        await people("bob"),
        await people("cy"),
        await people("dee"),
    )
    group = await _group_of(ann, (bob, "view"), (cy, "edit"))
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    await _recipe(mo, plenty, plenty_ed, "Green Shakshuka")
    await _on(ann, plenty, state="want")
    shelf = await _first(ann)

    # Not shared: nobody sees what she wants.
    assert (await bob.get(f"/api/shelf/{plenty}")).json()["shelves"] == []
    await ann.put(f"/api/shelf/shelves/{shelf}/groups", json={"groups": [group]})

    [seen] = (await bob.get("/api/shelf")).json()["shelves"]
    assert [(b["title"], b["state"]) for b in seen["books"]] == [("Plenty", "want")]
    [other] = (await bob.get(f"/api/shelf/{plenty}")).json()["shelves"]
    assert (other["owner_name"], other["state"]) == ("ann", "want")
    assert (await dee.get(f"/api/shelf/{plenty}")).json()["shelves"] == []
    # A book she only wants isn't one the household has: not in his search.
    found = (await bob.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert (found["shelf_books"], found["total"]) == (0, 0)

    # A viewer can't change it; an editor can say she has it now.
    assert (await _on(bob, plenty, shelf)).status_code == 403
    got = await _on(cy, plenty, shelf, edition_id=plenty_ed)
    assert got.status_code == 200
    assert await _mine(ann) == [("My shelf", "Plenty", "have")]
    found = (await bob.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert found["shelf_books"] == 1


async def test_a_merge_keeps_the_state_nearest_had(people, adb) -> None:
    mo = await people("mo", role="moderator")
    ann, bo, cy, dee = (
        await people("ann"),
        await people("bo"),
        await people("cy"),
        await people("dee"),
    )
    kept, _ = await _book(mo, adb, "Plenty")
    gone, gone_ed = await _book(mo, adb, "Plenty (paperback)")
    # Ann wants the one kept and has the one that goes: she has it.
    await _on(ann, kept, state="want")
    await _on(ann, gone, edition_id=gone_ed)
    # Bo has the one kept and wants the other: he has it still.
    await _on(bo, kept)
    await _on(bo, gone, state="want")
    # Cy wants the one that goes: he wants the one kept.
    await _on(cy, gone, state="want")
    # Dee wants the one kept and has ordered the other: she has ordered it.
    await _on(dee, kept, state="want")
    await _on(dee, gone, state="ordered", edition_id=gone_ed)

    merged = await mo.post(f"/api/sources/{gone}/merge", json={"into": kept})
    assert merged.status_code == 200, merged.text
    for who, state, edition in (
        (ann, "have", gone_ed),
        (bo, "have", None),
        (cy, "want", None),
        (dee, "ordered", gone_ed),
    ):
        [shelf] = (await who.get("/api/shelf")).json()["shelves"]
        assert [(b["id"], b["state"], b["edition_id"]) for b in shelf["books"]] == [
            (kept, state, edition)
        ]


async def test_what_is_put_on_a_shelf_without_a_state_is_had(adb) -> None:
    """The column's default: a row written without a state, as every row
    before migration 0078 was."""
    user = await adb.scalar(
        text("INSERT INTO users (issuer, subject) VALUES ('test', 'before') RETURNING id")
    )
    shelf = await adb.scalar(
        text("INSERT INTO shelves (owner_id, name) VALUES (:u, 'Kitchen') RETURNING id"),
        {"u": user},
    )
    book = await adb.scalar(text("INSERT INTO sources (title) VALUES ('Plenty') RETURNING id"))
    await adb.execute(
        text("INSERT INTO shelf_books (shelf_id, source_id) VALUES (:s, :b)"),
        {"s": shelf, "b": book},
    )
    assert await adb.scalar(text("SELECT state FROM shelf_books")) == "have"
