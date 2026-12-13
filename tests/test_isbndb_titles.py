"""ISBNdb's title, subtitle, publisher and year on the site's pages, ours
kept for the API, the dumps and the edit form (isbndb_titles.py, migration
0096). *Ray, 2026-12-08.*"""

import io
import zipfile

import pytest
from sqlalchemy import text

from fake_isbndb import open_librarys_book
from fake_openlibrary import PINK_CAKE
from openlarder import isbndb
from openlarder import isbndb_titles as t
from test_dumps import store  # noqa: F401  (the fixture, fed to a test below)
from test_isbndb import outside  # noqa: F401  (the fixture)

# The rule


@pytest.mark.parametrize(
    ("ours", "ours_sub", "theirs", "theirs_sub", "expected"),
    [
        # The same letters: capitals, punctuation, words run together, an
        # article added, a subtitle split off ours.
        ("Supper in", None, "Supper In", None, (t.SHOW, "Supper In", None)),
        ("Oddloaves", None, "Odd Loaves", "How to Bake", (t.SHOW, "Odd Loaves", "How to Bake")),
        (
            "Science of Soup",
            None,
            "The Science of Soup",
            None,
            (t.SHOW, "The Science of Soup", None),
        ),
        (
            "Harbour Kitchen: Good Things",
            None,
            "Harbour Kitchen",
            "Good Things",
            (t.SHOW, "Harbour Kitchen", "Good Things"),
        ),
        ("Pies & Tarts", None, "Pies and Tarts", None, (t.SHOW, "Pies and Tarts", None)),
        # The same title, with a subtitle ISBNdb has; or ours, kept.
        ("Greens", None, "Greens", "Fifty Salads", (t.SHOW, "Greens", "Fifty Salads")),
        ("Greens", "Fifty Salads", "GREENS", None, (t.SHOW, "GREENS", "Fifty Salads")),
        # Ours with the colon, run together by ISBNdb: ours kept.
        ("Well Kept: Pantry Recipes", None, "Well Kept Pantry Recipes", None, (t.KEEP, None, None)),
        ("Slow Suppers", "Long Evenings", "Slow Suppers Long Evenings", None, (t.KEEP, None, None)),
        # Run on: split where ours ends.
        (
            "Slow Suppers",
            None,
            "Slow Suppers Recipes for Long Evenings",
            None,
            (t.RUN_ON, "Slow Suppers", "Recipes for Long Evenings"),
        ),
        (
            "Pok Pie",
            None,
            "Pok Pie. Food From the Street",
            None,
            (t.RUN_ON, "Pok Pie", "Food From the Street"),
        ),
        (
            "Bread Book",
            None,
            "The Bread Book Two Hundred Loaves",
            None,
            (t.RUN_ON, "The Bread Book", "Two Hundred Loaves"),
        ),
        # Not plainly ours.
        (
            "Rosa's Baking",
            None,
            "The Baking Almanac",
            None,
            (t.DIFFERENT, "The Baking Almanac", None),
        ),
        ("In Search of Soup", None, "Soup", None, (t.DIFFERENT, "Soup", None)),
        ("Hal at Home", None, "Hal Brown at Home", None, (t.DIFFERENT, "Hal Brown at Home", None)),
        # Ours with more than ISBNdb's: not run on, another title.
        ("Greens: A Cookbook", None, "Greens", None, (t.DIFFERENT, "Greens", None)),
        # ISBNdb with no title: ours.
        ("Greens", None, None, None, (t.KEEP, None, None)),
    ],
)
def test_whose_title(ours, ours_sub, theirs, theirs_sub, expected) -> None:
    v = t.verdict(ours, ours_sub, theirs, theirs_sub)
    assert (v.kind, v.title, v.subtitle) == expected


def test_a_persons_title_wins_and_one_not_plainly_ours_waits() -> None:
    assert t.shown("Supper in", None, "Supper In", None, False, False) == ("Supper In", None)
    assert t.shown("Supper in", None, "Supper In", None, True, False) is None
    assert t.shown("Soup Days", None, "Soup", None, False, False) is None
    assert t.shown("Soup Days", None, "Soup", None, False, True) == ("Soup", None)
    # The same as ours: nothing to show in its place.
    assert t.shown("Greens", None, "Greens", None, False, False) is None
    assert t.to_suggest("Soup Days", None, "Soup", None, False, False).kind == t.DIFFERENT
    assert t.to_suggest("Soup Days", None, "Soup", None, True, False) is None
    assert t.to_suggest("Soup Days", None, "Soup", None, False, True) is None
    assert t.to_suggest("Supper in", None, "Supper In", None, False, False) is None


# On the site's pages


@pytest.fixture
async def mo(people):
    return await people("mo", role="moderator")


