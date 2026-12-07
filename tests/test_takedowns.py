"""Takedown requests: the form, and the administrators' page
(routers/takedowns.py). *Ray, 2026-12-06: "just have an admin page/form
for it".*"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from openlarder.routers import takedowns

ASKED = {
    "kind": "takedown",
    "work": "The cover photograph of  my book,\n which I took.",
    "pages": "https://openlarder.com/sources/1\n  https://openlarder.com/sources/2 ",
    "name": "Pat Photographer",
    "email": "pat@example.com",
    "good_faith": True,
}


async def test_anyone_asks_and_an_administrator_decides(people, client) -> None:
    ad, mo, ann = (
        await people("ad", role="admin"),
        await people("mo", role="moderator"),
        await people("ann"),
    )
    assert (await client.post("/api/takedowns", json=ASKED)).status_code == 201
    mistake = {**ASKED, "kind": "mistake", "work": "I added it; the publisher allows it."}
    assert (await ann.post("/api/takedowns", json=mistake)).status_code == 201

    # A name and an email: administrators only.
    for who in (client, ann, mo):
        assert (await who.get("/api/admin/takedowns")).status_code in (401, 403)
    page = (await ad.get("/api/admin/takedowns")).json()
    assert page["counts"] == {"open": 2}
    first, second = page["requests"]
    assert (first["kind"], first["work"], first["pages"], first["by"]) == (
        "takedown",
        "The cover photograph of my book,\nwhich I took.",
        "https://openlarder.com/sources/1\nhttps://openlarder.com/sources/2",
        None,
    )
    assert (first["name"], first["email"]) == ("Pat Photographer", "pat@example.com")
    assert (second["kind"], second["by"]) == ("mistake", "ann")

    path = f"/api/admin/takedowns/{first['id']}"
    assert (await mo.post(path, json={"action": "done"})).status_code == 403
    r = await ad.post(path, json={"action": "done", "note": " Cover set to   the drawn one. "})
    assert r.status_code == 204
    done = (await ad.get("/api/admin/takedowns", params={"state": "done"})).json()["requests"]
    assert [(d["status"], d["resolution"]) for d in done] == [
        ("done", "Cover set to the drawn one.")
    ]
    # Decided once.
    assert (await ad.post(path, json={"action": "declined"})).status_code == 404
    r = await ad.post(f"/api/admin/takedowns/{second['id']}", json={"action": "declined"})
    assert r.status_code == 204
    assert (await ad.get("/api/admin/takedowns")).json()["counts"] == {
        "done": 1,
        "declined": 1,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"good_faith": False},
        {"good_faith": None},
        {"email": "not an address"},
        {"name": ""},
        {"pages": ""},
        {"kind": "complaint"},
    ],
)
async def test_a_request_needs_what_the_terms_ask(client, adb, change) -> None:
    assert (await client.post("/api/takedowns", json={**ASKED, **change})).status_code == 422
    assert await adb.scalar(text("SELECT count(*) FROM takedown_requests")) == 0


async def test_only_spaces_isnt_enough(client, adb) -> None:
    r = await client.post("/api/takedowns", json={**ASKED, "work": "   \n  "})
    assert r.status_code == 422
    assert await adb.scalar(text("SELECT count(*) FROM takedown_requests")) == 0


async def test_a_bot_is_thanked_and_nothing_kept(client, adb) -> None:
    r = await client.post("/api/takedowns", json={**ASKED, "website": "http://spam.example"})
    assert r.status_code == 201
    assert await adb.scalar(text("SELECT count(*) FROM takedown_requests")) == 0


async def test_requests_are_limited_per_day(client, monkeypatch) -> None:
    monkeypatch.setattr(takedowns, "ANONYMOUS_PER_DAY", 2)
    for _ in range(2):
        assert (await client.post("/api/takedowns", json=ASKED)).status_code == 201
    r = await client.post("/api/takedowns", json=ASKED)
    assert r.status_code == 429 and "a day" in r.json()["detail"]


async def test_the_database_refuses_an_incomplete_one(adb) -> None:
    for values in (
        "('takedown', '', 'p', 'n', 'e@x')",
        "('takedown', 'w', 'p', 'n', 'nobody')",
        "('complaint', 'w', 'p', 'n', 'e@x')",
    ):
        with pytest.raises(IntegrityError):
            async with adb.begin_nested():
                await adb.execute(
                    text(
                        "INSERT INTO takedown_requests (kind, work, pages, name, email)"
                        f" VALUES {values}"
                    )
                )
    with pytest.raises(IntegrityError):
        async with adb.begin_nested():
            await adb.execute(
                text(
                    "INSERT INTO takedown_requests (kind, work, pages, name, email, status)"
                    " VALUES ('takedown', 'w', 'p', 'n', 'e@x', 'ignored')"
                )
            )


async def test_deleting_the_account_keeps_the_request(people, adb) -> None:
    ad, ann = await people("ad", role="admin"), await people("ann")
    await ann.post("/api/takedowns", json=ASKED)
    r = await ann.post("/api/account/delete", json={"confirm": "ann"})
    assert r.status_code == 204, r.text
    page = (await ad.get("/api/admin/takedowns")).json()
    assert [(r["by"], r["email"]) for r in page["requests"]] == [(None, "pat@example.com")]
