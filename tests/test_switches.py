"""Switching the public API and the data dumps off and on (switches.py,
routers/switches.py, migration 0094). *Ray, 2026-12-08.*"""

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from fake_broker import _sign_in
from openlarder import dumps, switches
from openlarder.main import app
from test_dumps import store  # noqa: F401  (the fixture, fed to tests below)


@pytest.fixture
async def outside(configure):
    """A program, not the site's pages: no Sec-Fetch-Site."""
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        yield c


async def _switch(admin, key: str, enabled: bool) -> list[dict]:
    r = await admin.put(f"/api/admin/switches/{key}", json={"enabled": enabled})
    assert r.status_code == 200, r.text
    return r.json()


# Who may switch


async def test_both_start_on_and_only_an_administrator_switches(people, client) -> None:
    ann, mo = await people("ann", admin=True), await people("mo", role="moderator")
    listed = (await ann.get("/api/admin/switches")).json()
    assert [(s["key"], s["label"], s["enabled"], s["updated_by"]) for s in listed] == [
        ("api", "Public API", True, None),
        ("dumps", "Data dumps", True, None),
    ]
    assert (await mo.get("/api/admin/switches")).status_code == 403
    r = await mo.put("/api/admin/switches/api", json={"enabled": False})
    assert r.status_code == 403
    assert (await client.put("/api/admin/switches/api", json={"enabled": False})).status_code in (
        401,
        403,
    )
    assert (await ann.put("/api/admin/switches/ads", json={"enabled": False})).status_code == 422
    after = await _switch(ann, "api", False)
    assert [(s["key"], s["enabled"], s["updated_by"]) for s in after] == [
        ("api", False, "ann"),
        ("dumps", True, None),
    ]
    site = (await client.get("/api/site")).json()
    assert (site["api"], site["dumps"]) == (False, True)


async def test_the_database_refuses_a_switch_it_doesnt_know(adb) -> None:
    with pytest.raises(IntegrityError, match="ck_site_switches_key_known"):
        async with adb.begin_nested():
            await adb.execute(text("INSERT INTO site_switches (key, label) VALUES ('ads', 'Ads')"))
    with pytest.raises(IntegrityError, match="ck_site_switches_label_not_empty"):
        async with adb.begin_nested():
            await adb.execute(text("UPDATE site_switches SET label = '' WHERE key = 'api'"))


# The API


async def test_the_api_off_refuses_programs_and_not_the_pages(people, outside, client) -> None:
    ann = await people("ann", admin=True)
    assert (await outside.get("/api/tags")).status_code == 200
    await _switch(ann, "api", False)
    refused = await outside.get("/api/tags")
    assert refused.status_code == 403
    assert refused.json()["detail"] == "OpenLarder's public API is switched off for now."
    assert refused.headers["cache-control"] == "no-store"
    # The site's pages read the same API, and go on.
    assert (await client.get("/api/tags")).status_code == 200
    assert (await ann.get("/api/tags")).status_code == 200
    # And it's seen, refused, on API usage.
    [caller] = (await ann.get("/api/admin/api-usage")).json()["callers"]
    assert caller["refused"] >= 1
    await _switch(ann, "api", True)
    assert (await outside.get("/api/tags")).status_code == 200


