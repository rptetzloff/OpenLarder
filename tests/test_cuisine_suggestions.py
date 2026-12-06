"""Cuisines typed for a book (cuisine_naming.py; routers/cuisine_suggestions.py,
migration 0088). *Ray, 2026-12-06: any member, for any book; moderators
approve them in Review; a country typed becomes its cuisine ("india ->
indian"), from a list he checked.*"""

import uuid

import pytest
from sqlalchemy import text

from openlarder.countries import COUNTRIES
from openlarder.cuisine_adjectives import ADJECTIVES
from openlarder.cuisine_naming import Cuisine, Named, NoCuisine, name_cuisine
from openlarder.routers import cuisine_suggestions
from test_shelf import _book

KOREAN, MED = uuid.uuid4(), uuid.uuid4()
THERE = [
    Cuisine(KOREAN, "Korean", ("KR",)),
    Cuisine(MED, "Mediterranean", ("ES", "MT")),
]


@pytest.mark.parametrize(
    "typed, name, countries, existing",
    [
        # A cuisine there is, as it's spelled.
        ("  korean ", "Korean", ("KR",), KOREAN),
        # A country with a cuisine of its own alone.
        ("south korea", "Korean", ("KR",), KOREAN),
        # A country in a regional one only: its own adjective.
        ("Malta", "Maltese", ("MT",), None),
        ("india", "Indian", ("IN",), None),
        ("Spain", "Spanish", ("ES",), None),
        # An adjective.
        ("moroccan", "Moroccan", ("MA",), None),
        ("Congolese", "Congolese", ("CD", "CG"), None),
        # Anything else, as typed, with capitals.
        ("cajun", "Cajun", (), None),
        ("pennsylvania  dutch", "Pennsylvania Dutch", (), None),
    ],
)
def test_what_a_typed_cuisine_names(typed, name, countries, existing) -> None:
    assert name_cuisine(typed, THERE) == Named(name, countries, existing)


@pytest.mark.parametrize("typed", ["", "   ", "Antarctica", "x" * 61])
def test_what_names_no_cuisine(typed) -> None:
    with pytest.raises(NoCuisine):
        name_cuisine(typed, THERE)


def test_the_adjectives_are_the_list_ray_checked() -> None:
    # Every country but five nobody lives in (and the Indian Ocean
    # territory, whose word was the UK's).
    assert COUNTRIES.keys() - ADJECTIVES.keys() == {"AQ", "HM", "GS", "TF", "IO"}
    assert ADJECTIVES["MA"] == "Moroccan" and ADJECTIVES["ES"] == "Spanish"
    assert ADJECTIVES["IR"] == "Iranian" and ADJECTIVES["DM"] == "Dominica"
    # Only the two Congos share one.
    names = list(ADJECTIVES.values())
    assert {n for n in names if names.count(n) > 1} == {"Congolese"}


async def _tags(client, book) -> list[str]:
    return [t["name"] for t in (await client.get(f"/api/sources/{book}")).json()["tags"]]


