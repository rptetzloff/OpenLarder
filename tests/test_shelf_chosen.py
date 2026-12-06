"""Books ticked in a list, put on a shelf at once (routers/shelf.py, POST
/api/shelf/chosen). *Ray, 2026-12-06: "tick books in lists"; one choice of
have or want a batch.*"""

from sqlalchemy import text

from test_shelf import _book, _mine, _on

PATH = "/api/shelf/chosen"


async def _shelf(who) -> dict[str, str]:
    return {title: state for _, title, state in await _mine(who)}


async def test_ticked_books_go_on_at_once(people, client, adb) -> None:
    mo, ann, bo = await people("mo", role="moderator"), await people("ann"), await people("bo")
    plenty, _ = await _book(mo, adb, "Plenty")
    jolene, _ = await _book(mo, adb, "Jolene")
    salt, _ = await _book(mo, adb, "Salt")
    site = await adb.scalar(
        text(
            "INSERT INTO sources (title, kind, host) VALUES ('Smitten', 'website', 'smitten.com')"
            " RETURNING id"
        )
    )
    box = (
        await bo.post("/api/sources/family", json={"title": "Bo's Box", "acknowledged": True})
    ).json()["id"]
    # A book of Bo's waiting for review: Ann can't see it.
    waiting = await adb.scalar(
        text(
            "INSERT INTO sources (title, kind, review, created_by)"
            " SELECT 'Waiting', 'book', 'pending', id FROM users WHERE display_name = 'bo'"
            " RETURNING id"
        )
    )
    await adb.commit()

    await _on(ann, salt)
    out = await ann.post(
        PATH,
        json={
            "sources": [plenty, jolene, plenty, salt, str(site), box, str(waiting)],
            "state": "want",
        },
    )
    assert out.status_code == 200, out.text
    # Plenty once; Salt had already stays had; the website and Bo's private
    # box, and his book waiting for review, are left alone.
    assert {k: out.json()[k] for k in ("added", "already", "skipped", "shelf_name")} == {
        "added": 2,
        "already": 1,
        "skipped": 3,
        "shelf_name": "My shelf",
    }
    assert await _shelf(ann) == {"Jolene": "want", "Plenty": "want", "Salt": "have"}
    # Then had, the want list's two moved over.
    had = (await ann.post(PATH, json={"sources": [plenty, jolene]})).json()
    assert (had["added"], had["already"], had["skipped"]) == (2, 0, 0)
    assert set((await _shelf(ann)).values()) == {"have"}
    # Nobody else's shelf; and signed in only.
    assert await _shelf(bo) == {}
    assert (await client.post(PATH, json={"sources": [plenty]})).status_code == 401
    assert (await ann.post(PATH, json={"sources": []})).status_code == 422