@pytest.fixture
async def ad(people):
    return await people("ad", admin=True)


async def _book(who, title, subtitle=None):
    made = await who.post("/api/sources/manual", json={"title": title, "authors": ["Ann Author"]})
    assert made.status_code in (200, 201), made.text
    book = made.json()["id"]
    if subtitle:
        await who.put(
            f"/api/sources/{book}", json={"title": title, "subtitle": subtitle, "credits": []}
        )
    return book


async def _record(adb, book, title, subtitle=None, publisher=None, year=None):
    """ISBNdb's record for the book's edition, as asking it would leave;
    and the book back to not set by a person, as one from Open Library is."""
    edition = await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    await adb.execute(
        text(
            "INSERT INTO isbndb_records (edition_id, found, title, subtitle, publisher,"
            " published_year, authors) VALUES (:e, true, :t, :s, :p, :y, '{}')"
        ),
        {"e": edition, "t": title, "s": subtitle, "p": publisher, "y": year},
    )
    await adb.execute(text("UPDATE sources SET title_by_person = false WHERE id = :b"), {"b": book})
    await adb.execute(
        text(
            "UPDATE editions SET publisher_by_person = false, published_year_by_person = false"
            " WHERE source_id = :b"
        ),
        {"b": book},
    )
    return str(edition)


async def _queue(who, **params):
    listed = await who.get("/api/suggestions", params={"kind": t.KIND, **params})
    assert listed.status_code == 200, listed.text
    return listed.json()["suggestions"]


async def test_shown_on_the_sites_pages_and_nowhere_else(
    mo,
    client,
    outside,  # noqa: F811
    adb,
) -> None:
    book = await _book(mo, "supper in")
    await _record(adb, book, "Supper In", "Twelve Quiet Meals", "Harbour Press", 2021)

    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["isbndb_title"], page["isbndb_subtitle"]) == ("Supper In", "Twelve Quiet Meals")
    # Ours, for the edit form, the API and the dumps.
    assert (page["title"], page["subtitle"]) == ("supper in", None)
    (edition,) = page["editions"]
    assert (edition["shown_publisher"], edition["shown_published_year"]) == ("Harbour Press", 2021)
    assert (edition["publisher"], edition["published_year"]) == (None, None)
    card = next(b for b in (await client.get("/api/sources")).json()["sources"] if b["id"] == book)
    assert (card["isbndb_title"], card["isbndb_subtitle"]) == ("Supper In", "Twelve Quiet Meals")

    # A program has ours alone.
    theirs = (await outside.get(f"/api/sources/{book}")).json()
    assert (theirs["isbndb_title"], theirs["isbndb_subtitle"]) == (None, None)
    assert theirs["editions"][0]["shown_publisher"] is None
    card = next(b for b in (await outside.get("/api/sources")).json()["sources"] if b["id"] == book)
    assert card["isbndb_title"] is None


async def test_a_dump_has_ours(store, people, adb) -> None:  # noqa: F811
    ada = await people("ada", admin=True)
    book = await _book(ada, "supper in")
    await _record(adb, book, "Supper In", "Twelve Quiet Meals", "Harbour Press", 2021)
    assert (await ada.post("/api/admin/dumps")).status_code == 200
    seen = ""
    for content in store.files.values():
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            seen += "".join(z.read(inner).decode("utf-8") for inner in z.namelist())
    assert "supper in" in seen
    assert "Supper In" not in seen and "Twelve Quiet" not in seen and "Harbour" not in seen


async def test_a_persons_change_wins_and_only_a_change(mo, client, adb) -> None:
    book = await _book(mo, "supper in")
    edition = await _record(adb, book, "Supper In", None, "Harbour Press", 2021)
    # An edit that leaves the title and the edition as they were.
    same = {
        "title": "supper in",
        "subtitle": None,
        "credits": [],
        "editions": [{"id": edition, "title": None, "publisher": None, "published_year": None}],
    }
    assert (await mo.put(f"/api/sources/{book}", json=same)).status_code == 200
    page = (await client.get(f"/api/sources/{book}")).json()
    assert page["isbndb_title"] == "Supper In"
    assert page["editions"][0]["shown_publisher"] == "Harbour Press"

    # The title changed by hand: ours, now, whatever ISBNdb says.
    changed = {**same, "title": "Supper Indoors"}
    assert (await mo.put(f"/api/sources/{book}", json=changed)).status_code == 200
    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["title"], page["isbndb_title"]) == ("Supper Indoors", None)
    # The publisher only: ISBNdb's year is still shown.
    changed["editions"] = [{**same["editions"][0], "publisher": "Our Press"}]
    assert (await mo.put(f"/api/sources/{book}", json=changed)).status_code == 200
    (shown,) = (await client.get(f"/api/sources/{book}")).json()["editions"]
    assert (shown["shown_publisher"], shown["shown_published_year"]) == ("Our Press", 2021)


