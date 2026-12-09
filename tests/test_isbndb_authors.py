"""Authors ISBNdb names that a book's credits don't: suggested to a
moderator, and once accepted shown after ours on the site's pages only,
never in our credits (isbndb_authors.py, migration 0097). *Ray,
2026-12-08: "Ours stay, adds suggested", then "Pages only, like titles".*

The names are made up."""

import io
import zipfile

import pytest
from sqlalchemy import text

from openlarder import isbndb
from openlarder import isbndb_authors as a
from test_dumps import store  # noqa: F401  (the fixture, fed to a test below)
from test_isbndb import outside  # noqa: F401  (the fixture)

# The rule


@pytest.mark.parametrize(
    ("x", "y", "same"),
    [
        ("Ann Author", "Ann Author", True),
        ("Ann Author", "ANN AUTHOR", True),
        ("Renée Rolle", "Renee Rolle", True),
        ("Author, Ann", "Ann Author", True),
        # Letters after a name, a title before it, a note after it.
        ("Kit Marlow", "Kit Marlow MScN", True),
        ("Kit Marlow", "Dr. Kit Marlow", True),
        ("Pell Kitchen", "Pell Kitchen (Firm)", True),
        # One in the other, two words at least.
        ("Pell Kitchen", "Editors at Pell Kitchen", True),
        ("Thi Lan Vo", "Lan Vo", True),
        # A middle name or initial, and an initial for the first.
        ("Ann B. Author", "Ann Author", True),
        ("Ann Bea Author", "Ann C. Author", True),
        ("Hans-Otto Brell", "H.-O Brell", True),
        # Another person: the first's initial differs, or the last name.
        ("Pat Author", "Ann Author", False),
        ("Ann Writer", "Ann Author", False),
        ("Ann", "Ann Author", False),
        ("Ann Auther", "Ann Author", False),
    ],
)
def test_same_person(x, y, same) -> None:
    assert a.same_person(x, y) is same
    assert a.same_person(y, x) is same


def test_missing_and_shown() -> None:
    ours = ["Ann Author", "Kit Marlow MScN"]
    theirs = ["Ann B. Author", "Kit Marlow", "Tess Cowriter", "Tess Cowriter", "Oli Other"]
    assert a.missing(ours, theirs) == ["Tess Cowriter", "Oli Other"]
    assert a.shown(ours, theirs, {"Oli Other"}) == ["Oli Other"]
    # Since put in ours by hand: shown as ours, not again.
    assert a.shown([*ours, "Oli Other"], theirs, {"Oli Other"}) == []
    # ISBNdb no longer names them.
    assert a.shown(ours, ["Ann Author"], {"Oli Other"}) == []


# Suggested, accepted, shown


@pytest.fixture
async def mo(people):
    return await people("mo", role="moderator")


@pytest.fixture
async def ad(people):
    return await people("ad", admin=True)


async def _book(who, title="Harbour Suppers", authors=("Ann Author",)):
    made = await who.post("/api/sources/manual", json={"title": title, "authors": list(authors)})
    assert made.status_code in (200, 201), made.text
    return made.json()["id"]


async def _record(adb, book, title, authors):
    edition = await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    await adb.execute(
        text(
            "INSERT INTO isbndb_records (edition_id, found, title, authors)"
            " VALUES (:e, true, :t, :a)"
        ),
        {"e": edition, "t": title, "a": list(authors)},
    )
    return str(edition)


async def _queue(who, **params):
    listed = await who.get("/api/suggestions", params={"kind": a.KIND, **params})
    assert listed.status_code == 200, listed.text
    return listed.json()["suggestions"]


async def test_suggested_accepted_and_shown_on_the_sites_pages_only(
    mo,
    ad,
    client,
    outside,  # noqa: F811
    adb,
) -> None:
    book = await _book(mo)
    await _record(adb, book, "Harbour Suppers", ["Ann B. Author", "Tess Cowriter", "Oli Other"])
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 2
    queued = await _queue(mo)
    assert sorted(s["author"]["name"] for s in queued) == ["Oli Other", "Tess Cowriter"]
    assert all(s["actionable"] and s["author"]["book"] == "Harbour Suppers" for s in queued)
    # Nothing shown until a moderator says so.
    assert (await client.get(f"/api/sources/{book}")).json()["isbndb_authors"] == []

    tess = next(s for s in queued if s["author"]["name"] == "Tess Cowriter")
    accepted = await mo.post(f"/api/suggestions/{tess['id']}/accept", json={})
    assert accepted.status_code == 200, accepted.text
    page = (await client.get(f"/api/sources/{book}")).json()
    assert page["isbndb_authors"] == ["Tess Cowriter"]
    # Ours alone in the credits: what the API and the dumps have.
    assert [c["name"] for c in page["credits"]] == ["Ann Author"]
    card = next(b for b in (await client.get("/api/sources")).json()["sources"] if b["id"] == book)
    assert (card["authors"], card["isbndb_authors"]) == (["Ann Author"], ["Tess Cowriter"])

    # A program has ours alone, and no name in the queue.
    theirs = (await outside.get(f"/api/sources/{book}")).json()
    assert theirs["isbndb_authors"] == []
    card = next(b for b in (await outside.get("/api/sources")).json()["sources"] if b["id"] == book)
    assert card["isbndb_authors"] == []
    mo_outside = outside
    mo_outside.cookies = mo.cookies
    names = {
        s["author"]["name"]
        for s in (
            await mo_outside.get("/api/suggestions", params={"kind": a.KIND, "state": "decided"})
        ).json()["suggestions"]
    }
    assert names == {"(ISBNdb's name: shown on the site only)"}

    # Beside a recipe from the book, the same.
    edition = await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    made = await mo.post(
        f"/api/sources/{book}/recipes",
        json={"title": "Harbour Stew", "editions": [{"edition_id": str(edition)}]},
    )
    assert made.status_code == 201, made.text
    recipe = made.json()["id"]
    ours = (await client.get(f"/api/recipes/{recipe}")).json()["source"]
    assert ([c["name"] for c in ours["credits"]], ours["isbndb_authors"]) == (
        ["Ann Author"],
        ["Tess Cowriter"],
    )
    assert (await outside.get(f"/api/recipes/{recipe}")).json()["source"]["isbndb_authors"] == []


