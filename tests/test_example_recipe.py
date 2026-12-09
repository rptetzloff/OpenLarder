"""The home page's example recipe (routers/recipes.py, the redesign's
section 3.1): one well-indexed recipe a day, chosen from what someone signed
out sees, whoever asks."""

import pytest

from openlarder.routers import recipes as recipes_router

LINES = ["Egg", "Flour", "Butter", "Sugar", "Milk", "Salt"]


@pytest.fixture(autouse=True)
def _no_example_kept(monkeypatch):
    monkeypatch.setattr(recipes_router, "_example", None)


async def _book(c, title: str) -> str:
    made = await c.post("/api/sources/manual", json={"title": title, "authors": ["Ann Author"]})
    assert made.status_code == 200, made.text
    return made.json()["id"]


async def _recipe(c, source: str, title: str, page: str | None = "12", **more) -> str:
    editions = (await c.get(f"/api/sources/{source}")).json()["editions"]
    assert editions, "a manual book has an edition to put a page on"
    body = {
        "title": title,
        "ingredients": LINES,
        "nothing_special": True,
        "editions": [{"edition_id": editions[0]["id"], "page": page}],
        **more,
    }
    made = await c.post(f"/api/sources/{source}/recipes", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _example(c) -> dict | None:
    response = await c.get("/api/recipes/example")
    assert response.status_code == 200, response.text
    return response.json()


async def test_none_until_a_recipe_is_indexed_well(people, client) -> None:
    mo = await people("mo", role="moderator")
    book = await _book(mo, "Plain Cakes")
    # Each short of one thing: a line, its page, its equipment.
    await _recipe(mo, book, "Short", ingredients=LINES[:-1])
    await _recipe(mo, book, "Pageless", page=None)
    await _recipe(mo, book, "Unchecked", nothing_special=False)
    assert await _example(client) is None

    well = await _recipe(mo, book, "Victoria Sponge")
    shown = await _example(client)
    assert shown and shown["id"] == well and len(shown["ingredients"]) == len(LINES)


async def test_listed_needs_count_as_recorded(people, client) -> None:
    mo = await people("mo", role="moderator")
    book = await _book(mo, "Frozen Things")
    needing = await _recipe(
        mo, book, "Vanilla Ice Cream", nothing_special=False, equipment=["ice cream maker"]
    )
    assert (await _example(client) or {}).get("id") == needing


async def test_a_waiting_recipe_is_never_the_example(people, client, adb) -> None:
    con = await people("con", role="contributor")
    mo = await people("mo", role="moderator")
    book = await _book(con, "Hidden Larder")
    await _recipe(con, book, "Secret Stew")
    # Not to someone signed out, and not to those who could see it waiting:
    # the same recipe for everyone.
    for c in (client, con, mo):
        assert await _example(c) is None
    # Nor chosen and then hidden, which would leave the home page without
    # one while a public recipe would do.
    assert await recipes_router._choose_example(adb) is None