# To a moderator


async def test_a_run_on_title_is_suggested_split_and_accepting_shows_it(
    mo,
    ad,
    client,
    outside,  # noqa: F811
    adb,
) -> None:
    book = await _book(mo, "Slow Suppers")
    await _record(adb, book, "Slow Suppers Recipes for Long Evenings")
    page = (await client.get(f"/api/sources/{book}")).json()
    assert page["isbndb_title"] is None
    assert (await ad.post("/api/suggestions/titles")).status_code == 200
    (found,) = await _queue(mo)
    assert found["title"] == {
        "source_id": book,
        "was": "Slow Suppers",
        "proposed": "Slow Suppers: Recipes for Long Evenings",
        "exists": True,
        "unchanged": True,
        "book": "Slow Suppers",
    }
    assert found["actionable"] is True
    # A program isn't given ISBNdb's, even signed in as the moderator.
    outside.cookies = mo.cookies
    (theirs,) = (await outside.get("/api/suggestions", params={"kind": t.KIND})).json()[
        "suggestions"
    ]
    assert theirs["title"]["proposed"] == "(ISBNdb's title: shown on the site only)"

    done = await mo.post(f"/api/suggestions/{found['id']}/accept", json={})
    assert done.status_code == 200, done.text
    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["isbndb_title"], page["isbndb_subtitle"]) == (
        "Slow Suppers",
        "Recipes for Long Evenings",
    )
    # Ours as it was.
    assert (page["title"], page["subtitle"]) == ("Slow Suppers", None)
    assert (await outside.get(f"/api/sources/{book}")).json()["isbndb_title"] is None


async def test_one_dismissed_isnt_suggested_again(mo, ad, client, adb) -> None:
    book = await _book(mo, "Rosa's Baking")
    await _record(adb, book, "The Baking Almanac")
    await ad.post("/api/suggestions/titles")
    (found,) = await _queue(mo)
    assert found["title"]["proposed"] == "The Baking Almanac"
    assert (await mo.post(f"/api/suggestions/{found['id']}/dismiss", json={})).status_code == 200
    await ad.post("/api/suggestions/titles")
    assert await _queue(mo) == []
    assert (await client.get(f"/api/sources/{book}")).json()["isbndb_title"] is None


async def test_one_whose_title_changed_since_can_only_be_dismissed(mo, ad, adb) -> None:
    book = await _book(mo, "Rosa's Baking")
    await _record(adb, book, "The Baking Almanac")
    await ad.post("/api/suggestions/titles")
    (found,) = await _queue(mo)
    await adb.execute(text("UPDATE isbndb_records SET title = 'The Cake Almanac'"))
    r = await mo.post(f"/api/suggestions/{found['id']}/accept", json={})
    assert r.status_code == 409 and "ISBNdb's title has changed" in r.json()["detail"]
    await adb.execute(text("UPDATE sources SET title = 'Rosa Bakes' WHERE id = :b"), {"b": book})
    (found,) = await _queue(mo)
    assert (found["title"]["unchanged"], found["actionable"]) == (False, False)
    # Looked at again, it's made again as it now reads, and can be accepted.
    await ad.post("/api/suggestions/titles")
    (again,) = await _queue(mo)
    assert again["id"] != found["id"]
    assert (again["title"]["was"], again["title"]["proposed"], again["actionable"]) == (
        "Rosa Bakes",
        "The Cake Almanac",
        True,
    )
    # And one a person's title has made moot goes.
    await mo.put(f"/api/sources/{book}", json={"title": "Rosa's Bakes", "credits": []})
    await ad.post("/api/suggestions/titles")
    assert await _queue(mo) == []


async def test_a_new_title_from_isbndb_clears_the_acceptance(
    people, client, adb, openlib, ib
) -> None:
    ada = await people("ada", admin=True)
    # Open Library's is "Love Is a Pink Cake", with a subtitle.
    ib.add(PINK_CAKE, title_long="Love Is a Pink Cake More Bakes")
    book = await open_librarys_book(ada, ib, adb, PINK_CAKE)
    # Suggested as it was asked about, with nothing pressed.
    (found,) = await _queue(ada)
    assert found["title"]["proposed"] == "Love Is a Pink Cake: More Bakes"
    assert (await ada.post(f"/api/suggestions/{found['id']}/accept", json={})).status_code == 200
    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["isbndb_title"], page["isbndb_subtitle"]) == ("Love Is a Pink Cake", "More Bakes")

    # Asked again, ISBNdb names it otherwise: that wasn't what was accepted.
    ib.add(PINK_CAKE, title_long="Love Is a Pink Cake Bakes for All")
    assert (await ada.post("/api/covers/isbndb")).status_code == 200
    assert await adb.scalar(text("SELECT title_accepted FROM isbndb_records")) is False
    assert (await client.get(f"/api/sources/{book}")).json()["isbndb_title"] is None
    (again,) = await _queue(ada)
    assert again["title"]["proposed"] == "Love Is a Pink Cake: Bakes for All"


