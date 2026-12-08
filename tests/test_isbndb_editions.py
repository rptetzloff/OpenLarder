"""Printed editions ISBNdb lists that we don't have: suggested, and one
accepted added as an edition of ours with the ISBN alone
(isbndb_editions.py, migration 0099). *Ray, 2026-12-08: "Print only", and
no check against Open Library.*"""

import pytest
from sqlalchemy import text

from fake_openlibrary import PINK_CAKE
from openlarder import isbn, isbndb
from openlarder import isbndb_editions as e
from test_isbndb import outside  # noqa: F401  (the fixture)


def _isbn(n: int) -> str:
    """A valid made-up ISBN-13."""
    first12 = f"978000{n:06d}"
    return first12 + isbn._isbn13_check(first12)


HARD, SOFT, SPIRAL, EBOOK = _isbn(1), _isbn(2), _isbn(3), _isbn(4)


# Which of its other ISBNs are printed


def test_print_isbns() -> None:
    others = [
        {"isbn": HARD, "binding": "Hardcover", "relation": "format"},
        {"isbn": EBOOK, "binding": "eBook", "relation": "format"},
        {"isbn": _isbn(5), "binding": "Kindle Edition"},
        {"isbn": SOFT, "relation": "format"},
        {"isbn": HARD, "binding": "Hardcover"},
        {"isbn": "not an isbn", "binding": "Paperback"},
        {"isbn": PINK_CAKE, "binding": "Paperback"},
        # An ISBN-10, as an ISBN-13.
        {"isbn": SPIRAL[3:12] + "X", "binding": "Spiral-bound"},
        "9780000000000",
    ]
    found = isbndb.print_isbns(others, own=PINK_CAKE)
    assert found[:2] == [HARD, SOFT]
    assert EBOOK not in found and _isbn(5) not in found and PINK_CAKE not in found
    assert isbndb.print_isbns(None) == []


# Suggested, accepted, added


@pytest.fixture
async def mo(people):
    return await people("mo", role="moderator")


@pytest.fixture
async def ad(people):
    return await people("ad", admin=True)


async def _queue(who, **params):
    listed = await who.get("/api/suggestions", params={"kind": e.KIND, **params})
    assert listed.status_code == 200, listed.text
    return listed.json()["suggestions"]


async def _pink_cake(mo, ib, others):
    ib.add(PINK_CAKE, other_isbns=others)
    made = await mo.post("/api/sources", json={"isbn": PINK_CAKE})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_suggested_as_it_is_asked_and_added_once_accepted(
    mo,
    ib,
    openlib,
    outside,  # noqa: F811
    adb,
) -> None:
    book = await _pink_cake(
        mo,
        ib,
        [
            {"isbn": HARD, "binding": "Hardcover"},
            {"isbn": EBOOK, "binding": "eBook"},
        ],
    )
    (one,) = await _queue(mo)
    assert one["edition"] == {
        "source_id": book,
        "isbn13": HARD,
        "book": "Love Is a Pink Cake",
        "exists": True,
        "missing": True,
    }
    assert one["actionable"]
    ib.add(HARD, title="Pink Cake", publisher="Harbour Press")
    accepted = await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    assert accepted.status_code == 200, accepted.text

    # An edition of ours, with the ISBN alone: a program sees it.
    editions = (await outside.get(f"/api/sources/{book}")).json()["editions"]
    added = next(x for x in editions if x["isbn13"] == HARD)
    assert (added["publisher"], added["published_year"], added["open_library_url"]) == (
        None,
        None,
        None,
    )
    # And ISBNdb is asked about it.
    assert [HARD] in ib.asked
    found = await adb.scalar(
        text(
            "SELECT r.publisher FROM isbndb_records r JOIN editions x ON x.id = r.edition_id"
            " WHERE x.isbn13 = :i"
        ),
        {"i": HARD},
    )
    assert found == "Harbour Press"
    assert await _queue(mo) == []


async def test_one_here_already_isnt_suggested(mo, ib, openlib, adb) -> None:
    book = await _pink_cake(mo, ib, [{"isbn": HARD, "binding": "Hardcover"}])
    (one,) = await _queue(mo)
    # Added by hand, to another book: the suggestion goes on the next look,
    # and accepting it meanwhile is refused.
    other = (
        await mo.post("/api/sources/manual", json={"title": "Greens", "authors": ["Yo"]})
    ).json()["id"]
    await adb.execute(
        text("UPDATE editions SET isbn13 = :i WHERE source_id = :s"), {"i": HARD, "s": other}
    )
    (still,) = await _queue(mo)
    assert still["edition"]["missing"] is False and still["actionable"] is False
    refused = await mo.post(f"/api/suggestions/{one['id']}/accept", json={})
    assert refused.status_code == 409
    assert "already" in refused.json()["detail"]
    await e.sweep(adb, only=[book])
    assert await _queue(mo) == []


async def test_one_dismissed_isnt_suggested_again(mo, ad, ib, openlib) -> None:
    await _pink_cake(mo, ib, [{"isbn": HARD, "binding": "Hardcover"}])
    (one,) = await _queue(mo)
    await mo.post(f"/api/suggestions/{one['id']}/dismiss", json={})
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0
    assert await _queue(mo) == []


async def test_a_book_waiting_for_review_isnt_suggested(mo, ad, ib, openlib, adb) -> None:
    book = await _pink_cake(mo, ib, [{"isbn": HARD, "binding": "Hardcover"}])
    await adb.execute(text("DELETE FROM suggestions WHERE kind = :k"), {"k": e.KIND})
    await adb.execute(text("UPDATE sources SET review = 'pending' WHERE id = :b"), {"b": book})
    assert (await ad.post("/api/suggestions/titles")).json()["suggested"] == 0


async def test_forgetting_takes_the_suggestions_not_the_editions(mo, ib, openlib, adb) -> None:
    await _pink_cake(
        mo, ib, [{"isbn": HARD, "binding": "Hardcover"}, {"isbn": SOFT, "binding": "Paperback"}]
    )
    first, _ = await _queue(mo)
    await mo.post(f"/api/suggestions/{first['id']}/accept", json={})
    await isbndb.forget(adb)
    left = await adb.scalar(text("SELECT count(*) FROM suggestions WHERE kind = :k"), {"k": e.KIND})
    assert left == 0
    kept = await adb.scalar(
        text("SELECT count(*) FROM editions WHERE isbn13 = :i"), {"i": first["edition"]["isbn13"]}
    )
    assert kept == 1
