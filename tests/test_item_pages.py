"""An ingredient's page and a piece of equipment's (routers/ingredients.py,
routers/equipment.py; the redesign's section 3.5): their recipes ordered
and narrowed, how many sources those are in, and what is most often in a
recipe with them. Of the recipes the viewer sees, each of them."""

import pytest
from sqlalchemy import text

from openlarder.routers import ingredients as ingredient_routes


@pytest.fixture
async def mo(people):
    return await people("mo", role="moderator")


async def _book(c, title: str, by: str = "Ann Author") -> str:
    made = await c.post("/api/sources/manual", json={"title": title, "authors": [by]})
    assert made.status_code == 200, made.text
    return made.json()["id"]


async def _recipe(c, source: str, title: str, lines, equipment=None) -> str:
    editions = (await c.get(f"/api/sources/{source}")).json()["editions"]
    body = {
        "title": title,
        "ingredients": list(lines),
        "editions": [{"edition_id": editions[0]["id"], "page": "1"}],
    }
    if equipment is not None:
        body["equipment"] = list(equipment)
    made = await c.post(f"/api/sources/{source}/recipes", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _ingredient(adb, name: str) -> str:
    found = await adb.scalar(text("SELECT id FROM ingredients WHERE name = :n"), {"n": name})
    assert found is not None, name
    return str(found)


async def _thing(adb, name: str) -> str:
    found = await adb.scalar(text("SELECT id FROM equipment WHERE name = :n"), {"n": name})
    assert found is not None, name
    return str(found)


async def _page(c, kind: str, item: str, **params) -> dict:
    response = await c.get(f"/api/{kind}/{item}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _titles(page: dict) -> list[str]:
    return [r["title"] for r in page["recipes"]]


def _with(page: dict) -> list[tuple[str, int]]:
    return [(w["name"], w["recipes"]) for w in page["most_with"]]


async def _under(c, child: str, parent: str) -> None:
    put = await c.put(f"/api/ingredients/{child}/parent", json={"parent": parent})
    assert put.status_code == 200, put.text


# An ingredient's recipes


@pytest.fixture
async def quince(mo, adb) -> str:
    """Quince in four recipes of two books, the last of them rated."""
    cakes, days = await _book(mo, "Plain Cakes"), await _book(mo, "Autumn Days")
    await _recipe(mo, cakes, "Quince Sponge", ["Quince", "Egg"])
    await _recipe(mo, cakes, "Almond Tart", ["Quince", "Almond"])
    await _recipe(mo, days, "Baked Quince", ["Quince"])
    stew = await _recipe(mo, days, "Winter Stew", ["Quince", "Egg"])
    assert (await mo.put(f"/api/recipes/{stew}/rating", json={"spoons": 4})).status_code == 200
    return await _ingredient(adb, "Quince")


async def test_an_ingredients_recipes_are_ordered_three_ways(client, quince) -> None:
    by_book = ["Baked Quince", "Winter Stew", "Almond Tart", "Quince Sponge"]
    assert _titles(await _page(client, "ingredients", quince, order="book")) == by_book
    # The rated one, and then the rest as they were.
    rated = ["Winter Stew", "Baked Quince", "Almond Tart", "Quince Sponge"]
    assert _titles(await _page(client, "ingredients", quince, order="rated")) == rated
    assert _titles(await _page(client, "ingredients", quince)) == rated
    a_to_z = ["Almond Tart", "Baked Quince", "Quince Sponge", "Winter Stew"]
    assert _titles(await _page(client, "ingredients", quince, order="title")) == a_to_z


async def test_an_ingredients_recipes_are_narrowed_by_their_titles(client, quince) -> None:
    found = await _page(client, "ingredients", quince, q=" QUINCE ", order="title")
    assert _titles(found) == ["Baked Quince", "Quince Sponge"]
    # How many the list holds now, and how many use it whatever is typed.
    assert (found["listed_total"], found["total"], found["family_total"]) == (2, 4, 4)
    for typed in ("%", "_", "qu.nce", "\\"):
        assert _titles(await _page(client, "ingredients", quince, q=typed)) == [], typed


async def test_an_ingredients_recipes_come_so_many_at_a_time(client, quince) -> None:
    first = await _page(client, "ingredients", quince, order="title", limit=3)
    assert _titles(first) == ["Almond Tart", "Baked Quince", "Quince Sponge"]
    assert first["listed_total"] == 4
    rest = await _page(client, "ingredients", quince, order="title", limit=3, offset=3)
    assert _titles(rest) == ["Winter Stew"]
    over = await client.get(f"/api/ingredients/{quince}", params={"limit": 101})
    assert over.status_code == 422


async def test_an_ingredient_says_how_many_sources_its_recipes_are_in(
    people, client, quince
) -> None:
    ann = await people("ann")
    made = await ann.post("/api/sources/family", json={"title": "Nana's Box", "acknowledged": True})
    assert made.status_code == 200, made.text
    box = made.json()["id"]
    stew = await ann.post(
        f"/api/sources/{box}/recipes", json={"title": "Nana's Jelly", "ingredients": ["Quince"]}
    )
    assert stew.status_code == 201, stew.text
    # A family's collection is a source, not a book, and only its owner's.
    for c in (client, await people("bob"), await people("ada", admin=True)):
        page = await _page(c, "ingredients", quince)
        assert (page["sources"], page["books"], page["family_total"]) == (2, 2, 4)
    mine = await _page(ann, "ingredients", quince)
    assert (mine["sources"], mine["books"], mine["family_total"]) == (3, 2, 5)


# Most often with


async def test_an_ingredient_names_what_is_most_often_with_it(mo, client, adb) -> None:
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", ["Quince", "Butter", "Egg"])
    await _recipe(mo, book, "Tart", ["Quince", "Unsalted Butter", "Egg"])
    await _recipe(mo, book, "Jelly", ["Quince", "Butter"])
    # Never with quince, however often it's used.
    await _recipe(mo, book, "Toast", ["Bread", "Butter", "Egg"])
    await _recipe(mo, book, "Rolls", ["Bread", "Egg"])
    ids = {n: await _ingredient(adb, n) for n in ("Quince", "Butter", "Unsalted Butter", "Egg")}
    await _under(mo, ids["Unsalted Butter"], ids["Butter"])
    page = await _page(client, "ingredients", ids["Quince"])
    # Butter with what counts as it; and the more often, the earlier.
    assert _with(page) == [("Butter", 3), ("Egg", 2), ("Unsalted Butter", 1)]
    # Each count is how many a search with the two says use both.
    for found in page["most_with"]:
        both = await client.get("/api/search", params={"ingredient": [ids["Quince"], found["id"]]})
        using = [r["title"] for r in both.json()["recipes"] if len(r["uses"]) == 2]
        assert len(using) == found["recipes"], (found["name"], using)


async def test_most_often_with_leaves_out_its_own_family_and_what_it_counts_as(
    mo, client, adb
) -> None:
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", ["Quince", "Egg"])
    await _recipe(mo, book, "Tart", ["Baked Quince", "Quince", "Egg"])
    quince, baked = await _ingredient(adb, "Quince"), await _ingredient(adb, "Baked Quince")
    # A fruit no recipe names: quince counts as it, so each of quince's
    # recipes would have it.
    await adb.execute(
        text("INSERT INTO ingredients (name, match_key) VALUES ('Pome Fruit', 'pome fruit')")
    )
    fruit = await _ingredient(adb, "Pome Fruit")
    await _under(mo, baked, quince)
    await _under(mo, quince, fruit)
    assert _with(await _page(client, "ingredients", quince)) == [("Egg", 2)]
    # From under it, quince is what it counts as; the fruit above that too.
    assert _with(await _page(client, "ingredients", baked)) == [("Egg", 1)]
    # And from over it, both are its own.
    assert _with(await _page(client, "ingredients", fruit)) == [("Egg", 2)]


async def test_an_alternative_on_its_line_is_not_with_it(mo, client, adb) -> None:
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", ["Quince or Pear", "Egg"])
    # Here the pear is an ingredient of its own, beside the quince.
    await _recipe(mo, book, "Tart", ["Quince", "Pear", "Egg"])
    page = await _page(client, "ingredients", await _ingredient(adb, "Quince"))
    assert _with(page) == [("Egg", 2), ("Pear", 1)]


async def test_most_often_with_names_five(mo, client, adb) -> None:
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", ["Quince", "Egg", "Flour", "Sugar", "Milk", "Salt", "Oats"])
    page = await _page(client, "ingredients", await _ingredient(adb, "Quince"))
    assert ingredient_routes.MOST_WITH == 5
    # Alike in how often: A to Z.
    assert _with(page) == [("Egg", 1), ("Flour", 1), ("Milk", 1), ("Oats", 1), ("Salt", 1)]


async def test_most_often_with_counts_only_the_recipes_the_viewer_sees(
    people, mo, client, adb
) -> None:
    con = await people("con", role="contributor")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", ["Quince", "Egg"])
    # Waiting to be looked at: its maker's and a moderator's.
    await _recipe(con, book, "Hidden Stew", ["Quince", "Egg", "Moonsalt"])
    ann = await people("ann")
    made = await ann.post("/api/sources/family", json={"title": "Nana's Box", "acknowledged": True})
    box = made.json()["id"]
    jelly = await ann.post(
        f"/api/sources/{box}/recipes",
        json={"title": "Nana's Jelly", "ingredients": ["Quince", "Egg", "Starpepper"]},
    )
    assert jelly.status_code == 201, jelly.text
    quince = await _ingredient(adb, "Quince")
    for c in (client, await people("bob")):
        assert _with(await _page(c, "ingredients", quince)) == [("Egg", 1)]
    for c in (con, mo, await people("ada", admin=True)):
        # Not the family's, moderators and admins included.
        assert _with(await _page(c, "ingredients", quince)) == [("Egg", 2), ("Moonsalt", 1)]
    assert _with(await _page(ann, "ingredients", quince)) == [("Egg", 2), ("Starpepper", 1)]


# A piece of equipment's page, which mirrors an ingredient's


@pytest.fixture
async def kit(mo, adb) -> dict[str, str]:
    cakes, days = await _book(mo, "Plain Cakes"), await _book(mo, "Autumn Days")
    await _recipe(mo, cakes, "Kit Sponge", ["Egg"], ["stand mixer", "9-inch springform pan"])
    await _recipe(mo, cakes, "Almond Tart", ["Egg"], ["hand mixer", "food processor"])
    await _recipe(mo, days, "Kit Mousse", ["Egg"], ["stand mixer", "food processor"])
    stew = await _recipe(mo, days, "Winter Whip", ["Egg"], ["stand mixer"])
    # Never needed with a mixer.
    await _recipe(mo, days, "Stir-fry", ["Egg"], ["wok", "food processor"])
    assert (await mo.put(f"/api/recipes/{stew}/rating", json={"spoons": 4})).status_code == 200
    names = ("Mixer", "Stand mixer", "Hand mixer", "Food processor", "Springform pan", "Wok")
    return {name: await _thing(adb, name) for name in names}


async def test_equipments_recipes_are_ordered_and_narrowed_as_an_ingredients(client, kit) -> None:
    stand = kit["Stand mixer"]
    rated = ["Winter Whip", "Kit Mousse", "Kit Sponge"]
    assert _titles(await _page(client, "equipment", stand)) == rated
    a_to_z = ["Kit Mousse", "Kit Sponge", "Winter Whip"]
    assert _titles(await _page(client, "equipment", stand, order="title")) == a_to_z
    by_book = ["Kit Mousse", "Winter Whip", "Kit Sponge"]
    assert _titles(await _page(client, "equipment", stand, order="book")) == by_book
    found = await _page(client, "equipment", stand, q="kit", order="title", limit=1)
    assert _titles(found) == ["Kit Mousse"]
    assert (found["listed_total"], found["total"]) == (2, 3)
    assert _titles(await _page(client, "equipment", stand, q="%")) == []


async def test_equipment_says_its_sources_and_what_is_most_often_needed_with_it(
    client, kit
) -> None:
    mixer = await _page(client, "equipment", kit["Mixer"], under=True)
    assert (mixer["family_total"], mixer["sources"], mixer["books"]) == (4, 2, 2)
    # Not the stand mixer or the hand mixer, which count as it.
    assert _with(mixer) == [("Food processor", 2), ("Springform pan", 1)]
    for found in mixer["most_with"]:
        both = await client.get("/api/search", params={"needs": [kit["Mixer"], found["id"]]})
        assert both.json()["total"] == found["recipes"], found["name"]
    # Nor, from the stand mixer's, the mixer it counts as.
    stand = await _page(client, "equipment", kit["Stand mixer"])
    assert _with(stand) == [("Food processor", 1), ("Springform pan", 1)]
    assert (stand["sources"], stand["books"]) == (2, 2)


async def test_what_stands_in_for_it_is_not_needed_with_it(mo, client, kit) -> None:
    book = await _book(mo, "More Cakes")
    await _recipe(mo, book, "Either Whip", ["Egg"], ["stand mixer or hand mixer", "wok"])
    stand = await _page(client, "equipment", kit["Stand mixer"])
    assert _with(stand) == [("Food processor", 1), ("Springform pan", 1), ("Wok", 1)]
    # Needed beside it, the hand mixer is with it; the mixer both count as
    # still isn't, which every recipe needing a stand mixer needs.
    await _recipe(mo, book, "Two Mixers", ["Egg"], ["stand mixer", "hand mixer"])
    stand = await _page(client, "equipment", kit["Stand mixer"])
    assert _with(stand) == [
        ("Food processor", 1),
        ("Hand mixer", 1),
        ("Springform pan", 1),
        ("Wok", 1),
    ]


async def test_what_is_needed_with_it_counts_only_the_recipes_the_viewer_sees(
    people, mo, client, kit
) -> None:
    con = await people("con", role="contributor")
    book = await _book(mo, "More Cakes")
    await _recipe(con, book, "Hidden Whip", ["Egg"], ["stand mixer", "wok"])
    ann = await people("ann")
    made = await ann.post("/api/sources/family", json={"title": "Nana's Box", "acknowledged": True})
    whip = await ann.post(
        f"/api/sources/{made.json()['id']}/recipes",
        json={"title": "Nana's", "ingredients": ["eggs"], "equipment": ["stand mixer", "wok"]},
    )
    assert whip.status_code == 201, whip.text
    seen = [("Food processor", 1), ("Springform pan", 1)]
    for c in (client, await people("bob")):
        page = await _page(c, "equipment", kit["Stand mixer"])
        assert (_with(page), page["sources"]) == (seen, 2)
    for c in (con, mo, await people("ada", admin=True), ann):
        page = await _page(c, "equipment", kit["Stand mixer"])
        assert (_with(page), page["sources"]) == ([*seen, ("Wok", 1)], 3)


# An author's page (routers/authors.py; the redesign's section 3.6)


async def _ann(c, book: str) -> str:
    credits = (await c.get(f"/api/sources/{book}")).json()["credits"]
    return next(credit["author_id"] for credit in credits if credit["credited_as"] == "Ann Author")


async def test_an_author_says_how_many_recipes_and_what_they_cook_most_with(
    people, mo, client
) -> None:
    con = await people("con", role="contributor")
    cakes, days = await _book(mo, "Plain Cakes"), await _book(mo, "Autumn Days")
    await _recipe(mo, cakes, "Sponge", ["Quince", "Butter", "Egg"])
    await _recipe(mo, cakes, "Tart", ["Quince or Pear", "Egg"])
    await _recipe(mo, days, "Jelly", ["Quince", "Sugar"])
    # Waiting to be looked at: its maker's and a moderator's.
    await _recipe(con, days, "Hidden Stew", ["Moonsalt", "Egg", "Butter"])
    # Somebody else's: no part of this author's.
    await _recipe(mo, await _book(mo, "Other Bakes", by="Bea Baker"), "Loaf", ["Saffron", "Egg"])
    ann = await _ann(client, cakes)
    for c in (client, await people("plain")):
        page = await _page(c, "authors", ann)
        assert page["recipes"] == 3
        # The most used first, an alternative as much as a first choice;
        # alike in how often, A to Z.
        assert [(w["name"], w["recipes"]) for w in page["cooks_with"]] == [
            ("Quince", 3),
            ("Egg", 2),
            ("Butter", 1),
            ("Pear", 1),
            ("Sugar", 1),
        ]
    for c in (con, mo):
        page = await _page(c, "authors", ann)
        assert page["recipes"] == 4
        assert [(w["name"], w["recipes"]) for w in page["cooks_with"]] == [
            ("Egg", 3),
            ("Quince", 3),
            ("Butter", 2),
            ("Moonsalt", 1),
            ("Pear", 1),
            ("Sugar", 1),
        ]


async def test_an_author_names_six_ingredients(mo, client) -> None:
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", ["Egg", "Flour", "Sugar", "Milk", "Salt", "Oats", "Rye"])
    page = await _page(client, "authors", await _ann(client, book))
    assert [w["name"] for w in page["cooks_with"]] == [
        "Egg",
        "Flour",
        "Milk",
        "Oats",
        "Rye",
        "Salt",
    ]


async def test_an_author_says_what_their_recipes_ask_for_once_half_are_recorded(
    people, mo, client
) -> None:
    con = await people("con", role="contributor")
    cakes, days = await _book(mo, "Plain Cakes"), await _book(mo, "Autumn Days")
    await _recipe(mo, cakes, "Sponge", ["Egg"], ["stand mixer"])
    await _recipe(mo, cakes, "Tart", ["Egg"])
    await _recipe(mo, days, "Jelly", ["Egg"])
    ann = await _ann(client, cakes)
    # One of three has its equipment recorded: nothing is said.
    assert (await _page(client, "authors", ann))["asks_for"] is None
    await _recipe(mo, days, "Whip", ["Egg"], ["stand mixer", "wok"])
    # Somebody else's, and one waiting to be looked at: its maker's and a
    # moderator's.
    await _recipe(mo, await _book(mo, "Other Bakes", by="Bea Baker"), "Stir", ["Egg"], ["wok"])
    await _recipe(con, days, "Hidden Whisk", ["Egg"], ["stand mixer"])
    for c, mixers in ((client, 2), (con, 3), (mo, 3)):
        asks = (await _page(c, "authors", ann))["asks_for"]
        # Over both books.
        assert asks["nothing_special"] == 0
        assert [(e["name"], e["recipes"]) for e in asks["equipment"]] == [
            ("Stand mixer", mixers),
            ("Wok", 1),
        ]