async def test_a_member_suggests_and_a_moderator_approves(people, client, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    book, _ = await _book(mo, adb, "Mourad")
    path = f"/api/sources/{book}/cuisines"

    said = await ann.post(path, json={"typed": "morocco"})
    assert said.status_code == 200, said.text
    assert said.json() == {
        "name": "Moroccan",
        "countries": [{"code": "MA", "name": "Morocco"}],
        "applied": False,
        "tags": [],
    }
    # Not yet a tag, nor on the book.
    assert "Moroccan" not in [t["name"] for t in (await client.get("/api/tags")).json()]
    assert await _tags(client, book) == []
    # The same cuisine twice, by anyone: once.
    bob = await people("bob")
    assert (await bob.post(path, json={"typed": "Moroccan"})).status_code == 409
    assert (await ann.get(f"{path}/suggested")).json() == ["Moroccan"]
    # Yours only.
    assert (await bob.get(f"{path}/suggested")).json() == []


async def test_review_approves_renames_and_declines(people, client, adb) -> None:
    mo, ann = await people("mo", role="moderator"), await people("ann")
    book, _ = await _book(mo, adb, "Jerusalem")
    path = f"/api/sources/{book}/cuisines"
    for typed in ("morocco", "iran", "korean", "cajun"):
        assert (await ann.post(path, json={"typed": typed})).status_code == 200
    assert (await ann.get(f"{path}/suggested")).json() == [
        "Moroccan",
        "Iranian",
        "Korean",
        "Cajun",
    ]
    queue = (await mo.get("/api/review/cuisines")).json()
    by = {w["name"]: w for w in queue}
    assert by["Moroccan"]["typed"] == "morocco" and by["Moroccan"]["by"] == "ann"
    assert (by["Moroccan"]["exists"], by["Korean"]["exists"]) == (False, True)
    assert (await mo.get("/api/review")).json()["pending"] >= 4
    # Members can't see the queue.
    assert (await ann.get("/api/review/cuisines")).status_code == 403

    decide = lambda suggested, **body: mo.post(  # noqa: E731
        f"/api/review/cuisines/{by[suggested]['id']}", json=body
    )
    assert (await decide("Moroccan", action="approve")).status_code == 204
    # Renamed on approving: Persian, of Iran still.
    assert (await decide("Iranian", action="approve", name=" Persian ")).status_code == 204
    # A cuisine there is: the book is tagged with it, and none is added.
    assert (await decide("Korean", action="approve")).status_code == 204
    assert (await decide("Cajun", action="decline")).status_code == 204
    assert (await decide("Cajun", action="decline")).status_code == 404

    assert sorted(await _tags(client, book)) == ["Korean", "Moroccan", "Persian"]
    cuisines = {c["name"]: c for c in (await client.get("/api/cuisines")).json()}
    assert [k["code"] for k in cuisines["Moroccan"]["countries"]] == ["MA"]
    assert [k["code"] for k in cuisines["Persian"]["countries"]] == ["IR"]
    assert "Cajun" not in cuisines and "Iranian" not in cuisines
    assert [c for c in cuisines if c == "Korean"] == ["Korean"]
    assert (await mo.get("/api/review/cuisines")).json() == []
    assert (await ann.get(f"{path}/suggested")).json() == []
    # Tagged now: suggesting it again says so.
    again = await ann.post(path, json={"typed": "Morocco"})
    assert again.status_code == 409 and "already" in again.json()["detail"]


async def test_a_moderators_own_is_applied_at_once(people, client, adb) -> None:
    mo = await people("mo", role="moderator")
    book, _ = await _book(mo, adb, "Ottolenghi")
    done = (await mo.post(f"/api/sources/{book}/cuisines", json={"typed": "Israel"})).json()
    assert done["applied"] is True and done["name"] == "Israeli"
    assert [t["name"] for t in done["tags"]] == ["Israeli"]
    assert (await mo.get("/api/review/cuisines")).json() == []


async def test_who_may_suggest_and_for_what(people, client, adb) -> None:
    mo, ann, bo = await people("mo", role="moderator"), await people("ann"), await people("bo")
    book, _ = await _book(mo, adb, "Plenty")
    assert (
        await client.post(f"/api/sources/{book}/cuisines", json={"typed": "Thai"})
    ).status_code == 401
    # A place with no cuisine, said why.
    none = await ann.post(f"/api/sources/{book}/cuisines", json={"typed": "Antarctica"})
    assert none.status_code == 422 and "no cuisine" in none.json()["detail"]
    # A private family collection: not even its owner's to suggest for; the
    # owner tags it themselves.
    box = (
        await bo.post("/api/sources/family", json={"title": "Bo's Box", "acknowledged": True})
    ).json()["id"]
    for who in (ann, bo, mo):
        r = await who.post(f"/api/sources/{box}/cuisines", json={"typed": "Thai"})
        assert r.status_code == 404
    assert (await bo.get(f"/api/sources/{box}/cuisines/suggested")).json() == []
    # One there all the same (put there directly) isn't shown to moderators,
    # nor counted, nor theirs to decide.
    sid = await adb.scalar(
        text(
            "INSERT INTO cuisine_suggestions (source_id, user_id, typed, name)"
            " SELECT :s, id, 'thai', 'Thai' FROM users WHERE display_name = 'bo' RETURNING id"
        ),
        {"s": box},
    )
    await adb.commit()
    assert (await mo.get("/api/review/cuisines")).json() == []
    assert (await mo.get("/api/review")).json()["pending"] == 0
    decided = await mo.post(f"/api/review/cuisines/{sid}", json={"action": "approve"})
    assert decided.status_code == 404
    assert (await bo.get(f"/api/sources/{box}/cuisines/suggested")).json() == []
    assert (
        await ann.post(f"/api/sources/{uuid.uuid4()}/cuisines", json={"typed": "Thai"})
    ).status_code == 404


async def test_a_member_has_a_limit_waiting(people, adb, monkeypatch) -> None:
    monkeypatch.setattr(cuisine_suggestions, "MAX_WAITING", 1)
    mo, ann = await people("mo", role="moderator"), await people("ann")
    book, _ = await _book(mo, adb, "Plenty")
    assert (
        await ann.post(f"/api/sources/{book}/cuisines", json={"typed": "Thai"})
    ).status_code == 200
    over = await ann.post(f"/api/sources/{book}/cuisines", json={"typed": "Greek"})
    assert over.status_code == 429


async def test_a_moderator_adding_a_cuisine_tag_names_it_the_same_way(people, client) -> None:
    mo = await people("mo", role="moderator")
    added = await mo.post("/api/tags", json={"kind": "cuisine", "name": "morocco"})
    assert added.status_code == 201 and added.json()["name"] == "Moroccan"
    cuisines = {c["name"]: c for c in (await client.get("/api/cuisines")).json()}
    assert [k["code"] for k in cuisines["Moroccan"]["countries"]] == ["MA"]
    # A country whose cuisine is there already.
    taken = await mo.post("/api/tags", json={"kind": "cuisine", "name": "South Korea"})
    assert taken.status_code == 409 and "Korean" in taken.json()["detail"]
    # Another kind of tag is as typed.
    diet = await mo.post("/api/tags", json={"kind": "diet", "name": "morocco"})
    assert diet.status_code == 201 and diet.json()["name"] == "morocco"
