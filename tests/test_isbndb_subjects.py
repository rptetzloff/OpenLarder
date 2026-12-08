"""Cuisines and diets ISBNdb's subjects name for a book: suggested, and one
accepted is a tag of ours on the book (isbndb_subjects.py, migration 0100).
*Ray, 2026-12-08: its subjects "as tag ideas".*"""

import uuid

import pytest
from sqlalchemy import text

from fake_openlibrary import PINK_CAKE
from openlarder import isbndb
from openlarder import isbndb_subjects as s
from test_isbndb import outside  # noqa: F401  (the fixture)

# Reading a subject

T = {
    s.words(n): uuid.uuid4()
    for n in ("Thai", "Middle Eastern", "Gluten-Free", "Vegan", "Vegetarian", "Dairy-Free")
}


def _names(subject: str) -> set[str]:
    by_id = {v: " ".join(k) for k, v in T.items()}
    return {by_id[i] for i in s.named(subject, T)}


@pytest.mark.parametrize(
    ("subject", "names"),
    [
        ("Cooking, Thai", {"thai"}),
        ("COOKING / Regional & Ethnic / Middle Eastern", {"middle eastern"}),
        ("Gluten-free diet", {"gluten free"}),
        ("Gluten Free", {"gluten free"}),
        ("Vegan cooking", {"vegan"}),
        ("Milk-free diet", {"dairy free"}),
        # A shelf for one or the other names neither.
        ("Vegetarian & Vegan", set()),
        ("COOKING / Vegetarian & Vegan", set()),
        # Not a tag's name, only like one.
        ("Non-Vegan Vegetarian", set()),
        ("Thai massage techniques", set()),
        ("Cookbooks", set()),
        ("", set()),
    ],
)
def test_what_a_subject_names(subject, names) -> None:
    assert _names(subject) == names


def test_subjects_kept_once_each() -> None:
    assert isbndb.subjects(["Cooking, Thai", " cooking,  thai ", None, "Vegan", 3]) == [
        "Cooking, Thai",
        "Vegan",
        "3",
    ]
    assert isbndb.subjects("Vegan") == []


# Suggested, accepted, tagged


@pytest.fixture
async def mo(people):
    return await people("mo", role="moderator")


@pytest.fixture
async def ad(people):
    return await people("ad", admin=True)


async def _queue(who, **params):
    listed = await who.get("/api/suggestions", params={"kind": s.KIND, **params})
    assert listed.status_code == 200, listed.text
    return listed.json()["suggestions"]


async def _tags(client) -> dict[str, str]:
    return {t["name"]: t["id"] for t in (await client.get("/api/tags")).json()}


async def _pink_cake(mo, ib, subjects):
    ib.add(PINK_CAKE, subjects=subjects)
    made = await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _book_tags(client, book) -> set[str]:
    return {t["name"] for t in (await client.get(f"/api/sources/{book}")).json()["tags"]}


async def test_suggested_as_it_is_asked_and_tagged_once_accepted(
    mo,
    ib,
    openlib,
    outside,  # noqa: F811
) -> None:
    tags = await _tags(mo)
    book = await _pink_cake(mo, ib, ["Cookbooks", "Cooking, Thai", "Vegetarian & Vegan"])
    (one,) = await _queue(mo)
    assert one["book_tag"] == {
        "source_id": book,
        "book": "Love Is a Pink Cake",
        "exists": True,
        "tag_id": tags["Thai"],
        "kind": "cuisine",
        "name": "Thai",
        "subjects": ["Cooking, Thai"],
        "missing": True,
    }
    assert one["actionable"]
    accepted = await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    # Ours: a program sees the tag.
    assert "Thai" in await _book_tags(outside, book)
    assert await _queue(mo) == []


async def test_its_subjects_are_withheld_from_a_program(
    mo,
    ib,
    openlib,
    outside,  # noqa: F811
) -> None:
    await _pink_cake(mo, ib, ["Cooking, Thai"])
    outside.cookies = mo.cookies
    listed = await outside.get("/api/suggestions", params={"kind": s.KIND})
    assert listed.status_code == 200, listed.text
    (one,) = listed.json()["suggestions"]
    assert one["book_tag"]["subjects"] == ["(ISBNdb's subject: shown on the site only)"]


async def test_tagged_by_hand_it_goes(mo, ib, openlib) -> None:
    tags = await _tags(mo)
    book = await _pink_cake(mo, ib, ["Gluten-free diet", "Cooking, Thai"])
    assert {q["book_tag"]["name"] for q in await _queue(mo)} == {"Gluten-Free", "Thai"}
    put = await mo.put(f"/api/sources/{book}/tags", json={"tags": [tags["Gluten-Free"]]})
    assert put.status_code == 200, put.text
    assert [q["book_tag"]["name"] for q in await _queue(mo)] == ["Thai"]


async def test_one_dismissed_isnt_suggested_again(mo, ad, ib, openlib) -> None:
    await _pink_cake(mo, ib, ["Cooking, Thai"])
    (one,) = await _queue(mo)
    await mo.post(f"/api/suggestions/{one['id']}/dismiss", json={})
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0
    assert await _queue(mo) == []


async def test_a_book_waiting_for_review_isnt_suggested(mo, ad, ib, openlib, adb) -> None:
    book = await _pink_cake(mo, ib, ["Cooking, Thai"])
    await adb.execute(text("DELETE FROM suggestions WHERE kind = :k"), {"k": s.KIND})
    await adb.execute(text("UPDATE sources SET review = 'pending' WHERE id = :b"), {"b": book})
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0


async def test_a_book_with_as_many_tags_as_it_may_refuses(mo, ib, openlib, adb) -> None:
    book = await _pink_cake(mo, ib, ["Cooking, Thai"])
    (one,) = await _queue(mo)
    await adb.execute(
        text(
            "INSERT INTO source_tags (source_id, tag_id)"
            " SELECT :b, id FROM tags WHERE name <> 'Thai' ORDER BY name LIMIT 30"
        ),
        {"b": book},
    )
    refused = await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    assert refused.status_code == 409
    assert "30 tags" in refused.json()["detail"]


async def test_forgetting_takes_the_suggestions_not_the_tags(mo, ib, openlib, adb) -> None:
    book = await _pink_cake(mo, ib, ["Cooking, Thai", "Vegan cooking"])
    first, _ = await _queue(mo)
    await mo.post(f"/api/suggestions/{first['id']}/accept", json={})
    await isbndb.forget(adb)
    left = await adb.scalar(text("SELECT count(*) FROM suggestions WHERE kind = :k"), {"k": s.KIND})
    assert left == 0
    assert first["book_tag"]["name"] in await _book_tags(mo, book)
