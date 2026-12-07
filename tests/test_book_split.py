"""Splitting editions off a book into one of their own (book_split.py).
*Ray, 2026-12-06: "split editions from books.... sometimes open library
does a horrible job with that"; a recipe in both, the moderator's to
choose, one by one.*"""

import uuid

from sqlalchemy import text

from test_book_merge import _book


async def _two_books_in_one(mo, adb):
    """Plenty, with Plenty More put in it as a second edition, as Open
    Library does when it has the two under one work."""
    book, plenty = await _book(mo, adb, "Plenty", ["Yotam Ottolenghi"], "9780393541113")
    more = str(
        await adb.scalar(
            text(
                "INSERT INTO editions (source_id, title, isbn13, published_year)"
                " VALUES (:s, 'Plenty More', '9781607746218', 2014) RETURNING id"
            ),
            {"s": book},
        )
    )
    await adb.execute(
        text(
            "UPDATE sources SET open_library_work_id = 'OL1W', subtitle = 'Vibrant' WHERE id = :s"
        ),
        {"s": book},
    )
    return book, plenty, more


async def _recipe(mo, book, title, *places):
    r = await mo.post(
        f"/api/sources/{book}/recipes",
        json={
            "title": title,
            "editions": [{"edition_id": e, "page": p} for e, p in places],
            "ingredients": ["eggs"],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_editions_split_off_with_their_recipes_and_copies(people, client, adb) -> None:
    mo, ann, bob = await people("mo", role="moderator"), await people("ann"), await people("bob")
    book, plenty, more = await _two_books_in_one(mo, adb)
    known = {(t["kind"], t["name"]): t["id"] for t in (await client.get("/api/tags")).json()}
    italian = known[("cuisine", "Italian")]
    await mo.put(f"/api/sources/{book}/tags", json={"tags": [italian]})
    shakshuka = await _recipe(mo, book, "Shakshuka", (plenty, "12"))
    couscous = await _recipe(mo, book, "Green Couscous", (more, "40"))
    # Printed in both: one stays, one goes, as the moderator chooses.
    soup = await _recipe(mo, book, "Leek Soup", (plenty, "20"), (more, "22"))
    salad = await _recipe(mo, book, "Fig Salad", (plenty, "30"), (more, "33"))
    # Ann has Plenty More; Bob has Plenty, and wants the book (no edition).
    await ann.post(f"/api/shelf/{book}", json={"edition_id": more})
    await bob.post(f"/api/shelf/{book}", json={"edition_id": plenty})

    plan = (await mo.get(f"/api/sources/{book}/split", params={"edition": [more]})).json()
    assert (plan["going"], plan["staying"], plan["shelved"]) == (1, 1, 1)
    assert [(s["title"], s["going"], s["staying"]) for s in plan["shared"]] == [
        ("Fig Salad", ["Plenty More (2014), p. 33"], ["Plenty, p. 30"]),
        ("Leek Soup", ["Plenty More (2014), p. 22"], ["Plenty, p. 20"]),
    ]

    r = await mo.post(
        f"/api/sources/{book}/split",
        json={"editions": [more], "title": " Plenty  More ", "moving": [salad]},
    )
    assert r.status_code == 200, r.text
    new = r.json()["id"]
    old_page = (await client.get(f"/api/sources/{book}")).json()
    new_page = (await client.get(f"/api/sources/{new}")).json()
    assert [e["id"] for e in old_page["editions"]] == [plenty]
    assert [e["id"] for e in new_page["editions"]] == [more]
    # The edition's own title, now the book's, isn't said twice.
    assert new_page["title"] == "Plenty More" and new_page["editions"][0]["title"] is None
    assert new_page["subtitle"] == "Vibrant"
    assert [c["credited_as"] for c in new_page["credits"]] == ["Yotam Ottolenghi"]
    assert [t["id"] for t in new_page["tags"]] == [italian]
    assert sorted(x["title"] for x in old_page["recipes"]) == ["Leek Soup", "Shakshuka"]
    assert sorted(x["title"] for x in new_page["recipes"]) == ["Fig Salad", "Green Couscous"]

    async def pages(recipe):
        found = (await client.get(f"/api/recipes/{recipe}")).json()
        return found["source"]["id"], [(p["edition_id"], p["page"]) for p in found["pages"]]

    assert await pages(shakshuka) == (book, [(plenty, "12")])
    assert await pages(couscous) == (new, [(more, "40")])
    # Each keeps only its page in the book it's in.
    assert await pages(soup) == (book, [(plenty, "20")])
    assert await pages(salad) == (new, [(more, "33")])

    # Ann's copy is of the new book; Bob's still the old.
    async def shelved(who):
        return [
            (b["id"], b["edition_id"])
            for s in (await who.get("/api/shelf")).json()["shelves"]
            for b in s["books"]
        ]

    assert await shelved(ann) == [(new, more)]
    assert await shelved(bob) == [(book, plenty)]

    # Recorded, with the work, and in the edit history.
    row = (
        await adb.execute(
            text("SELECT from_id, to_id, open_library_work_id, recipes FROM book_splits")
        )
    ).one()
    assert (str(row[0]), str(row[1]), row[2]) == (book, new, "OL1W")
    assert sorted(row[3]) == sorted([couscous, salad])
    newest = (await client.get(f"/api/sources/{new}/history")).json()[0]
    assert newest["by"] == "mo" and newest["via"] == f"split:{book}"
    # The work stays with the book Open Library means.
    assert (
        await adb.scalar(
            text("SELECT open_library_work_id FROM sources WHERE id = :s"), {"s": book}
        )
        == "OL1W"
    )

    # Merged back, it's as it was: the way to undo it.
    back = await mo.post(f"/api/sources/{new}/merge", json={"into": book})
    assert back.status_code == 200, back.text
    whole = (await client.get(f"/api/sources/{book}")).json()
    assert sorted(e["id"] for e in whole["editions"]) == sorted([plenty, more])
    assert len(whole["recipes"]) == 4


async def test_what_can_be_split_and_by_whom(people, adb) -> None:
    mo, con = await people("mo", role="moderator"), await people("con", role="contributor")
    book, plenty, more = await _two_books_in_one(mo, adb)
    other, elsewhere = await _book(mo, adb, "Jolene")
    soup = await _recipe(mo, book, "Leek Soup", (plenty, "20"))

    async def split(who=mo, **body):
        body = {"editions": [more], "title": "Plenty More", **body}
        return await who.post(f"/api/sources/{book}/split", json=body)

    assert (await split(con)).status_code == 403
    for body, said in (
        ({"editions": [plenty, more]}, "At least one edition stays with the book."),
        ({"editions": [elsewhere]}, "Those aren't all editions of this book."),
        ({"title": "  "}, "Give the new book a title."),
        ({"moving": [soup]}, "Only a recipe in both can be chosen to go."),
    ):
        r = await split(**body)
        assert (r.status_code, r.json()["detail"]) == (422, said), body
    assert (await split(editions=[])).status_code == 422
    plan = await mo.get(f"/api/sources/{book}/split", params={"edition": [plenty, more]})
    assert plan.status_code == 422
    # Nothing changed by any of those.
    assert await adb.scalar(text("SELECT count(*) FROM book_splits")) == 0
    assert await adb.scalar(text("SELECT count(*) FROM sources")) == 2
    # A source that isn't a book has no editions to split.
    site = await mo.post("/api/sources/websites", json={"address": "https://example.com/"})
    r = await mo.get(
        f"/api/sources/{site.json()['id']}/split", params={"edition": [str(uuid.uuid4())]}
    )
    assert (r.status_code, r.json()["detail"]) == (422, "Only a book's editions can be split off.")
    assert (
        await mo.get(f"/api/sources/{uuid.uuid4()}/split", params={"edition": [more]})
    ).status_code == 404
    assert other
