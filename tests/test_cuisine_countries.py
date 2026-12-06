"""A cuisine's countries (migration 0087; routers/tags.py): where its books go
on a map of someone's cookbooks. *Ray, 2026-12-06: each cuisine names its
countries, set by moderators; a regional one several.*"""

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from fake_broker import _sign_in, make_admins
from openlarder.countries import COUNTRIES

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "countries.py"


async def _cuisines(client) -> dict[str, list[str]]:
    found = (await client.get("/api/cuisines")).json()
    return {c["name"]: [k["code"] for k in c["countries"]] for c in found}


async def test_the_cuisines_begin_with_their_countries(client) -> None:
    """Ray chose the two regional lists; the rest are one country each."""
    cuisines = await _cuisines(client)
    assert cuisines["Italian"] == ["IT"]
    assert cuisines["American"] == ["US"]
    assert cuisines["Korean"] == ["KR"]
    # A to Z by the country's name, as the list has them.
    assert cuisines["Mediterranean"] == [
        "HR", "CY", "FR", "GR", "IT", "LB", "MT", "MA", "ES", "TN", "TR"
    ]  # fmt: skip
    assert sorted(cuisines["Middle Eastern"]) == sorted(
        [
            "LB",
            "SY",
            "IL",
            "PS",
            "JO",
            "IQ",
            "IR",
            "TR",
            "SA",
            "YE",
            "OM",
            "AE",
            "QA",
            "BH",
            "KW",
            "EG",
        ]
    )
    # Every one of the fourteen has some.
    assert len(cuisines) >= 14 and all(cuisines.values())


async def test_the_countries_are_natural_earths(client) -> None:
    listed = (await client.get("/api/countries")).json()
    assert len(listed) == len(COUNTRIES) == 237
    names = [c["name"] for c in listed]
    assert names == sorted(names, key=str.casefold)
    codes = {c["code"]: c["name"] for c in listed}
    # Small ones with cuisines of their own, which the coarsest map leaves out.
    assert {"SG", "MT", "HK", "BH"} <= codes.keys()
    assert codes["US"] == "United States" and codes["AU"] == "Australia"
    assert (codes["KR"], codes["KP"], codes["CN"]) == ("South Korea", "North Korea", "China")


@pytest.fixture
async def moderator(client, broker, adb):
    await _sign_in(client, broker)
    await adb.execute(make_admins())
    return client


async def test_a_moderator_sets_a_cuisines_countries(moderator, client) -> None:
    korean = next(c for c in (await client.get("/api/cuisines")).json() if c["name"] == "Korean")
    path = f"/api/cuisines/{korean['id']}/countries"
    # Lower case, twice over, in any order: kept once each, A to Z by name.
    set_ = await moderator.put(path, json={"countries": ["kr", "KP", "KR"]})
    assert set_.status_code == 200, set_.text
    assert [c["name"] for c in set_.json()["countries"]] == ["North Korea", "South Korea"]
    assert (await _cuisines(client))["Korean"] == ["KP", "KR"]
    # One that isn't a country: nothing changes.
    wrong = await moderator.put(path, json={"countries": ["KR", "ZZ"]})
    assert wrong.status_code == 422 and "ZZ" in wrong.json()["detail"]
    assert (await _cuisines(client))["Korean"] == ["KP", "KR"]
    # None: off the map.
    assert (await moderator.put(path, json={"countries": []})).json()["countries"] == []


async def test_only_a_cuisine_has_countries(moderator, client) -> None:
    vegan = next(t for t in (await client.get("/api/tags")).json() if t["name"] == "Vegan")
    put = await moderator.put(f"/api/cuisines/{vegan['id']}/countries", json={"countries": ["IT"]})
    assert put.status_code == 404


async def test_someone_not_a_moderator_cannot(client, broker) -> None:
    await _sign_in(client, broker)
    thai = next(c for c in (await client.get("/api/cuisines")).json() if c["name"] == "Thai")
    put = await client.put(f"/api/cuisines/{thai['id']}/countries", json={"countries": ["LA"]})
    assert put.status_code == 403
    assert (await _cuisines(client))["Thai"] == ["TH"]


@pytest.mark.parametrize(
    ("kind", "countries"),
    [
        ("diet", "{IT}"),  # only a cuisine
        ("cuisine", "{it}"),  # a code, in capitals
        ("cuisine", "{ITA}"),
        ("cuisine", "{IT,''}"),
    ],
)
async def test_the_database_refuses_what_isnt_a_cuisines_codes(adb, kind, countries) -> None:
    with pytest.raises(sa.exc.IntegrityError):
        async with adb.begin_nested():
            await adb.execute(
                text("INSERT INTO tags (kind, name, countries) VALUES (:k, 'Test', :c)"),
                {"k": kind, "c": countries},
            )


def test_the_script_names_a_shared_code_by_its_own_country() -> None:
    """Australia shares AU with two territories drawn as part of it."""
    spec = importlib.util.spec_from_file_location("countries_script", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    feature = lambda name, own, code, english=None: {  # noqa: E731
        "properties": {
            "NAME_LONG": name,
            "NAME_EN": english or name,
            "ISO_A2": own,
            "ISO_A2_EH": code,
        }
    }
    found = script.countries(
        [
            feature("Indian Ocean Territories", "-99", "AU"),
            feature("Australia", "AU", "AU"),
            feature("Ashmore and Cartier Islands", "-99", "AU"),
            feature("France", "-99", "FR"),
            feature("Somaliland", "-99", "-99"),
            # The shorter name, not one abbreviated.
            feature("Dem. Rep. Korea", "KP", "KP", "North Korea"),
            feature("China", "CN", "CN", "People's Republic of China"),
        ]
    )
    assert found == {"AU": "Australia", "CN": "China", "FR": "France", "KP": "North Korea"}


async def test_the_history_has_a_moderators_change_and_not_the_seed(moderator, client, adb) -> None:
    """The fourteen cuisines' starting countries are nobody's edit; a
    moderator's change after is theirs, as any change to the catalog is."""
    seeded = await adb.scalar(text("SELECT count(*) FROM revisions WHERE table_name = 'tags'"))
    assert seeded == 0
    thai = next(c for c in (await client.get("/api/cuisines")).json() if c["name"] == "Thai")
    put = await moderator.put(
        f"/api/cuisines/{thai['id']}/countries", json={"countries": ["TH", "LA"]}
    )
    assert put.status_code == 200, put.text
    rows = (
        await adb.execute(
            text(
                "SELECT r.changes, r.user_id IS NOT NULL AS by_someone FROM revisions r"
                " WHERE r.table_name = 'tags'"
            )
        )
    ).all()
    assert [(r.changes, r.by_someone) for r in rows] == [
        ({"countries": [["TH"], ["LA", "TH"]]}, True)
    ]
