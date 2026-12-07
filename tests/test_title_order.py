"""Titles sorted without a leading "A", "An" or "The" (title_order.py).
*Ray, 2026-12-06: "We also have to sort ignoring articles, a an the".*"""

from sqlalchemy import column, select, text, values
from sqlalchemy.types import Text

from openlarder import title_order

# Plain A to Z would put the three with an article last of all, by their
# article: "A Modern Way to Eat", "An Everlasting Meal", "The Joy of Cooking".
TITLES = [
    "The Joy of Cooking",
    "Baking",
    "A Modern Way to Eat",
    "An Everlasting Meal",
    "Theory of Cake",
    "Anchovies",
    "THE FOOD LAB",
    "The",
    "Apple Pie",
    "La Cucina",
]
# Theory, Anchovies and Apple only begin with an article's letters; "The"
# alone has nothing after it; "La" is kept (the docstring says why).
FILED = [
    "Anchovies",
    "Apple Pie",
    "Baking",
    "An Everlasting Meal",
    "THE FOOD LAB",
    "The Joy of Cooking",
    "La Cucina",
    "A Modern Way to Eat",
    "The",
    "Theory of Cake",
]


def test_in_python() -> None:
    assert sorted(TITLES, key=title_order.of) == FILED


async def test_in_postgres_the_same(adb) -> None:
    rows = values(column("title", Text), name="t").data([(t,) for t in TITLES])
    t = rows.c.title
    got = (await adb.scalars(select(t).order_by(title_order.key(t)))).all()
    assert got == FILED
    # The two forms give the same key, title by title.
    keys = (await adb.execute(select(t, title_order.key(t)))).all()
    assert {title: key for title, key in keys} == {x: title_order.of(x) for x in TITLES}


async def _book(mo, title):
    r = await mo.post("/api/sources/manual", json={"title": title})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def test_the_list_of_books(people, client) -> None:
    mo = await people("mo", role="moderator")
    for title in ("The Joy of Cooking", "Baking", "A Modern Way to Eat", "Plenty"):
        await _book(mo, title)
    listed = (await client.get("/api/sources", params={"sort": "title"})).json()["sources"]
    assert [b["title"] for b in listed] == [
        "Baking",
        "The Joy of Cooking",
        "A Modern Way to Eat",
        "Plenty",
    ]


async def test_a_books_recipes_and_a_search(people, client, adb) -> None:
    mo = await people("mo", role="moderator")
    book = await _book(mo, "Plenty")
    edition = str(
        await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    )
    for title in ("The Best Brownies", "Carrot Cake", "A Simple Cake", "Almond Cake"):
        r = await mo.post(
            f"/api/sources/{book}/recipes",
            json={"title": title, "editions": [{"edition_id": edition}], "ingredients": ["eggs"]},
        )
        assert r.status_code == 201, r.text
    page = (await client.get(f"/api/sources/{book}")).json()
    want = ["Almond Cake", "The Best Brownies", "Carrot Cake", "A Simple Cake"]
    assert [r["title"] for r in page["recipes"]] == want
    eggs = await adb.scalar(text("SELECT id FROM ingredients WHERE name ILIKE 'egg%' LIMIT 1"))
    found = (await client.get("/api/search", params={"ingredient": [str(eggs)]})).json()
    assert [r["title"] for r in found["recipes"]] == want
