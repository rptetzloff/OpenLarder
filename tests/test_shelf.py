"""Your shelves (routers/shelf.py): the books you own, and searching them;
since migration 0089 several shelves, named, each shared on its own."""

from sqlalchemy import text


async def _book(mo, adb, title):
    book = (await mo.post("/api/sources/manual", json={"title": title})).json()["id"]
    edition = str(
        await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    )
    return book, edition


async def _recipe(mo, book, edition, title):
    r = await mo.post(
        f"/api/sources/{book}/recipes",
        json={"title": title, "editions": [{"edition_id": edition, "page": "12"}]},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _on(who, book, shelf=None, **body):
    """A book onto a shelf: the one named, or your first (made if none)."""
    path = f"/api/shelf/shelves/{shelf}/books/{book}" if shelf else f"/api/shelf/{book}"
    r = await (who.put(path, json=body) if shelf else who.post(path, json=body))
    return r


async def _shelf_named(who, name="Kitchen") -> str:
    r = await who.post("/api/shelf/shelves", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _first(who) -> str:
    return next(s["id"] for s in (await who.get("/api/shelf")).json()["shelves"] if s["mine"])


async def _mine(who) -> list[tuple[str, str, str]]:
    """Every book on your own shelves: (shelf, title, state)."""
    return [
        (s["name"], b["title"], b["state"])
        for s in (await who.get("/api/shelf")).json()["shelves"]
        if s["mine"]
        for b in s["books"]
    ]


def _states(on_shelf) -> list[tuple[str, str | None]]:
    """A book's page: (shelf, state) on each shelf you see."""
    return [(s["name"], s["state"]) for s in on_shelf["shelves"]]


async def test_a_shelf_is_its_owners(people, client, adb) -> None:
    mo, ann, bo = await people("mo", role="moderator"), await people("ann"), await people("bo")
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    jolene, jolene_ed = await _book(mo, adb, "Jolene")

    # Her first book makes her first shelf.
    first = (await _on(ann, plenty, edition_id=plenty_ed)).json()
    [mine] = first["shelves"]
    assert (mine["name"], mine["mine"], mine["state"], mine["edition_id"]) == (
        "My shelf",
        True,
        "have",
        plenty_ed,
    )
    await _on(ann, jolene)
    [shelf] = (await ann.get("/api/shelf")).json()["shelves"]
    assert [(b["title"], b["edition_id"]) for b in shelf["books"]] == [
        ("Jolene", None),
        ("Plenty", plenty_ed),
    ]

    # Nobody else's.
    assert (await bo.get("/api/shelf")).json()["shelves"] == []
    assert (await bo.get(f"/api/shelf/{plenty}")).json()["shelves"] == []
    assert (await client.get("/api/shelf")).status_code == 401
    assert (await client.post(f"/api/shelf/{plenty}", json={})).status_code == 401
    assert (await _on(bo, jolene, shelf["id"])).status_code == 404

    # Another book's edition, a website, a book you can't see: refused.
    assert (await _on(ann, plenty, shelf["id"], edition_id=jolene_ed)).status_code == 422
    site = await adb.scalar(
        text(
            "INSERT INTO sources (title, kind, host) VALUES ('Smitten', 'website', 'smitten.com')"
            " RETURNING id"
        )
    )
    box = (
        await bo.post("/api/sources/family", json={"title": "Bo's Box", "acknowledged": True})
    ).json()["id"]
    await adb.commit()
    assert (await _on(ann, site, shelf["id"])).status_code == 422
    assert (await _on(ann, box, shelf["id"])).status_code == 404

    # Changing the edition, then taking it off.
    changed = (await _on(ann, plenty, shelf["id"])).json()
    assert changed["shelves"][0]["edition_id"] is None
    gone = await ann.delete(f"/api/shelf/shelves/{shelf['id']}/books/{plenty}")
    assert gone.status_code == 204
    assert await _mine(ann) == [("My shelf", "Jolene", "have")]


async def test_shelves_are_named_ordered_and_removed_whole(people, adb) -> None:
    """Ray, 2026-12-06: "separate shelf locations for books"."""
    mo, ann, bo = await people("mo", role="moderator"), await people("ann"), await people("bo")
    plenty, _ = await _book(mo, adb, "Plenty")
    kitchen = await _shelf_named(ann, "  Kitchen  ")
    loft = await _shelf_named(ann, "Loft")
    assert [s["name"] for s in (await ann.get("/api/shelf")).json()["shelves"]] == [
        "Kitchen",
        "Loft",
    ]
    # Her first shelf, for a book put on "a shelf": none is made.
    await _on(ann, plenty)
    assert await _mine(ann) == [("Kitchen", "Plenty", "have")]

    renamed = await ann.patch(f"/api/shelf/shelves/{loft}", json={"name": "Attic", "position": -1})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Attic"
    assert [s["name"] for s in (await ann.get("/api/shelf")).json()["shelves"]] == [
        "Attic",
        "Kitchen",
    ]
    assert (await ann.post("/api/shelf/shelves", json={"name": "  "})).status_code == 422
    # Only hers to name or remove.
    assert (
        await bo.patch(f"/api/shelf/shelves/{kitchen}", json={"name": "Mine"})
    ).status_code == 404
    assert (await bo.delete(f"/api/shelf/shelves/{kitchen}")).status_code == 404

    # Removed, with what's on it.
    assert (await ann.delete(f"/api/shelf/shelves/{kitchen}")).status_code == 204
    assert await _mine(ann) == []
    assert await adb.scalar(text("SELECT count(*) FROM shelf_books")) == 0


async def test_a_book_may_be_on_two_shelves(people, adb) -> None:
    """Ray, 2026-12-06: a copy in the kitchen and another in the loft."""
    mo, ann = await people("mo", role="moderator"), await people("ann")
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    await _recipe(mo, plenty, plenty_ed, "Green Shakshuka")
    kitchen, loft = await _shelf_named(ann, "Kitchen"), await _shelf_named(ann, "Loft")
    await _on(ann, plenty, kitchen)
    both = (await _on(ann, plenty, loft, edition_id=plenty_ed)).json()
    assert _states(both) == [("Kitchen", "have"), ("Loft", "have")]
    # Search counts the book once.
    found = (await ann.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert (found["shelf_books"], found["total"]) == (1, 1)
    # Taken off one, it's on the other.
    await ann.delete(f"/api/shelf/shelves/{kitchen}/books/{plenty}")
    assert await _mine(ann) == [("Loft", "Plenty", "have")]


async def test_search_keeps_to_your_shelf(people, client, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    jolene, jolene_ed = await _book(mo, adb, "Jolene")
    await _recipe(mo, plenty, plenty_ed, "Green Shakshuka")
    await _recipe(mo, jolene, jolene_ed, "Red Shakshuka")

    empty = (await ann.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert (empty["shelf_books"], empty["total"]) == (0, 0)

    await _on(ann, plenty)
    found = (await ann.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert found["shelf_books"] == 1
    assert [r["title"] for r in found["recipes"]] == ["Green Shakshuka"]
    every = (await ann.get("/api/search", params={"q": "shakshuka"})).json()
    assert every["total"] == 2 and every["shelf_books"] is None
    signed_out = await client.get("/api/search", params={"q": "shakshuka", "shelf": True})
    assert signed_out.status_code == 401


async def test_search_keeps_to_the_shelves_named(people, adb) -> None:
    """Ray, 2026-12-06: "Search can keep to one shelf or more"."""
    from test_larder import _group_of

    mo, ann, bob = await people("mo", role="moderator"), await people("ann"), await people("bob")
    books = {}
    for title in ("Plenty", "Jolene", "Falastin", "Zaitoun"):
        book, edition = await _book(mo, adb, title)
        await _recipe(mo, book, edition, f"{title} Shakshuka")
        books[title] = book
    await _on(ann, books["Plenty"])
    home = await _first(ann)
    cabin = await _shelf_named(ann, "Cabin")
    await _on(ann, books["Jolene"], cabin)
    # Wanted, on the shelf named: still not what's in the kitchen.
    await _on(ann, books["Zaitoun"], cabin, state="want")
    # Bob's shelf, shared with a group Ann is in; and one of his that isn't.
    await _on(bob, books["Falastin"])
    shared = await _first(bob)
    await bob.put(
        f"/api/shelf/shelves/{shared}/groups",
        json={"groups": [await _group_of(bob, (ann, "view"))]},
    )
    hidden = await _shelf_named(bob, "Hidden")
    await _on(bob, books["Zaitoun"], hidden)

    async def found(*shelves, shelf=True):
        params = {"q": "shakshuka", "shelf": shelf, "shelf_list": list(shelves)}
        r = (await ann.get("/api/search", params=params)).json()
        return r["shelf_books"], sorted(x["title"].split()[0] for x in r["recipes"])

    assert await found() == (3, ["Falastin", "Jolene", "Plenty"])
    assert await found(cabin) == (1, ["Jolene"])
    assert await found(home, shared) == (2, ["Falastin", "Plenty"])
    # A shelf she can't see names nothing, alone or with hers.
    assert await found(hidden) == (0, [])
    assert await found(hidden, cabin) == (1, ["Jolene"])
    # Shelves named without keeping to shelves: they don't narrow anything.
    r = (await ann.get("/api/search", params={"q": "shakshuka", "shelf_list": [cabin]})).json()
    assert r["total"] == 4 and r["shelf_books"] is None
    many = {"q": "shakshuka", "shelf": True, "shelf_list": [cabin] * 51}
    assert (await ann.get("/api/search", params=many)).status_code == 422

    # Recipes from books not hers (*Ray, 2026-12-06: "show books that are
    # *not* on a user's shelf too"; both*): those she doesn't have, Zaitoun
    # she wants among them; those on none of her shelves, none here. A
    # website's recipe isn't from a book, so it isn't found by either.
    site = await mo.post("/api/sources/websites", json={"address": "https://example.com/"})
    web = await mo.post(
        f"/api/sources/{site.json()['id']}/recipes",
        json={"title": "Website Shakshuka", "web_address": "https://example.com/shakshuka"},
    )
    assert web.status_code == 201, web.text

    async def not_hers(which, *shelves):
        params = {"q": "shakshuka", "not_mine": which, "shelf_list": list(shelves)}
        r = await ann.get("/api/search", params=params)
        assert r.status_code == 200, r.text
        return sorted(x["title"].split()[0] for x in r.json()["recipes"])

    assert await not_hers("have") == ["Zaitoun"]
    assert await not_hers("shelf") == []
    # Of the shelves checked: not on her cabin, maybe on her home shelf.
    assert await not_hers("shelf", cabin) == ["Falastin", "Plenty"]
    assert await not_hers("have", home) == ["Falastin", "Jolene", "Zaitoun"]
    both = {"q": "shakshuka", "shelf": True, "not_mine": "have"}
    assert (await ann.get("/api/search", params=both)).status_code == 422
    assert (await ann.get("/api/search", params={"q": "x", "not_mine": "all"})).status_code == 422


async def test_sources_keep_to_your_books(people, client, adb) -> None:
    """*Ray, 2026-12-06: your own decades and cuisines, on Sources and Your
    shelves; the books you have, on your shelves and those shared with
    you.* Every count is then of yours; wanted ones and a shelf not shared
    with you are left out."""
    from test_larder import _group_of

    mo, ann, bob = await people("mo", role="moderator"), await people("ann"), await people("bob")
    known = {(t["kind"], t["name"]): t["id"] for t in (await client.get("/api/tags")).json()}
    italian, thai = known[("cuisine", "Italian")], known[("cuisine", "Thai")]
    books = {}
    for title, year, tags in (
        ("Marcella", 1973, [italian]),
        ("Pok Pok", 2013, [thai]),
        ("Salt", 2017, [italian, thai]),
        ("Zaitoun", 2018, [italian]),
        ("Jolene", 2019, [thai]),
    ):
        books[title], _ = await _book(mo, adb, title)
        await adb.execute(
            text("UPDATE editions SET published_year = :y WHERE source_id = :s"),
            {"y": year, "s": books[title]},
        )
        put = await mo.put(f"/api/sources/{books[title]}/tags", json={"tags": tags})
        assert put.status_code == 200, put.text
    await _on(ann, books["Marcella"])
    home = await _first(ann)
    cabin = await _shelf_named(ann, "Cabin")
    await _on(ann, books["Pok Pok"], cabin)
    await _on(ann, books["Zaitoun"], state="want")
    # Bob's shelf shared with Ann; and one of his that isn't.
    await _on(bob, books["Salt"])
    await bob.put(
        f"/api/shelf/shelves/{await _first(bob)}/groups",
        json={"groups": [await _group_of(bob, (ann, "view"))]},
    )
    hidden = await _shelf_named(bob, "Hidden")
    await _on(bob, books["Jolene"], hidden)

    async def mine(**params):
        r = (await ann.get("/api/sources", params={"mine": True, **params})).json()
        cuisines = [(c["name"], c["sources"]) for c in r["cuisines"]]
        return sorted(s["title"] for s in r["sources"]), r["total"], r["decades"], cuisines

    assert await mine() == (
        ["Marcella", "Pok Pok", "Salt"],
        3,
        {"1970": 1, "2010": 2},
        [("Italian", 2), ("Thai", 2)],
    )
    assert await mine(decade=2010) == (
        ["Pok Pok", "Salt"],
        2,
        {"1970": 1, "2010": 2},
        [("Thai", 2), ("Italian", 1)],
    )
    assert (await mine(cuisine=italian))[:3] == (["Marcella", "Salt"], 2, {"1970": 1, "2010": 1})
    # Kept to some shelves: hers, not the one Bob shares (*Ray: the option
    # that leaves a family's shelf off*); his hidden one names nothing.
    assert (await mine(shelf_list=[home, cabin]))[:2] == (["Marcella", "Pok Pok"], 2)
    assert (await mine(shelf_list=[hidden]))[:2] == ([], 0)
    many = {"mine": True, "shelf_list": [home] * 51}
    assert (await ann.get("/api/sources", params=many)).status_code == 422
    # Books not hers (*Ray, 2026-12-06*): those she doesn't have, the one
    # she wants and Bob's hidden one; those on none of her shelves, only
    # his; of her own shelves, Bob's shared one too (Zaitoun, wanted on
    # her home shelf, is on one of them). A magazine is no book.
    saveur = await mo.post("/api/sources/periodicals", json={"kind": "magazine", "title": "Saveur"})
    assert saveur.status_code == 200, saveur.text

    async def not_hers(which, *shelves):
        params = {"not_mine": which, "shelf_list": list(shelves)}
        r = (await ann.get("/api/sources", params=params)).json()
        return sorted(s["title"] for s in r["sources"]), r["decades"]

    assert await not_hers("have") == (["Jolene", "Zaitoun"], {"2010": 2})
    assert await not_hers("shelf") == (["Jolene"], {"2010": 1})
    assert (await not_hers("shelf", home, cabin))[0] == ["Jolene", "Salt"]
    assert (await not_hers("have", home, cabin))[0] == ["Jolene", "Salt", "Zaitoun"]
    both = {"mine": True, "not_mine": "have"}
    assert (await ann.get("/api/sources", params=both)).status_code == 422
    assert (await client.get("/api/sources", params={"not_mine": "have"})).status_code == 401
    # Everyone's, without it, whatever shelves are named: the magazine too.
    assert (await ann.get("/api/sources", params={"shelf_list": [cabin]})).json()["total"] == 6
    every = (await ann.get("/api/sources")).json()
    assert every["total"] == 6 and every["decades"] == {"1970": 1, "2010": 4}
    assert (await client.get("/api/sources", params={"mine": True})).status_code == 401


async def test_books_move_between_shelves(people, adb) -> None:
    """Splitting "My shelf" into the places the books are."""
    from test_larder import _group_of

    mo, ann, bob, cy = (
        await people("mo", role="moderator"),
        await people("ann"),
        await people("bob"),
        await people("cy"),
    )
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    jolene, _ = await _book(mo, adb, "Jolene")
    salt, _ = await _book(mo, adb, "Salt")
    await _on(ann, plenty, edition_id=plenty_ed)
    await _on(ann, jolene, state="ordered")
    await _on(ann, salt)
    first = await _first(ann)
    loft = await _shelf_named(ann, "Loft")
    # Salt has a copy in the loft already.
    await _on(ann, salt, loft, state="want")

    moved = await ann.post(
        f"/api/shelf/shelves/{first}/move", json={"sources": [plenty, jolene, salt], "to": loft}
    )
    assert moved.json() == {"moved": 2, "already": 1}
    # Each as it was; Salt's copy on the loft is left as it was, and it's
    # off the shelf it was moved from.
    assert sorted(await _mine(ann)) == [
        ("Loft", "Jolene", "ordered"),
        ("Loft", "Plenty", "have"),
        ("Loft", "Salt", "want"),
    ]
    [shelf] = [s for s in (await ann.get("/api/shelf")).json()["shelves"] if s["id"] == loft]
    assert {b["title"]: b["edition_id"] for b in shelf["books"]}["Plenty"] == plenty_ed

    # Onto a shelf shared with her to change, and back (*Ray, 2026-12-08*:
    # #246 had her own shelves only), each as it was.
    group = await _group_of(bob, (ann, "edit"), (cy, "view"))
    bobs = await _shelf_named(bob, "Bob's")
    await bob.put(f"/api/shelf/shelves/{bobs}/groups", json={"groups": [group]})
    away = await ann.post(f"/api/shelf/shelves/{loft}/move", json={"sources": [plenty], "to": bobs})
    assert away.json() == {"moved": 1, "already": 0}
    assert ("Bob's", "Plenty", "have") in await _mine(bob)
    assert ("Loft", "Plenty", "have") not in await _mine(ann)
    [theirs] = [s for s in (await bob.get("/api/shelf")).json()["shelves"] if s["id"] == bobs]
    assert [b["edition_id"] for b in theirs["books"]] == [plenty_ed]
    back = await ann.post(f"/api/shelf/shelves/{bobs}/move", json={"sources": [plenty], "to": loft})
    assert back.json() == {"moved": 1, "already": 0}
    # Not by someone who only sees it, nor onto a shelf they only see.
    assert (
        await cy.post(f"/api/shelf/shelves/{bobs}/move", json={"sources": [salt], "to": loft})
    ).status_code == 403
    cys = await _shelf_named(cy, "Cy's")
    assert (
        await cy.post(f"/api/shelf/shelves/{cys}/move", json={"sources": [salt], "to": bobs})
    ).status_code == 403
    # Nor by someone who can't see either.
    assert (
        await cy.post(f"/api/shelf/shelves/{loft}/move", json={"sources": [plenty], "to": first})
    ).status_code == 404


async def test_onto_anothers_shelf_counts_toward_their_limit(people, adb, monkeypatch) -> None:
    from openlarder.routers import shelf as shelf_router
    from test_larder import _group_of

    mo, ann, bob = await people("mo", role="moderator"), await people("ann"), await people("bob")
    plenty, _ = await _book(mo, adb, "Plenty")
    jolene, _ = await _book(mo, adb, "Jolene")
    salt, _ = await _book(mo, adb, "Salt")
    for book in (plenty, jolene, salt):
        await _on(ann, book)
    first = await _first(ann)
    group = await _group_of(bob, (ann, "edit"))
    bobs = await _shelf_named(bob, "Bob's")
    await bob.put(f"/api/shelf/shelves/{bobs}/groups", json={"groups": [group]})
    await _on(bob, plenty, bobs)
    # Bob has room for one more. Plenty is there already, so of the three
    # two would arrive: too many. Of Plenty and Jolene, one: it fits.
    monkeypatch.setattr(shelf_router, "MAX_BOOKS", 2)
    full = await ann.post(
        f"/api/shelf/shelves/{first}/move", json={"sources": [plenty, jolene, salt], "to": bobs}
    )
    assert full.status_code == 409 and "owner" in full.json()["detail"]
    fits = await ann.post(
        f"/api/shelf/shelves/{first}/move", json={"sources": [plenty, jolene], "to": bobs}
    )
    assert fits.json() == {"moved": 1, "already": 1}


async def test_your_shelves_are_put_in_your_order(people, adb) -> None:
    """Ray, 2026-12-08: "Shelf order"; newest last until now."""
    from test_larder import _group_of

    ann, bob = await people("ann"), await people("bob")
    kitchen = await _shelf_named(ann, "Kitchen")
    loft = await _shelf_named(ann, "Loft")
    den = await _shelf_named(ann, "Den")
    group = await _group_of(bob, (ann, "edit"))
    bobs = await _shelf_named(bob, "Bob's")
    await bob.put(f"/api/shelf/shelves/{bobs}/groups", json={"groups": [group]})

    put = await ann.put("/api/shelf/shelves", json={"shelves": [den, kitchen, loft]})
    assert put.status_code == 200, put.text
    assert [s["name"] for s in put.json()["shelves"]] == ["Den", "Kitchen", "Loft", "Bob's"]
    assert [s["name"] for s in (await ann.get("/api/shelf")).json()["shelves"]] == [
        "Den",
        "Kitchen",
        "Loft",
        "Bob's",
    ]
    # Every one of hers, once each, and nobody else's.
    for wrong in ([den, kitchen], [den, kitchen, loft, loft], [den, kitchen, loft, bobs]):
        r = await ann.put("/api/shelf/shelves", json={"shelves": wrong})
        assert r.status_code == 422, wrong
    # Bob's order is his: hers didn't move his.
    assert [s["name"] for s in (await bob.get("/api/shelf")).json()["shelves"]] == ["Bob's"]


async def test_a_merge_takes_shelves_with_it(people, adb) -> None:
    mo, ad = await people("mo", role="moderator"), await people("ad", role="admin")
    ann, bo = await people("ann"), await people("bo")
    kept, _ = await _book(mo, adb, "Plenty")
    gone, gone_ed = await _book(mo, adb, "Plenty (paperback)")
    await _on(ann, gone, edition_id=gone_ed)
    # Bo has both: one is kept, with the edition said for the other.
    await _on(bo, kept)
    await _on(bo, gone, edition_id=gone_ed)
    # And a copy on another shelf of his, which stays a copy there.
    loft = await _shelf_named(bo, "Loft")
    await _on(bo, gone, loft, state="want")

    assert (await mo.post(f"/api/sources/{gone}/merge", json={"into": kept})).status_code == 200
    for who in (ann, bo):
        [mine] = [
            s for s in (await who.get("/api/shelf")).json()["shelves"] if s["name"] == "My shelf"
        ]
        assert [(b["id"], b["edition_id"]) for b in mine["books"]] == [(kept, gone_ed)]
    assert ("Loft", "Plenty", "want") in await _mine(bo)

    [merge] = (await ad.get("/api/merges")).json()
    assert (await ad.post(f"/api/merges/{merge['id']}/unmerge")).status_code == 200
    # Their edition went back, and the shelves with it.
    [shelf] = (await ann.get("/api/shelf")).json()["shelves"]
    assert [b["id"] for b in shelf["books"]] == [gone]


async def test_deleting_the_account_empties_the_shelves(people, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    plenty, _ = await _book(mo, adb, "Plenty")
    await _on(ann, plenty)
    assert (await ann.post("/api/account/delete", json={"confirm": "ann"})).status_code == 204
    assert await adb.scalar(text("SELECT count(*) FROM shelf_books")) == 0
    assert await adb.scalar(text("SELECT count(*) FROM shelves")) == 0


async def _user_id(adb, name):
    return str(await adb.scalar(text("SELECT id FROM users WHERE display_name = :n"), {"n": name}))


async def test_a_shelf_is_shared_with_a_group(people, adb) -> None:
    """Ray, 2026-11-11: "shareable exactly the same way" as a larder list;
    2026-12-06, each shelf on its own."""
    from test_larder import _group_of

    mo = await people("mo", role="moderator")
    ann, bob, cy, dee = (
        await people("ann"),
        await people("bob"),
        await people("cy"),
        await people("dee"),
    )
    group = await _group_of(ann, (bob, "view"), (cy, "edit"))
    plenty, plenty_ed = await _book(mo, adb, "Plenty")
    jolene, _ = await _book(mo, adb, "Jolene")
    await _recipe(mo, plenty, plenty_ed, "Green Shakshuka")
    await _on(ann, plenty, edition_id=plenty_ed)
    kitchen = await _first(ann)
    # A second shelf of hers, never shared.
    private = await _shelf_named(ann, "Bedside")
    await _on(ann, jolene, private)

    # Shared with nobody yet: nobody else sees it.
    assert (await bob.get("/api/shelf")).json()["shelves"] == []
    stranger = await _group_of(dee)
    share = f"/api/shelf/shelves/{kitchen}/groups"
    assert (await ann.put(share, json={"groups": [stranger]})).status_code == 404
    r = await ann.put(share, json={"groups": [group]})
    assert r.status_code == 200 and [g["id"] for g in r.json()["shared_with"]] == [group]
    # Only hers to share.
    assert (await cy.put(share, json={"groups": [group]})).status_code == 403

    [seen] = (await bob.get("/api/shelf")).json()["shelves"]
    assert (seen["name"], seen["mine"], seen["owner_name"], seen["editable"]) == (
        "My shelf",
        False,
        "ann",
        False,
    )
    assert [b["title"] for b in seen["books"]] == ["Plenty"]
    assert (await dee.get("/api/shelf")).json()["shelves"] == []
    [other] = (await bob.get(f"/api/shelf/{plenty}")).json()["shelves"]
    assert (other["owner_name"], other["state"], other["edition_id"]) == ("ann", "have", plenty_ed)
    # Her other shelf isn't: not even that Jolene is on it.
    assert [s["state"] for s in (await bob.get(f"/api/shelf/{jolene}")).json()["shelves"]] == [None]
    # It counts in a search.
    found = (await bob.get("/api/search", params={"q": "shakshuka", "shelf": True})).json()
    assert found["shelf_books"] == 1 and found["total"] == 1

    # A viewer can't change it; an editor can; a stranger can't see it's there.
    assert (await _on(bob, jolene, kitchen)).status_code == 403
    gone = f"/api/shelf/shelves/{kitchen}/books/{plenty}"
    assert (await bob.delete(gone)).status_code == 403
    assert (await _on(dee, jolene, kitchen)).status_code == 404
    assert (await _on(cy, jolene, kitchen)).status_code == 200
    assert (await cy.delete(gone)).status_code == 204
    assert sorted(await _mine(ann)) == [
        ("Bedside", "Jolene", "have"),
        ("My shelf", "Jolene", "have"),
    ]
    # Cy's own shelves are untouched: she has none.
    assert (await cy.get("/api/shelf")).json()["shelves"][0]["mine"] is False

    # Unshared, it's gone from theirs.
    await ann.put(share, json={"groups": []})
    assert (await bob.get("/api/shelf")).json()["shelves"] == []
    assert (await _on(cy, plenty, kitchen)).status_code == 404


async def test_leaving_a_group_stops_sharing_with_it(people, adb) -> None:
    from test_larder import _group_of, _list

    ann, bob = await people("ann"), await people("bob")
    bob_id = await _user_id(adb, "bob")
    group = await _group_of(ann, (bob, "edit"))
    pantry = await _list(bob, "Bob's pantry")
    await bob.put(f"/api/larder/lists/{pantry}/groups", json={"groups": [group]})
    shelf = await _shelf_named(bob, "Kitchen")
    await bob.put(f"/api/shelf/shelves/{shelf}/groups", json={"groups": [group]})
    assert len((await ann.get("/api/shelf")).json()["shelves"]) == 1
    assert len((await ann.get("/api/larder")).json()["lists"]) == 1

    assert (await bob.delete(f"/api/groups/{group}/members/{bob_id}")).status_code == 204
    assert (await ann.get("/api/shelf")).json()["shelves"] == []
    assert (await ann.get("/api/larder")).json()["lists"] == []
    assert await adb.scalar(text("SELECT count(*) FROM shelf_groups")) == 0
    assert await adb.scalar(text("SELECT count(*) FROM larder_list_groups")) == 0


def test_the_migration_makes_everyones_shelf_my_shelf(alembic_config, engine) -> None:
    """Migration 0089: each person's shelf becomes one called "My shelf",
    with what was on it and the groups it was shared with."""
    from alembic import command

    command.downgrade(alembic_config, "0088")
    try:
        with engine.begin() as c:
            ann = c.execute(
                text(
                    "INSERT INTO users (issuer, subject, display_name) VALUES ('m', 'a', 'mig-ann')"
                    " RETURNING id"
                )
            ).scalar_one()
            bo = c.execute(
                text(
                    "INSERT INTO users (issuer, subject, display_name) VALUES ('m', 'b', 'mig-bo')"
                    " RETURNING id"
                )
            ).scalar_one()
            book = c.execute(
                text("INSERT INTO sources (title) VALUES ('Mig Plenty') RETURNING id")
            ).scalar_one()
            group = c.execute(
                text("INSERT INTO groups (name) VALUES ('Mig house') RETURNING id")
            ).scalar_one()
            c.execute(
                text("INSERT INTO shelf_books (user_id, source_id, state) VALUES (:a, :b, 'want')"),
                {"a": ann, "b": book},
            )
            # Bo shares a shelf with nothing on it.
            c.execute(
                text("INSERT INTO shelf_groups (user_id, group_id) VALUES (:u, :g)"),
                {"u": bo, "g": group},
            )
        command.upgrade(alembic_config, "head")
        with engine.begin() as c:
            shelves = dict(
                c.execute(
                    text("SELECT owner_id, name FROM shelves WHERE owner_id IN (:a, :b)"),
                    {"a": ann, "b": bo},
                ).all()
            )
            on = c.execute(
                text(
                    "SELECT s.owner_id, b.state FROM shelf_books b JOIN shelves s"
                    " ON s.id = b.shelf_id WHERE b.source_id = :b"
                ),
                {"b": book},
            ).all()
            shared = c.execute(
                text(
                    "SELECT s.owner_id FROM shelf_groups g JOIN shelves s ON s.id = g.shelf_id"
                    " WHERE g.group_id = :g"
                ),
                {"g": group},
            ).all()
            c.execute(text("DELETE FROM groups WHERE id = :g"), {"g": group})
            c.execute(text("DELETE FROM sources WHERE id = :b"), {"b": book})
            c.execute(text("DELETE FROM users WHERE issuer = 'm'"))
        assert shelves == {ann: "My shelf", bo: "My shelf"}
        assert on == [(ann, "want")]
        assert shared == [(bo,)]
    finally:
        command.upgrade(alembic_config, "head")
