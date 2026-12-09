"""More from this book (routers/recipes.py, the redesign's section 3.2): a
few of a recipe's source's other recipes, the nearest first, of those the
viewer sees."""

import uuid

from openlarder.routers.recipes import nearest

LINES = ["Egg", "Flour"]


def _listed(*pages: str | None) -> list[tuple[uuid.UUID, str, str | None]]:
    return [(uuid.uuid4(), f"Recipe {n}", page) for n, page in enumerate(pages)]


def _pages(found) -> list[str | None]:
    return [page for _, _, page in found]


def test_the_nearest_pages_come_first() -> None:
    listed = _listed("12", "24", "31", "40", "52", "90")
    # From page 24: 7 pages off, 12, 16, 28; page 90 is the one left out.
    assert _pages(nearest(listed[1][0], listed, 4)) == ["31", "12", "40", "52"]


def test_pages_are_numbers_not_text() -> None:
    """As text, "9" is further from "10" than "100" is."""
    listed = _listed("9", "10", "100", "112-13")
    assert _pages(nearest(listed[1][0], listed, 2)) == ["9", "100"]
    # A span is where it starts.
    assert _pages(nearest(listed[2][0], listed, 1)) == ["112-13"]


def test_a_recipe_without_a_numbered_page_comes_after_those_with_one() -> None:
    listed = _listed("5", None, "xii", "6", "40")
    assert _pages(nearest(listed[0][0], listed, 4)) == ["6", "40", None, "xii"]
    # And one with no page has its neighbors in the source's order.
    assert len(nearest(listed[1][0], listed, 4)) == 4


def test_a_recipe_alone_has_none() -> None:
    listed = _listed("5")
    assert nearest(listed[0][0], listed, 4) == []
    assert nearest(uuid.uuid4(), listed, 4) == []


async def _book(c, title: str) -> str:
    made = await c.post("/api/sources/manual", json={"title": title, "authors": ["Ann Author"]})
    assert made.status_code == 200, made.text
    return made.json()["id"]


async def _recipe(c, source: str, title: str, page: str) -> str:
    editions = (await c.get(f"/api/sources/{source}")).json()["editions"]
    body = {
        "title": title,
        "ingredients": LINES,
        "editions": [{"edition_id": editions[0]["id"], "page": page}],
    }
    made = await c.post(f"/api/sources/{source}/recipes", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_more_from_a_book_is_its_other_recipes(people, client) -> None:
    mo = await people("mo", role="moderator")
    book, other = await _book(mo, "Plain Cakes"), await _book(mo, "Other Cakes")
    ids = {page: await _recipe(mo, book, f"Cake {page}", page) for page in ("12", "24", "31")}
    await _recipe(mo, other, "Elsewhere", "25")
    more = (await client.get(f"/api/recipes/{ids['24']}/more")).json()
    assert [(r["id"], r["page"]) for r in more["recipes"]] == [(ids["31"], "31"), (ids["12"], "12")]
    assert more["total"] == 3


async def test_a_waiting_recipe_is_not_among_them(people, client) -> None:
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")
    book = await _book(mo, "Plain Cakes")
    shown = await _recipe(mo, book, "Sponge", "10")
    waiting = await _recipe(con, book, "Secret Stew", "11")
    for c in (client, await people("plain")):
        more = (await c.get(f"/api/recipes/{shown}/more")).json()
        assert (more["recipes"], more["total"]) == ([], 1)
        assert (await c.get(f"/api/recipes/{waiting}/more")).status_code == 404
    # Its maker and a moderator see it, as they do on its own page.
    for c in (con, mo):
        more = (await c.get(f"/api/recipes/{shown}/more")).json()
        assert ([r["id"] for r in more["recipes"]], more["total"]) == ([waiting], 2)
