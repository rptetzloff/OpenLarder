"""What a source's page says of its recipes beyond where they are (the
redesign's section 3.4): what they need, counted, once half of them have
theirs recorded; and each one's rating and its place among the rated, for
the page's "Top rated" order."""

import pytest

from openlarder.routers.sources import equipment_known

LINES = ["Egg", "Flour"]


@pytest.mark.parametrize(
    ("recipes", "recorded", "known"),
    [(0, 0, False), (1, 0, False), (1, 1, True), (4, 1, False), (4, 2, True), (5, 2, False)],
)
def test_equipment_is_said_from_half_the_recipes(recipes, recorded, known) -> None:
    assert equipment_known(recipes, recorded) is known


async def _book(c, title: str) -> str:
    made = await c.post("/api/sources/manual", json={"title": title, "authors": ["Ann Author"]})
    assert made.status_code == 200, made.text
    return made.json()["id"]


async def _recipe(c, source: str, title: str, **needs) -> str:
    editions = (await c.get(f"/api/sources/{source}")).json()["editions"]
    body = {
        "title": title,
        "ingredients": LINES,
        "editions": [{"edition_id": editions[0]["id"], "page": "9"}],
        **needs,
    }
    made = await c.post(f"/api/sources/{source}/recipes", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _asks(c, source: str):
    asks = (await c.get(f"/api/sources/{source}")).json()["asks_for"]
    if asks is None:
        return None
    return asks["nothing_special"], [(e["name"], e["recipes"]) for e in asks["equipment"]]


async def test_a_book_says_what_its_recipes_need_once_half_are_recorded(people, client) -> None:
    mo = await people("mo", role="moderator")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", equipment=["stand mixer or hand mixer", "bundt pan"])
    await _recipe(mo, book, "Loaf")
    await _recipe(mo, book, "Roll")
    # One of three recorded: nothing is said, not "1 recipe needs a mixer".
    assert await _asks(client, book) is None
    await _recipe(mo, book, "Trifle", nothing_special=True)
    # Two of four. An alternative counts as a first choice does.
    assert await _asks(client, book) == (
        1,
        [("Bundt pan", 1), ("Hand mixer", 1), ("Stand mixer", 1)],
    )
    await _recipe(mo, book, "Torte", equipment=["stand mixer"])
    await _recipe(mo, book, "Tart", nothing_special=True)
    # Most asked for first, then by name.
    assert await _asks(client, book) == (
        2,
        [("Stand mixer", 2), ("Bundt pan", 1), ("Hand mixer", 1)],
    )


async def test_a_waiting_recipes_needs_are_not_counted(people, client) -> None:
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", equipment=["stand mixer"])
    await _recipe(con, book, "Secret Stew", equipment=["moonbeam press"])
    for c in (client, await people("plain")):
        assert await _asks(c, book) == (0, [("Stand mixer", 1)])
    # Its maker and a moderator see it, as they see the recipe.
    for c in (con, mo):
        assert await _asks(c, book) == (0, [("Moonbeam press", 1), ("Stand mixer", 1)])


async def test_each_recipe_says_its_rating_and_its_place_among_the_rated(people, client) -> None:
    mo = await people("mo", role="moderator")
    ann, bo = await people("ann"), await people("bo")
    book = await _book(mo, "Plain Cakes")
    ids = {t: await _recipe(mo, book, t) for t in ("Sponge", "Loaf", "Roll")}
    # One person's five comes after two people's four and five
    # (routers/ratings.py: the weighed average).
    await ann.put(f"/api/recipes/{ids['Loaf']}/rating", json={"spoons": 5})
    await ann.put(f"/api/recipes/{ids['Sponge']}/rating", json={"spoons": 4})
    await bo.put(f"/api/recipes/{ids['Sponge']}/rating", json={"spoons": 5})
    recipes = {r["title"]: r for r in (await client.get(f"/api/sources/{book}")).json()["recipes"]}
    assert [
        (t, r["spoons"], r["ratings"], r["rated_place"]) for t, r in sorted(recipes.items())
    ] == [
        ("Loaf", 5.0, 1, 2),
        ("Roll", None, 0, None),
        ("Sponge", 4.5, 2, 1),
    ]