async def test_a_dump_has_ours_alone(store, people, adb) -> None:  # noqa: F811
    ada = await people("ada", admin=True)
    book = await _book(ada)
    edition = await _record(adb, book, "Harbour Suppers", ["Ann Author", "Tess Cowriter"])
    await adb.execute(
        text(
            "UPDATE isbndb_records SET authors_accepted = '{Tess Cowriter}' WHERE edition_id = :e"
        ),
        {"e": edition},
    )
    assert (await ada.post("/api/admin/dumps")).status_code == 200
    seen = ""
    for content in store.files.values():
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            seen += "".join(z.read(inner).decode("utf-8") for inner in z.namelist())
    assert "Ann Author" in seen
    assert "Tess Cowriter" not in seen


async def test_one_dismissed_isnt_suggested_again(mo, ad, adb) -> None:
    book = await _book(mo)
    await _record(adb, book, "Harbour Suppers", ["Ann Author", "Tess Cowriter"])
    await ad.post("/api/suggestions/titles")
    (one,) = await _queue(mo)
    await mo.post(f"/api/suggestions/{one['id']}/dismiss", json={})
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0
    assert await _queue(mo) == []


async def test_a_name_put_in_our_credits_takes_its_suggestion(mo, ad, adb) -> None:
    book = await _book(mo)
    await _record(adb, book, "Harbour Suppers", ["Ann Author", "Tess Cowriter"])
    await ad.post("/api/suggestions/titles")
    (one,) = await _queue(mo)
    page = (await mo.get(f"/api/sources/{book}")).json()
    credits = [
        {"author_id": c["author_id"], "name": c["credited_as"], "role": c["role"]}
        for c in page["credits"]
    ]
    edited = await mo.put(
        f"/api/sources/{book}",
        json={
            "title": page["title"],
            "credits": [*credits, {"author_id": None, "name": "Tess Cowriter", "role": "editor"}],
        },
    )
    assert edited.status_code == 200, edited.text
    assert await _queue(mo) == []
    # And accepting it, had it stayed, is refused.
    refused = await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    assert refused.status_code == 404


async def test_one_isbndb_no_longer_names_can_only_be_dismissed(mo, ad, adb) -> None:
    book = await _book(mo)
    edition = await _record(adb, book, "Harbour Suppers", ["Ann Author", "Tess Cowriter"])
    await ad.post("/api/suggestions/titles")
    (one,) = await _queue(mo)
    await adb.execute(
        text("UPDATE isbndb_records SET authors = '{Ann Author}' WHERE edition_id = :e"),
        {"e": edition},
    )
    (still,) = await _queue(mo)
    assert still["author"]["missing"] is False and still["actionable"] is False
    refused = await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    assert refused.status_code == 409
    assert "no longer names" in refused.json()["detail"]


async def test_a_moderator_stops_showing_one(mo, ad, client, people, adb) -> None:
    book = await _book(mo)
    await _record(adb, book, "Harbour Suppers", ["Ann Author", "Tess Cowriter"])
    await ad.post("/api/suggestions/titles")
    (one,) = await _queue(mo)
    await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    cook = await people("cook")
    sent = {"name": "Tess Cowriter"}
    path = f"/api/sources/{book}/isbndb-authors/hidden"
    assert (await cook.post(path, json=sent)).status_code == 403
    assert (await mo.post(path, json=sent)).status_code == 204
    assert (await client.get(f"/api/sources/{book}")).json()["isbndb_authors"] == []
    # Not suggested again: it was decided.
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0


async def test_a_book_waiting_for_review_isnt_suggested(mo, ad, adb) -> None:
    book = await _book(mo)
    await _record(adb, book, "Harbour Suppers", ["Ann Author", "Tess Cowriter"])
    await adb.execute(text("UPDATE sources SET review = 'pending' WHERE id = :b"), {"b": book})
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0


async def test_forgetting_isbndb_takes_them(mo, ad, client, adb) -> None:
    for title in ("Harbour Suppers", "Slow Greens"):
        await _record(adb, await _book(mo, title), title, ["Ann Author", "Tess Cowriter"])
    await ad.post("/api/suggestions/titles")
    first, second = await _queue(mo)
    await mo.post(f"/api/suggestions/{first['id']}/accept", json={})
    await mo.post(f"/api/suggestions/{second['id']}/dismiss", json={})
    assert await isbndb.forget(adb) == 2
    left = await adb.scalar(text("SELECT count(*) FROM suggestions WHERE kind = :k"), {"k": a.KIND})
    assert left == 0
    book = first["author"]["source_id"]
    assert (await client.get(f"/api/sources/{book}")).json()["isbndb_authors"] == []