async def test_a_key_is_refused_too_and_not_marked_used(
    people, outside, client, broker, adb
) -> None:
    await _sign_in(client, broker)
    key = (await client.post("/api/account/keys", json={"name": "Planner"})).json()["key"]
    ann = await people("ann", admin=True)
    await _switch(ann, "api", False)
    r = await outside.get("/api/tags", headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 403
    assert await adb.scalar(text("SELECT last_used_at FROM api_keys")) is None
    # A key that isn't one is still told so.
    r = await outside.get("/api/tags", headers={"Authorization": "Bearer ol_nothing"})
    assert r.status_code == 401
    await _switch(ann, "api", True)
    r = await outside.get("/api/tags", headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200


async def test_the_docs_say_when_its_off(people, outside) -> None:
    ann = await people("ann", admin=True)
    on = await outside.get("/api/docs")
    assert on.status_code == 200 and "swagger-ui" in on.text
    await _switch(ann, "api", False)
    off = await outside.get("/api/docs")
    assert off.status_code == 200
    assert "<h1>OpenLarder's API is switched off</h1>" in off.text
    assert "swagger-ui" not in off.text
    assert off.headers["cache-control"] == "no-store"


async def test_another_process_sees_a_switch_within_ten_seconds(people, outside, adb) -> None:
    """A switch made elsewhere (another worker) is read again once what's
    kept is ten seconds old."""
    assert (await outside.get("/api/tags")).status_code == 200
    await adb.execute(text("UPDATE site_switches SET enabled = false WHERE key = 'api'"))
    await adb.commit()
    # Still kept here.
    assert (await outside.get("/api/tags")).status_code == 200
    kept_at, states = switches._kept
    switches._kept = (kept_at - switches.TTL - 1, states)
    assert (await outside.get("/api/tags")).status_code == 403


# The dumps


async def test_the_dumps_off_lists_none_and_builds_none(store, people, client) -> None:  # noqa: F811
    ann = await people("ann", admin=True)
    assert (await ann.post("/api/admin/dumps")).status_code == 200
    listed = (await client.get("/api/dumps")).json()
    assert listed["available"] and listed["latest"] and not listed["switched_off"]

    await _switch(ann, "dumps", False)
    listed = (await client.get("/api/dumps")).json()
    assert (listed["available"], listed["switched_off"], listed["latest"], listed["older"]) == (
        False,
        True,
        None,
        [],
    )
    refused = await ann.post("/api/admin/dumps")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Data dumps are switched off. Switch them on first."
    files = len(store.files)

    # Back on: what was built is listed again, nothing was deleted.
    await _switch(ann, "dumps", True)
    assert (await client.get("/api/dumps")).json()["latest"] is not None
    assert len(store.files) == files


async def test_the_week_builds_none_while_off_and_still_prunes(
    people, adb, monkeypatch, configure
) -> None:
    calls = []

    async def due(session):
        return True

    async def build(session, settings):
        calls.append("build")

    async def prune(session, settings):
        calls.append("prune")

    monkeypatch.setattr(dumps, "due", due)
    monkeypatch.setattr(dumps, "build", build)
    monkeypatch.setattr(dumps, "prune", prune)
    settings = object()
    await dumps.weekly(adb, settings)
    assert calls == ["build", "prune"]
    ann = await people("ann", admin=True)
    await _switch(ann, "dumps", False)
    calls.clear()
    await dumps.weekly(adb, settings)
    assert calls == ["prune"]


# The history


async def test_a_switch_is_in_the_history_and_only_an_admin_undoes_it(people, client) -> None:
    ann, mo = await people("ann", admin=True), await people("mo", role="moderator")
    await _switch(ann, "dumps", False)
    [change] = [
        c
        for c in (await mo.get("/api/changes")).json()
        if any(e["table"] == "site_switches" for e in c["entries"])
    ]
    assert change["by"] == "ann"
    [entry] = change["entries"]
    assert (entry["what"], entry["action"], entry["name"]) == ("switch", "changed", "Data dumps")
    assert [(f["field"], f["before"], f["after"]) for f in entry["fields"]] == [
        ("enabled", True, False)
    ]

    refused = await mo.post(f"/api/changes/{change['id']}/revert")
    assert refused.status_code == 403
    assert refused.json()["detail"] == (
        "Only an administrator can undo switching the API or the dumps."
    )
    assert (await client.get("/api/site")).json()["dumps"] is False
    switched_at = (await ann.get("/api/admin/switches")).json()[1]["updated_at"]
    undone = await ann.post(f"/api/changes/{change['id']}/revert")
    assert undone.status_code == 200, undone.text
    # Read again at once, not ten seconds later.
    assert (await client.get("/api/site")).json()["dumps"] is True
    # On since the undo, not since it was switched off.
    [_, dumps_now] = (await ann.get("/api/admin/switches")).json()
    assert (dumps_now["enabled"], dumps_now["updated_by"]) == (True, None)
    assert dumps_now["updated_at"] > switched_at


async def test_switching_to_what_it_is_changes_nothing(people, client) -> None:
    ann, mo = await people("ann", admin=True), await people("mo", role="moderator")
    after = await _switch(ann, "api", True)
    assert after[0]["updated_by"] is None
    changes = (await mo.get("/api/changes")).json()
    assert not any(e["table"] == "site_switches" for c in changes for e in c["entries"])
