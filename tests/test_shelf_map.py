"""Your shelf on a map (routers/shelf.py, GET /api/shelf/map): the books you
have, by the countries of their cuisines. *Ray, 2026-12-06.*"""

import json
from pathlib import Path

from sqlalchemy import text

from openlarder.countries import COUNTRIES
from test_shelf import _book, _first, _on, _user_id

MAP = Path(__file__).resolve().parents[1] / "web" / "src" / "worldmap.json"


async def _tag(client, name: str) -> str:
    tags = (await client.get("/api/tags")).json()
    return next(t["id"] for t in tags if t["kind"] == "cuisine" and t["name"] == name)


async def test_your_books_by_their_cuisines_countries(people, client, adb) -> None:
    mo, ann, bob = await people("mo", role="moderator"), await people("ann"), await people("bob")
    italian, med = await _tag(client, "Italian"), await _tag(client, "Mediterranean")
    japanese = await _tag(client, "Japanese")
    plenty, _ = await _book(mo, adb, "Plenty")
    jolene, _ = await _book(mo, adb, "Jolene")
    salt, _ = await _book(mo, adb, "Salt Fat")
    wanted, _ = await _book(mo, adb, "Wanted")
    ordered, _ = await _book(mo, adb, "Ordered")
    plain, _ = await _book(mo, adb, "Plain")
    for book, tags in ((plenty, [med]), (jolene, [italian]), (salt, [italian, japanese])):
        assert (await mo.put(f"/api/sources/{book}/tags", json={"tags": tags})).status_code == 200
    for book in (wanted, ordered):
        await mo.put(f"/api/sources/{book}/tags", json={"tags": [japanese]})
    for book in (plenty, jolene, salt, plain):
        await _on(ann, book)
    await _on(ann, wanted, state="want")
    # On a shelf of its own: the map is of all her shelves.
    loft = (await ann.post("/api/shelf/shelves", json={"name": "Loft"})).json()["id"]
    await _on(ann, ordered, loft, state="ordered")

    found = (await ann.get("/api/shelf/map")).json()
    by = {c["code"]: c for c in found["countries"]}
    title = {b["id"]: b["title"] for b in found["books"]}
    # Italy has the three, A to Z: one by Italian twice over, one by
    # Mediterranean; a book of two cuisines is in both their countries.
    assert [title[i] for i in by["IT"]["books"]] == ["Jolene", "Plenty", "Salt Fat"]
    assert by["IT"]["name"] == "Italy"
    assert [title[i] for i in by["JP"]["books"]] == ["Salt Fat"]
    assert [title[i] for i in by["MT"]["books"]] == ["Plenty"]
    # Mediterranean's eleven, Italy's own and Japan.
    assert len(by) == 12
    # The most books first.
    assert found["countries"][0]["code"] == "IT"
    # The wanted and ordered books are on no country, and aren't counted.
    assert wanted not in title and ordered not in title and found["have"] == 4
    # The untagged one is counted off the map, and its card isn't sent.
    assert found["off_map"] == 1 and plain not in title

    # Nobody else's: Bob has nothing, and a shelf shared with him isn't his map.
    from test_larder import _group_of

    group = await _group_of(ann, (bob, "view"))
    await ann.put(f"/api/shelf/shelves/{await _first(ann)}/groups", json={"groups": [group]})
    assert (await bob.get("/api/shelf/map")).json() == {
        "countries": [],
        "books": [],
        "have": 0,
        "off_map": 0,
    }
    assert (await client.get("/api/shelf/map")).status_code == 401


async def test_a_book_you_cant_see_isnt_on_your_map(people, client, adb) -> None:
    """A family collection kept private, on the shelf of someone who can't
    see it: the map leaves it out, its country with it. Put there directly:
    the shelf's routes take only books, and a private one isn't one, so
    this is the map's own check, kept for the day that changes."""
    ann, bo = await people("ann"), await people("bo")
    box = (
        await bo.post("/api/sources/family", json={"title": "Bo's Box", "acknowledged": True})
    ).json()["id"]
    italian = await _tag(client, "Italian")
    await adb.execute(
        text("INSERT INTO source_tags (source_id, tag_id) VALUES (:s, :t)"),
        {"s": box, "t": italian},
    )
    for who in ("ann", "bo"):
        shelf = await adb.scalar(
            text("INSERT INTO shelves (owner_id, name) VALUES (:u, 'Kitchen') RETURNING id"),
            {"u": await _user_id(adb, who)},
        )
        await adb.execute(
            text("INSERT INTO shelf_books (shelf_id, source_id) VALUES (:h, :s)"),
            {"h": shelf, "s": box},
        )
    await adb.commit()
    assert (await ann.get("/api/shelf/map")).json()["countries"] == []
    # Bo, whose it is, sees it there.
    [italy] = (await bo.get("/api/shelf/map")).json()["countries"]
    assert italy["code"] == "IT" and italy["books"] == [box]


def test_the_map_draws_every_country_a_cuisine_can_name() -> None:
    """scripts/world_map.py and scripts/countries.py read the same release:
    each country has an outline, and nothing else is drawn as one."""
    drawn = json.loads(MAP.read_text(encoding="utf-8"))
    assert {c["code"] for c in drawn["countries"]} == COUNTRIES.keys()
    assert all(c["d"].startswith("M") and c["d"].endswith("Z") for c in drawn["countries"])
    # The disputed places Ray's "most neutral" draws as nobody's.
    places = {p["name"] for p in drawn["disputed"]}
    assert {"Crimea", "Jammu and Kashmir", "W. Sahara", "Golan Heights", "Kuril Is."} <= places
    assert len(places) == 28
    # The smallest have a dot to be seen and tapped by.
    dots = {c["code"] for c in drawn["countries"] if "dot" in c}
    assert {"SG", "MT", "BH"} <= dots and not {"IT", "US", "RU"} & dots
