"""ISBNdb's synopsis, page count, binding and language on a book's page,
for the site's own pages only (isbndb.py, isbndb_titles.py, migration
0098). *Ray, 2026-12-08: the synopsis "Show it, pages only"; pages,
binding and language too.* The text is made up."""

import io
import zipfile

import pytest
from sqlalchemy import text

from fake_openlibrary import PINK_CAKE
from openlarder import isbndb
from test_dumps import store  # noqa: F401  (the fixture, fed to a test below)
from test_isbndb import outside  # noqa: F401  (the fixture)

# Its synopsis, as plain text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Bakes for every day.", "Bakes for every day."),
        # Its HTML: a break or a paragraph begins a new paragraph; b and i go.
        (
            "<p>Bakes for <b>every</b> day.</p><p>And <i>more</i>.</p>",
            "Bakes for every day.\n\nAnd more.",
        ),
        ("One.<br/>Two.<br>Three.", "One.\n\nTwo.\n\nThree."),
        # A list's items, a line each, together.
        (
            "Inside:<ul><li>Cakes</li><li>Pies</li></ul>And more.",
            "Inside:\n\n• Cakes\n• Pies\n\nAnd more.",
        ),
        ("Salt &amp; pepper", "Salt & pepper"),
        # Quoted, with where it came from after it: both go.
        ('"Bakes for every day"-- Provided by publisher.', "Bakes for every day"),
        ('"Bakes for every day"--Back cover.', "Bakes for every day"),
        ('"Bakes for every day."--', "Bakes for every day."),
        ('"Bakes that say "yes.""--Amazon.com', 'Bakes that say "yes."'),
        # Unquoted, a note it names.
        ("Bakes for every day. -- adapted from Amazon.com info", "Bakes for every day."),
        # Quotes that aren't round the whole stay.
        ('"Lovely," says a baker. "Truly."', '"Lovely," says a baker. "Truly."'),
        # A quote alone on its line, with no word in it.
        ('"<br><br>"Lovely."<br><br>"', '"Lovely."'),
        ("", None),
        ("<p> </p>", None),
        (None, None),
    ],
)
def test_its_synopsis_as_plain_text(raw, expected) -> None:
    assert isbndb.synopsis(raw) == expected


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("eng", None),
        ("en_US", None),
        ("fre", "French"),
        ("fr", "French"),
        ("FR-ca", "French"),
        ("ger", "German"),
        ("jpn", "Japanese"),
        ("xyz", None),
        (None, None),
    ],
)
def test_a_languages_name(code, name) -> None:
    assert isbndb.language_name(code) == name


# On the site's pages only


async def test_shown_on_the_sites_pages_only(people, client, outside, adb, openlib, ib) -> None:  # noqa: F811
    mo = await people("mo", role="moderator")
    ib.add(
        PINK_CAKE,
        synopsis="<p>Bakes for <i>every</i> day.</p><p>And more.</p>",
        language="fre",
        pages=1240,
        binding="Paperback",
    )
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]

    page = (await client.get(f"/api/sources/{book}")).json()
    assert page["isbndb_synopsis"] == "Bakes for every day.\n\nAnd more."
    (edition,) = page["editions"]
    assert (edition["isbndb_pages"], edition["isbndb_binding"], edition["isbndb_language"]) == (
        1240,
        "Paperback",
        "French",
    )

    theirs = (await outside.get(f"/api/sources/{book}")).json()
    assert theirs["isbndb_synopsis"] is None
    (edition,) = theirs["editions"]
    assert (edition["isbndb_pages"], edition["isbndb_binding"], edition["isbndb_language"]) == (
        None,
        None,
        None,
    )


async def test_english_isnt_said(people, client, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(PINK_CAKE, language="eng")
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    (edition,) = (await client.get(f"/api/sources/{book}")).json()["editions"]
    assert edition["isbndb_language"] is None
    assert (edition["isbndb_pages"], edition["isbndb_binding"]) == (240, "Hardcover")


async def test_a_dump_has_none_of_it(store, people, adb) -> None:  # noqa: F811
    ada = await people("ada", admin=True)
    book = (
        await ada.post("/api/sources/manual", json={"title": "Greens", "authors": ["Yo"]})
    ).json()["id"]
    edition = await adb.scalar(text("SELECT id FROM editions WHERE source_id = :s"), {"s": book})
    await adb.execute(
        text(
            "INSERT INTO isbndb_records"
            " (edition_id, found, title, synopsis, language, binding, authors)"
            " VALUES (:e, true, 'Greens', 'Secret synopsis', 'fre', 'Secret binding', '{}')"
        ),
        {"e": edition},
    )
    assert (await ada.post("/api/admin/dumps")).status_code == 200
    for content in store.files.values():
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for inner in z.namelist():
                assert "Secret" not in z.read(inner).decode("utf-8"), inner


async def test_forgetting_takes_it(people, client, adb, openlib, ib) -> None:
    mo = await people("mo", role="moderator")
    ib.add(PINK_CAKE, synopsis="Bakes for every day.")
    book = (await mo.post("/api/sources", json={"isbn": PINK_CAKE})).json()["id"]
    assert (await client.get(f"/api/sources/{book}")).json()["isbndb_synopsis"]
    await isbndb.forget(adb)
    page = (await client.get(f"/api/sources/{book}")).json()
    assert page["isbndb_synopsis"] is None
    assert page["editions"][0]["isbndb_pages"] is None
