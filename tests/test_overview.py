"""The admin overview's numbers (routers/overview.py): how many published
recipes have equipment recorded. The share's wording is tested on
overview.share, without a request; the counting goes through the routes."""

import pytest
from sqlalchemy import text

from openlarder.routers import overview

GET = "/api/admin/overview"


@pytest.mark.parametrize(
    ("part", "whole", "said"),
    [
        (0, 0, ""),
        (0, 40, "0%"),
        (40, 40, "100%"),
        # A half goes up: 12.5% is 13%, and 37.5% is 38%.
        (1, 8, "13%"),
        (3, 8, "38%"),
        (1, 3, "33%"),
        (1, 2, "50%"),
        (2, 3, "67%"),
        # Rounding to a whole number would say none, or all.
        (1, 10_000, "under 1%"),
        (9_999, 10_000, "over 99%"),
        # At the edges exactly, a whole number is true.
        (1, 100, "1%"),
        (99, 100, "99%"),
        # Just inside them, 199 of 200 is 99.5%, which isn't 100%.
        (199, 200, "over 99%"),
        (1, 200, "under 1%"),
    ],
)
def test_a_share_is_never_rounded_to_none_or_all(part: int, whole: int, said: str) -> None:
    assert overview.share(part, whole) == said


async def _recipe(c, book: str, edition: str | None, title: str, **more) -> str:
    body = {"title": title, "ingredients": ["eggs"], **more}
    if edition:
        body["editions"] = [{"edition_id": edition}]
    made = await c.post(f"/api/sources/{book}/recipes", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_equipment_recorded_counts_what_anyone_can_see(people, client, adb) -> None:
    mo = await people("mo", role="moderator")
    for other in (client, await people("ann"), await people("con", role="contributor")):
        assert (await other.get(GET)).status_code in (401, 403)

    async def now() -> tuple[int, int]:
        said = (await mo.get(GET)).json()["equipment"]
        assert said["share"] == overview.share(said["recorded"], said["recipes"])
        return said["recorded"], said["recipes"]

    # From wherever it starts: the rule is what each recipe adds.
    recorded, recipes = await now()
    book = (await mo.post("/api/sources/manual", json={"title": "Plenty", "authors": []})).json()[
        "id"
    ]
    edition = str(
        await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    )
    # Not recorded: a recipe, and nothing said of its equipment.
    plain = await _recipe(mo, book, edition, "Shakshuka")
    assert await now() == (recorded, recipes + 1)
    # A need listed, and nothing special said: both are recorded.
    fried = await _recipe(mo, book, edition, "Stir-fry", equipment=["wok"])
    await _recipe(mo, book, edition, "Salad", nothing_special=True)
    assert await now() == (recorded + 2, recipes + 3)
    # A need counts though nobody has said the list is whole (as an
    # accepted suggestion will leave it): the recipe's page shows it.
    await adb.execute(
        text("UPDATE recipes SET equipment_checked = false WHERE id = :r"), {"r": fried}
    )
    assert await now() == (recorded + 2, recipes + 3)
    # A recipe waiting for review isn't in the catalog yet.
    con = await people("cy", role="contributor")
    waiting = await _recipe(con, book, edition, "Waiting Pie", equipment=["pie plate"])
    assert await now() == (recorded + 2, recipes + 3)
    approved = await mo.post(f"/api/review/recipes/{waiting}", json={"action": "approve"})
    assert approved.status_code == 200, approved.text
    assert await now() == (recorded + 3, recipes + 4)
    # Nor is one in a family's collection, the moderator's own included:
    # the numbers are the same whoever asks.
    for whose in (await people("fay"), mo):
        box = (
            await whose.post("/api/sources/family", json={"title": "Box", "acknowledged": True})
        ).json()["id"]
        await _recipe(whose, box, None, "Nana's", equipment=["wok"])
    assert await now() == (recorded + 3, recipes + 4)
    # A recipe deleted leaves with what it had recorded.
    assert (await mo.delete(f"/api/recipes/{plain}")).status_code == 204
    assert await now() == (recorded + 3, recipes + 3)


async def test_the_rows_count_what_their_pages_list(people, client, adb) -> None:
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")

    async def now(who=mo) -> dict:
        return (await who.get(GET)).json()

    start = await now()
    # People: everyone above user, as the page lists with nothing typed.
    await people("una")
    assert (await now())["people"] == start["people"]
    await people("mel", role="moderator")
    assert (await now())["people"] == start["people"] + 1

    # A book asked for is open until somebody takes it up.
    asked = await client.post("/api/requests", json={"title": "Jerusalem"})
    assert asked.status_code == 200, asked.text
    assert (await now())["requests"] == start["requests"] + 1
    claimed = await con.post(f"/api/requests/{asked.json()['request']['id']}/claim")
    assert claimed.status_code == 200, claimed.text
    assert (await now())["requests"] == start["requests"]

    # A proposed change waits until a moderator decides it.
    book = (await mo.post("/api/sources/manual", json={"title": "Plenty", "authors": []})).json()[
        "id"
    ]
    edition = str(
        await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    )
    recipe = await _recipe(mo, book, edition, "Shakshuka")
    edit = {
        "title": "Shakshuka",
        "editions": [{"edition_id": edition, "page": "14"}],
        "ingredients": ["eggs", "tomatoes"],
    }
    proposed = await con.post(f"/api/recipes/{recipe}/proposals", json=edit)
    assert proposed.status_code == 201, proposed.text
    assert (await now())["proposals"] == start["proposals"] + 1
    declined = await mo.post(
        f"/api/proposals/{proposed.json()['id']}",
        json={"action": "decline", "note": "The page is 12 in every printing."},
    )
    assert declined.status_code == 200, declined.text
    assert (await now())["proposals"] == start["proposals"]


async def test_changes_are_a_days_and_never_a_family_collections(people, adb) -> None:
    mo, ad, ann = (
        await people("mo", role="moderator"),
        await people("ad", admin=True),
        await people("ann"),
    )

    async def now(who=mo) -> int:
        return (await who.get(GET)).json()["changes"]

    # Eggs are in the catalog already: an ingredient first named in a
    # family collection has a rule of its own (test_history.py).
    first = (await mo.post("/api/sources/manual", json={"title": "Simple", "authors": []})).json()
    edition = await adb.scalar(
        text("SELECT id FROM editions WHERE source_id = :s"), {"s": first["id"]}
    )
    await _recipe(mo, first["id"], str(edition), "Omelette")
    start = await now()
    made = await mo.post("/api/sources/manual", json={"title": "Plenty", "authors": []})
    book = made.json()["id"]
    assert await now() == start + 1
    # The count is of what the list of changes shows.
    listed = (await mo.get("/api/changes")).json()
    assert await now() == len(listed)
    # A family collection's changes are counted for nobody: not for an
    # administrator, and not for a moderator whose own collection it is.
    for whose in (ann, mo):
        box = (
            await whose.post("/api/sources/family", json={"title": "Box", "acknowledged": True})
        ).json()["id"]
        await _recipe(whose, box, None, "Nana's")
    assert await now() == start + 1 and await now(ad) == start + 1
    # More than a day ago is not today's.
    await adb.execute(
        text("UPDATE revisions SET at = now() - interval '25 hours' WHERE source_id = :s"),
        {"s": book},
    )
    assert await now() == start


async def test_administrators_pages_are_counted_for_them_alone(people, adb) -> None:
    mo, ad = await people("mo", role="moderator"), await people("ad", admin=True)
    said = (await mo.get(GET)).json()
    assert said["merges"] is None and said["shops"] is None

    async def now() -> dict:
        return (await ad.get(GET)).json()

    start = await now()
    shops = sum(len(g["shops"]) for g in (await ad.get("/api/admin/shops")).json())
    assert shops and start["shops"] == shops
    gone, kept = [
        (await mo.post("/api/sources/manual", json={"title": t, "authors": []})).json()["id"]
        for t in ("Plenty", "Plenty!")
    ]
    merged = await mo.post(f"/api/sources/{gone}/merge", json={"into": kept})
    assert merged.status_code == 200, merged.text
    assert (await now())["merges"] == start["merges"] + 1
    # One undone is no longer a merged book.
    merge = (await ad.get("/api/merges")).json()[0]["id"]
    assert (await ad.post(f"/api/merges/{merge}/unmerge")).status_code == 200
    assert (await now())["merges"] == start["merges"]