async def test_forgetting_isbndb_takes_its_suggestions(mo, ad, adb) -> None:
    for title, theirs in (("Rosa's Baking", "The Baking Almanac"), ("Soup Days", "Soup")):
        await _record(adb, await _book(mo, title), theirs)
    await ad.post("/api/suggestions/titles")
    dismissed, _ = await _queue(mo)
    await mo.post(f"/api/suggestions/{dismissed['id']}/dismiss", json={})
    # Decided or not: each holds ISBNdb's title.
    assert await isbndb.forget(adb) == 2
    left = await adb.scalar(text("SELECT count(*) FROM suggestions WHERE kind = 'isbndb_title'"))
    assert left == 0


# Beside its recipes


async def test_named_so_beside_its_recipes(ad, client, outside, adb) -> None:  # noqa: F811
    book = await _book(ad, "supper in")
    edition = await _record(adb, book, "Supper In", "Twelve Quiet Meals")
    made = await ad.post(
        f"/api/sources/{book}/recipes",
        json={
            "title": "Quiet Soup",
            "editions": [{"edition_id": edition, "page": "4"}],
            "ingredients": ["Leek", "Onion"],
        },
    )
    assert made.status_code in (200, 201), made.text
    recipe = made.json()["id"]
    leek = str(await adb.scalar(text("SELECT id FROM ingredients WHERE name = 'Leek'")))
    onion = str(await adb.scalar(text("SELECT id FROM ingredients WHERE name = 'Onion'")))
    swap = await ad.post(
        "/api/substitutions",
        json={
            "instead_of": {"ingredient_id": leek},
            "use": {"ingredient_id": onion},
            "source_edition_id": edition,
        },
    )
    assert swap.status_code == 201, swap.text

    async def named(who) -> list[str]:
        page = (await who.get(f"/api/recipes/{recipe}")).json()
        hits = (await who.get("/api/search", params={"q": "Quiet Soup"})).json()["recipes"]
        used = (await who.get(f"/api/ingredients/{leek}")).json()
        return [
            page["source"]["title"],
            hits[0]["source_title"],
            used["recipes"][0]["source_title"],
            used["swaps"][0]["source"]["source_title"],
        ]

    # Without its subtitle, as ours is named there.
    assert await named(client) == ["Supper In"] * 4
    assert await named(outside) == ["supper in"] * 4


# Keeping ours on purpose


async def test_a_moderator_keeps_our_title_and_lets_isbndbs_back(
    mo,
    people,
    client,
    outside,  # noqa: F811
    adb,
) -> None:
    # The same letters, so ISBNdb's is shown: worse, here.
    book = await _book(mo, "Supper et Soup")
    await _record(adb, book, "Supper Et Soup")
    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["isbndb_title"], page["title_kept"]) == ("Supper Et Soup", False)

    cook = await people("cook")
    r = await cook.put(f"/api/sources/{book}/title-kept", json={"kept": True})
    assert r.status_code == 403
    assert (await mo.put(f"/api/sources/{book}/title-kept", json={"kept": True})).status_code == 204
    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["title"], page["isbndb_title"], page["title_kept"]) == (
        "Supper et Soup",
        None,
        True,
    )
    # Offered back to the site's pages; to a program, nothing of ISBNdb's.
    assert page["isbndb_held_back"] == "Supper Et Soup"
    assert (await outside.get(f"/api/sources/{book}")).json()["isbndb_held_back"] is None

    assert (
        await mo.put(f"/api/sources/{book}/title-kept", json={"kept": False})
    ).status_code == 204
    page = (await client.get(f"/api/sources/{book}")).json()
    assert (page["isbndb_title"], page["isbndb_held_back"]) == ("Supper Et Soup", None)


async def test_keeping_ours_takes_its_suggestion_and_letting_go_brings_it_back(mo, adb) -> None:
    book = await _book(mo, "Rosa's Baking")
    await _record(adb, book, "The Baking Almanac")
    await mo.put(f"/api/sources/{book}/title-kept", json={"kept": False})
    assert len(await _queue(mo)) == 1
    await mo.put(f"/api/sources/{book}/title-kept", json={"kept": True})
    assert await _queue(mo) == []
    await mo.put(f"/api/sources/{book}/title-kept", json={"kept": False})
    assert len(await _queue(mo)) == 1
