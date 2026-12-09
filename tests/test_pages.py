"""The pages the server fills in before the browser does (pages.py): a
recipe's and a source's get their own head, an id that names nothing is a
404, and nothing of a record someone signed out can't see is ever written.
*Ray's spec, 2026-11-11.*"""

import html
import json
import re
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from conftest import SHELL
from fake_broker import _settings, _sign_in, make_admins
from openlarder import pages
from openlarder.main import spa_response
from openlarder.routers import recipes

E = uuid.uuid4()
WEB = Path(__file__).parent.parent / "web"
GENERIC = "<title>OpenLarder</title>"


@pytest.fixture
async def admin(client, broker, adb):
    await _sign_in(client, broker)
    await adb.execute(make_admins())
    return client


async def _book(admin, title="Against All Grain", authors=("Walker, Danielle (Chef)",)):
    added = await admin.post("/api/sources/manual", json={"title": title, "authors": list(authors)})
    assert added.status_code == 200, added.text
    return added.json()["id"]


async def _recipe(admin, adb, book, title="Banana Bread", page="190", ingredients=("Egg",)):
    edition = await adb.scalar(
        text("SELECT id FROM editions WHERE source_id = :s LIMIT 1"), {"s": uuid.UUID(book)}
    )
    made = await admin.post(
        f"/api/sources/{book}/recipes",
        json={
            "title": title,
            "editions": [{"edition_id": str(edition), "page": page}],
            "ingredients": list(ingredients),
        },
    )
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _tag(page: str, pattern: str) -> list[str]:
    return re.findall(pattern, page)


def _content(page: str, key: str) -> list[str]:
    """Every content of the <meta> named or propertied so: one, if nothing
    was added twice."""
    return re.findall(rf'<meta (?:name|property)="{re.escape(key)}" content="([^"]*)" />', page)


# A recipe's page


async def test_a_recipes_page_has_its_own_head(admin, adb, client) -> None:
    book = await _book(admin)
    recipe = await _recipe(admin, adb, book, ingredients=("Egg", "Almond Flour", "Banana", "Honey"))
    response = await client.get(f"/recipes/{recipe}")
    assert response.status_code == 200
    # index.html, still: the SPA mounts as before, and is asked for again
    # after a deploy.
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert _tag(page, r"<title>(.*?)</title>") == ["Banana Bread · Against All Grain · OpenLarder"]
    said = (
        "Banana Bread is on page 190 of Against All Grain by Danielle Walker."
        " Ingredients: Egg, Almond Flour, Banana, Honey."
    )
    # In place of index.html's own tags, not beside them.
    assert _content(page, "description") == [said]
    assert _content(page, "og:description") == [said]
    assert _content(page, "og:title") == ["Banana Bread · Against All Grain · OpenLarder"]
    assert _content(page, "og:url") == [f"http://testserver/recipes/{recipe}"]
    assert _content(page, "og:type") == ["article"]
    assert _tag(page, r'<link rel="canonical" href="([^"]*)" />') == [
        f"http://testserver/recipes/{recipe}"
    ]
    assert _content(page, "robots") == []
    # The site's card image stays: no cover is OpenLarder's own to show.
    assert _content(page, "og:image") == ["https://openlarder.com/og-image.png"]


async def test_the_address_is_the_sites_public_one(admin, adb, client, configure) -> None:
    book = await _book(admin)
    recipe = await _recipe(admin, adb, book)
    settings = _settings()
    configure(settings.model_copy(update={"public_url": "https://openlarder.com"}))
    page = (await client.get(f"/recipes/{recipe}")).text
    assert _content(page, "og:url") == [f"https://openlarder.com/recipes/{recipe}"]


async def test_what_a_record_says_is_escaped(admin, adb, client) -> None:
    book = await _book(admin, title='Cakes & "Bakes"', authors=())
    recipe = await _recipe(admin, adb, book, title="<script>alert(1)</script> Pie")
    page = (await client.get(f"/recipes/{recipe}")).text
    assert "<script>alert(1)" not in page
    assert _tag(page, r"<title>(.*?)</title>") == [
        "&lt;script&gt;alert(1)&lt;/script&gt; Pie · Cakes &amp; &quot;Bakes&quot; · OpenLarder"
    ]
    assert _content(page, "description") == [
        "&lt;script&gt;alert(1)&lt;/script&gt; Pie is on page 190 of"
        " Cakes &amp; &quot;Bakes&quot;. Ingredients: Egg."
    ]


async def test_a_description_stays_under_160_characters(admin, adb, client) -> None:
    book = await _book(admin, authors=("Danielle Walker", "Simone Miller", "Rachael Bryant"))
    names = [f"Ingredient Number {n}" for n in range(1, 13)]
    recipe = await _recipe(admin, adb, book, ingredients=names)
    said = _content((await client.get(f"/recipes/{recipe}")).text, "description")[0]
    assert len(said) < 160
    # As many ingredients as fit, then how many more.
    assert said == (
        "Banana Bread is on page 190 of Against All Grain by Danielle Walker, Simone Miller"
        " and Rachael Bryant. Ingredients: Ingredient Number 1, and 11 more."
    )
    # A title too long for anything else is cut, not dropped.
    long = await _recipe(admin, adb, book, title="Very " * 38 + "Long Cake", page="2")
    said = _content((await client.get(f"/recipes/{long}")).text, "description")[0]
    assert len(said) < 160 and said.endswith("…")


async def test_a_description_counts_lines_as_the_page_does(admin, adb, client) -> None:
    """Ray's spec, 2026-11-13: "Count lines, not names." A line offering a
    choice is one ingredient on the recipe's page, which counts its lines;
    the description's names and "more" add up to the same number."""
    book = await _book(admin)
    lines = [
        "Coconut Oil or Palm Shortening",
        "Egg",
        "Honey or Maple Syrup",
        *[f"Thing {n}" for n in range(1, 7)],
    ]
    recipe = await _recipe(admin, adb, book, ingredients=lines)
    shown = (await client.get(f"/api/recipes/{recipe}")).json()
    # Nine lines, eleven names: the two choices were taken as choices.
    assert len(shown["lines"]) == 9
    assert sum(len(line["options"]) for line in shown["lines"]) == 11
    page = (await client.get(f"/recipes/{recipe}")).text
    assert _content(page, "description")[0] == (
        "Banana Bread is on page 190 of Against All Grain by Danielle Walker."
        " Ingredients: Coconut Oil, Egg, Honey, Thing 1, Thing 2, Thing 3, and 3 more."
    )
    # Everything a line names is still in the page's structured data.
    about = [thing["name"] for thing in _data(page)[0]["about"]]
    assert len(about) == 11 and "Palm Shortening" in about and "Maple Syrup" in about


async def test_a_line_with_no_name_of_its_own_is_still_counted(admin, adb, client) -> None:
    """A line matched to nothing, as an import can leave one, and a line
    matched to what an earlier line was: neither adds a name, both are
    lines, so both are among the "more"."""
    book = await _book(admin)
    recipe = await _recipe(admin, adb, book, ingredients=("Egg", "Butter"))
    shown = recipes.RecipeOut.model_validate((await client.get(f"/api/recipes/{recipe}")).json())
    egg, butter = shown.lines
    unmatched = recipes.LineOut(
        text="a pinch of something",
        options=[recipes.OptionOut(name="something", page=None, recipe=None, ingredient=None)],
    )
    said = pages.recipe_description(
        shown.model_copy(update={"lines": [egg, unmatched, butter, egg]})
    )
    assert said.endswith(" Ingredients: Egg, Butter, and 2 more.")
    # With nothing matched there is nothing to name, and no count alone.
    said = pages.recipe_description(shown.model_copy(update={"lines": [unmatched]}))
    assert said == "Banana Bread is on page 190 of Against All Grain by Danielle Walker."


async def test_where_a_recipe_is_reads_by_its_kind_of_source(admin, client) -> None:
    async def made(path, source, recipe):
        added = await admin.post(path, json=source)
        assert added.status_code == 200, added.text
        new = await admin.post(f"/api/sources/{added.json()['id']}/recipes", json=recipe)
        assert new.status_code == 201, new.text
        page = (await client.get(f"/recipes/{new.json()['id']}")).text
        return _content(page, "description")[0]

    assert (
        await made(
            "/api/sources/websites",
            {"address": "https://example.com/", "name": "Example Kitchen"},
            {
                "title": "Rhubarb Galette",
                "web_address": "https://example.com/rhubarb-galette",
                "ingredients": ["Rhubarb"],
            },
        )
        == "Rhubarb Galette is from Example Kitchen. Ingredients: Rhubarb."
    )
    assert (
        await made(
            "/api/sources/periodicals",
            {"kind": "magazine", "title": "Kitchen Monthly"},
            {"title": "Plum Torte", "issue": "2024-05-01", "issue_page": "42", "ingredients": []},
        )
        == "Plum Torte is in Kitchen Monthly, May 1, 2024, page 42."
    )
    assert (
        await made(
            "/api/sources/shows",
            {"kind": "tv_show", "title": "Salt and Time"},
            {
                "title": "Buttermilk Chicken",
                "episode": {"season": 1, "number": 2, "title": "Salt", "at": "12:34"},
                "ingredients": ["Chicken"],
            },
        )
        == "Buttermilk Chicken is from Salt and Time, Season 1, episode 2, “Salt”."
        " Ingredients: Chicken."
    )


async def test_a_name_that_ends_in_its_own_full_stop_ends_the_sentence(admin, adb, client) -> None:
    """ "by Time Inc.", not "by Time Inc.."; and a catalogue's full stop on
    a name isn't shown at all (author_names.display_name)."""
    book = await _book(admin, authors=("Culinary Institute of America.", "Time Inc."))
    recipe = await _recipe(admin, adb, book)
    page = (await client.get(f"/sources/{book}")).text
    assert _content(page, "description") == [
        "Against All Grain, a book by Culinary Institute of America and Time Inc."
        " 1 recipe indexed, with where to find it and its ingredients."
    ]
    assert ">Time Inc.</a></p>" in _body(page) and "Inc.</a>." not in _body(page)
    page = (await client.get(f"/recipes/{recipe}")).text
    assert _content(page, "description") == [
        "Banana Bread is on page 190 of Against All Grain by Culinary Institute of America"
        " and Time Inc. Ingredients: Egg."
    ]
    assert ">Time Inc.</a></p>" in _body(page) and ".." not in _content(page, "description")[0]


# A source's page


async def test_a_sources_page_has_its_own_head(admin, adb, client) -> None:
    book = await _book(admin)
    await _recipe(admin, adb, book)
    await _recipe(admin, adb, book, title="Granola", page="12")
    page = (await client.get(f"/sources/{book}")).text
    assert _tag(page, r"<title>(.*?)</title>") == ["Against All Grain · OpenLarder"]
    said = (
        "Against All Grain, a book by Danielle Walker. 2 recipes indexed,"
        " each with where to find it and its ingredients."
    )
    assert _content(page, "description") == [said]
    assert _content(page, "og:description") == [said]
    assert _content(page, "og:type") == ["book"]
    assert _content(page, "og:url") == [f"http://testserver/sources/{book}"]
    empty = await _book(admin, title="Plenty", authors=())
    page = (await client.get(f"/sources/{empty}")).text
    assert _content(page, "description") == ["Plenty, a book. No recipes indexed yet."]


# The body, before the SPA draws it


def _body(page: str) -> str:
    """What's where the SPA mounts."""
    found = re.search(r'<div id="app">(.*?)</div>\s*<script type="module"', page, re.DOTALL)
    assert found, page
    return found.group(1)


async def test_a_recipes_page_says_what_it_shows(admin, adb, client) -> None:
    book = await _book(admin, authors=("Walker, Danielle (Chef)", "Simone Miller"))
    blend = await _recipe(
        admin, adb, book, title="Biscuit Blend", page="14", ingredients=("Flour",)
    )
    recipe = await _recipe(
        admin,
        adb,
        book,
        ingredients=("Egg", "Butter or Coconut Oil", "Biscuit Blend (p. 14)"),
    )
    shown = (await client.get(f"/api/recipes/{recipe}")).json()
    ids = {
        o["name"]: o["ingredient"]["id"]
        for line in shown["lines"]
        for o in line["options"]
        if o["ingredient"]
    }
    authors = {c["name"]: c["author_id"] for c in shown["source"]["credits"]}
    assert _body((await client.get(f"/recipes/{recipe}")).text) == (
        '<main><article class="wide">'
        '<nav aria-label="Breadcrumb"><a href="/sources">Sources</a> / '
        f'<a href="/sources/{book}">Against All Grain</a></nav>'
        "<h1>Banana Bread</h1>"
        f'<p>Page 190 of <a href="/sources/{book}">Against All Grain</a> by '
        f'<a href="/authors/{authors["Danielle Walker"]}">Danielle Walker</a> and '
        f'<a href="/authors/{authors["Simone Miller"]}">Simone Miller</a>.</p>'
        "<h2>Ingredients</h2><ul>"
        f'<li><a href="/ingredients/{ids["Egg"]}">Egg</a></li>'
        f'<li><a href="/ingredients/{ids["Butter"]}">Butter</a> or '
        f'<a href="/ingredients/{ids["Coconut Oil"]}">Coconut Oil</a></li>'
        f'<li><a href="/recipes/{blend}">Biscuit Blend</a> (p. 14)</li>'
        "</ul></article></main>"
    )


async def test_a_sources_page_lists_its_recipes(admin, adb, client, monkeypatch) -> None:
    book = await _book(admin)
    bread = await _recipe(admin, adb, book)
    granola = await _recipe(admin, adb, book, title="Granola", page="12")
    await _recipe(admin, adb, book, title="Waffles", page="20")
    author = (await client.get(f"/api/sources/{book}")).json()["credits"][0]["author_id"]
    head = (
        '<main><article class="wide">'
        '<nav aria-label="Breadcrumb"><a href="/sources">Sources</a></nav>'
        "<h1>Against All Grain</h1>"
        f'<p>A book by <a href="/authors/{author}">Danielle Walker</a>.</p>'
        "<h2>Recipes</h2><ul>"
        f'<li><a href="/recipes/{bread}">Banana Bread</a>, page 190</li>'
        f'<li><a href="/recipes/{granola}">Granola</a>, page 12</li>'
    )
    body = _body((await client.get(f"/sources/{book}")).text)
    assert body.startswith(head) and body.endswith("page 20</li></ul></article></main>")
    # Past the cap, the rest are a link away: the page itself, which has them.
    monkeypatch.setattr(pages, "RECIPES_LISTED", 2)
    assert _body((await client.get(f"/sources/{book}")).text) == (
        f'{head}</ul><p><a href="/sources/{book}">All 3 recipes</a></p></article></main>'
    )


async def test_a_summary_is_escaped(admin, adb, client) -> None:
    book = await _book(admin, title='Cakes & "Bakes"', authors=("<b>Ann</b>",))
    recipe = await _recipe(
        admin, adb, book, title="<script>alert(1)</script> Pie", ingredients=("<i>Egg</i>",)
    )
    for path in (f"/recipes/{recipe}", f"/sources/{book}"):
        body = _body((await client.get(path)).text)
        assert "<script>" not in body and "<b>" not in body and "<i>" not in body, path
        assert "&lt;script&gt;alert(1)&lt;/script&gt; Pie" in body
        assert "Cakes &amp; &quot;Bakes&quot;" in body


async def test_a_page_with_no_record_to_show_has_no_summary(people, client) -> None:
    ann = await people("ann")
    box = (
        await ann.post("/api/sources/family", json={"title": "Secret Box", "acknowledged": True})
    ).json()["id"]
    for asking in (client, ann):
        for path in (f"/sources/{box}", f"/recipes/{uuid.uuid4()}"):
            assert _body((await asking.get(path)).text) == "", path


# An ingredient's page and an author's


async def test_a_recipes_page_says_what_it_needs(admin, adb, client) -> None:
    """Ray's equipment spec, 2026-11-15: in the body summary, and in the
    description where it fits."""
    book = await _book(admin)
    recipe = await _recipe(admin, adb, book, title="Vanilla Ice Cream", ingredients=("Cream",))
    edition = await adb.scalar(
        text("SELECT id FROM editions WHERE source_id = :s LIMIT 1"), {"s": uuid.UUID(book)}
    )
    body = {
        "title": "Vanilla Ice Cream",
        "editions": [{"edition_id": str(edition), "page": "190"}],
        "ingredients": ["Cream"],
    }

    async def saved(**equipment) -> str:
        changed = await admin.put(f"/api/recipes/{recipe}", json={**body, **equipment})
        assert changed.status_code == 200, changed.text
        return (await client.get(f"/recipes/{recipe}")).text

    # Not recorded: nothing said of it.
    page = (await client.get(f"/recipes/{recipe}")).text
    assert "Needs" not in page and "special equipment" not in page

    page = await saved(equipment=["ice cream maker", "9-inch loaf pan or cake pan"])
    named = {
        n: await adb.scalar(text("SELECT id FROM equipment WHERE name = :n"), {"n": n})
        for n in ("Ice cream maker", "Loaf pan", "Round cake pan")
    }
    assert (
        "<h2>Needs</h2><ul>"
        f'<li><a href="/equipment/{named["Ice cream maker"]}">Ice cream maker</a></li>'
        f'<li>9-inch <a href="/equipment/{named["Loaf pan"]}">Loaf pan</a> or '
        f'<a href="/equipment/{named["Round cake pan"]}">Round cake pan</a></li></ul>'
        "<h2>Ingredients</h2>" in page
    )
    [description] = _content(page, "description")
    assert description == (
        "Vanilla Ice Cream is on page 190 of Against All Grain by Danielle Walker."
        " Ingredients: Cream. Needs: Ice cream maker; 9-inch Loaf pan or Round cake pan."
    )
    assert len(description) <= pages.DESCRIPTION_MAX

    # Too long to fit: the description is as it was, and the summary has it.
    page = await saved(
        equipment=["ice cream maker", "stand mixer or hand mixer", "candy thermometer", "wok"]
    )
    [description] = _content(page, "description")
    assert description.endswith("Ingredients: Cream.") and "<h2>Needs</h2>" in page

    page = await saved(nothing_special=True, equipment=[])
    assert "<p>No special equipment.</p><h2>Ingredients</h2>" in page
    assert "Needs" not in _content(page, "description")[0]


async def test_a_piece_of_equipments_page_has_its_own_head_and_summary(adb, client) -> None:
    named = {
        n: str(await adb.scalar(text("SELECT id FROM equipment WHERE name = :n"), {"n": n}))
        for n in ("Multicooker", "Pressure cooker", "Slow cooker", "Stovetop")
    }
    page = (await client.get(f"/equipment/{named['Multicooker']}")).text
    assert _tag(page, "<title>(.*?)</title>") == ["Multicooker · Equipment · OpenLarder"]
    assert _content(page, "description") == [
        "No recipe indexed on OpenLarder lists Multicooker as needed yet."
        " Also called Electric pressure cooker, Instant Pot."
    ]
    assert _content(page, "og:url") == [f"http://testserver/equipment/{named['Multicooker']}"]
    body = page[page.index('<div id="app">') :]
    assert (
        '<nav aria-label="Breadcrumb"><a href="/equipment">Equipment</a></nav>'
        "<h1>Multicooker</h1>"
        f'<p>Counts as <a href="/equipment/{named["Pressure cooker"]}">Pressure cooker</a> and '
        f'<a href="/equipment/{named["Slow cooker"]}">Slow cooker</a>.</p>'
        "<p>Also called Electric pressure cooker, Instant Pot.</p>" in body
    )
    [trail] = [d for d in _data(page) if d["@type"] == "BreadcrumbList"]
    assert [i["name"] for i in trail["itemListElement"]] == ["Equipment", "Multicooker"]
    # What it counts as says what it includes.
    page = (await client.get(f"/equipment/{named['Slow cooker']}")).text
    assert (
        f'<p>Includes <a href="/equipment/{named["Multicooker"]}">Multicooker</a>.</p>'
        in page[page.index('<div id="app">') :]
    )
    # What any kitchen has says why no recipe lists it.
    page = (await client.get(f"/equipment/{named['Stovetop']}")).text
    # Its apostrophe is written as an entity, as any value in the head is.
    assert [html.unescape(said) for said in _content(page, "description")] == [
        "Stovetop is expected in any kitchen, so recipes indexed on OpenLarder don't list it."
        " Also called Hob, Stove."
    ]
    assert "<p>Expected in any kitchen, so recipes don't list it.</p>" in page


async def test_equipments_description_counts_the_recipes_that_need_it(admin, adb, client) -> None:
    book = await _book(admin)
    for title, thing in (
        ("Banana Bread", "Stand mixer"),
        ("Sponge", "Stand mixer"),
        ("Rolls", "Hand mixer"),
    ):
        made = uuid.UUID(await _recipe(admin, adb, book, title=title, page="7"))
        need = await adb.scalar(
            text("INSERT INTO recipe_equipment (recipe_id, position) VALUES (:r, 1) RETURNING id"),
            {"r": made},
        )
        await adb.execute(
            text(
                "INSERT INTO equipment_options (recipe_equipment_id, recipe_id, rank, equipment_id)"
                " SELECT :n, :r, 1, id FROM equipment WHERE name = :e"
            ),
            {"n": need, "r": made, "e": thing},
        )

    async def said(name: str) -> str:
        found = await adb.scalar(text("SELECT id FROM equipment WHERE name = :n"), {"n": name})
        [description] = _content((await client.get(f"/equipment/{found}")).text, "description")
        return description

    assert await said("Stand mixer") == "Stand mixer is needed for 2 recipes indexed on OpenLarder."
    assert await said("Hand mixer") == "Hand mixer is needed for 1 recipe indexed on OpenLarder."
    assert await said("Mixer") == (
        "Mixer is needed for 3 recipes indexed on OpenLarder, including everything that counts"
        " as it. Also called Electric mixer."
    )
    # The list says how many, of those that have any.
    listing = (await client.get("/equipment")).text
    stand = await adb.scalar(text("SELECT id FROM equipment WHERE name = 'Stand mixer'"))
    wok = await adb.scalar(text("SELECT id FROM equipment WHERE name = 'Wok'"))
    assert f'<li><a href="/equipment/{stand}">Stand mixer</a>, 2 recipes</li>' in listing
    assert f'<li><a href="/equipment/{wok}">Wok</a></li>' in listing


async def test_the_equipment_list_has_its_own_head_and_what_a_recipe_can_list(adb, client) -> None:
    page = (await client.get("/equipment?q=wok")).text
    assert _tag(page, "<title>(.*?)</title>") == ["Equipment · OpenLarder"]
    assert _tag(page, '<link rel="canonical" href="([^"]*)" />') == ["http://testserver/equipment"]
    body = page[page.index('<div id="app">') :]
    assert "<h1>Equipment</h1>" in body
    recorded = await adb.scalar(text("SELECT count(*) FROM equipment WHERE NOT assumed"))
    assert body.count('<li><a href="/equipment/') == recorded
    # What any kitchen has isn't in it.
    knife = await adb.scalar(text("SELECT id FROM equipment WHERE name = 'Knife'"))
    assert str(knife) not in body


async def test_an_ingredients_page_has_its_own_head_and_summary(admin, adb, client) -> None:
    book = await _book(admin)
    bread = await _recipe(admin, adb, book, ingredients=("Aged Cheddar", "Egg"))
    toast = await _recipe(admin, adb, book, title="Cheese Toast", page="7", ingredients=("Cheese",))
    named = {
        n: str(await adb.scalar(text("SELECT id FROM ingredients WHERE name = :n"), {"n": n}))
        for n in ("Cheese", "Aged Cheddar")
    }
    under = await admin.put(
        f"/api/ingredients/{named['Aged Cheddar']}/parent", json={"parent": named["Cheese"]}
    )
    assert under.status_code < 300, under.text
    await adb.execute(
        text(
            "INSERT INTO ingredient_aliases (ingredient_id, name, match_key)"
            " VALUES (:i, 'Mature Cheddar', 'mature cheddar')"
        ),
        {"i": uuid.UUID(named["Aged Cheddar"])},
    )
    page = (await client.get(f"/ingredients/{named['Aged Cheddar']}")).text
    assert _tag(page, r"<title>(.*?)</title>") == ["Aged Cheddar · Ingredients · OpenLarder"]
    assert _content(page, "description") == [
        "Aged Cheddar is in 1 recipe indexed on OpenLarder. Also called Mature Cheddar."
    ]
    assert _content(page, "og:url") == [f"http://testserver/ingredients/{named['Aged Cheddar']}"]
    assert _body(page) == (
        '<main><article class="wide">'
        '<nav aria-label="Breadcrumb"><a href="/ingredients">Ingredients</a></nav>'
        "<h1>Aged Cheddar</h1>"
        f'<p>Counts as <a href="/ingredients/{named["Cheese"]}">Cheese</a>.</p>'
        "<p>Also called Mature Cheddar.</p>"
        "<h2>Recipes using Aged Cheddar</h2><ul>"
        f'<li><a href="/recipes/{bread}">Banana Bread</a>, '
        f'<a href="/sources/{book}">Against All Grain</a>, page 190</li>'
        "</ul></article></main>"
    )
    # The one it counts as: what counts as it counted too, and named.
    page = (await client.get(f"/ingredients/{named['Cheese']}")).text
    assert _content(page, "description") == [
        "Cheese is in 1 recipe indexed on OpenLarder, 2 including everything that counts as it."
    ]
    body = _body(page)
    assert (
        f'<p>Includes <a href="/ingredients/{named["Aged Cheddar"]}">Aged Cheddar</a>.</p>' in body
    )
    assert f'<a href="/recipes/{toast}">Cheese Toast</a>' in body


async def test_an_authors_page_has_its_own_head_and_summary(admin, adb, client) -> None:
    book = await _book(admin, authors=("Danielle Walker", "Simone Miller"))
    await _recipe(admin, adb, book)
    other = await _book(admin, title="Meals Made Simple", authors=("Danielle Walker",))
    credits = (await client.get(f"/api/sources/{book}")).json()["credits"]
    danielle, simone = (c["author_id"] for c in credits)
    page = (await client.get(f"/authors/{danielle}")).text
    assert _tag(page, r"<title>(.*?)</title>") == ["Danielle Walker · OpenLarder"]
    assert _content(page, "description") == [
        "Danielle Walker is credited on 2 sources indexed on OpenLarder:"
        " Against All Grain, Meals Made Simple."
    ]
    assert _content(page, "og:type") == ["profile"]
    assert _body(page) == (
        '<main><article class="wide">'
        '<nav aria-label="Breadcrumb"><a href="/authors">Authors</a></nav>'
        "<h1>Danielle Walker</h1>"
        "<h2>Sources</h2><ul>"
        f'<li><a href="/sources/{book}">Against All Grain</a>, a book, 1 recipe</li>'
        f'<li><a href="/sources/{other}">Meals Made Simple</a>, a book, 0 recipes</li>'
        "</ul>"
        f'<p>Credited with <a href="/authors/{simone}">Simone Miller</a>.</p>'
        "</article></main>"
    )


async def test_an_unknown_ingredient_or_author_is_a_404(client) -> None:
    for path in (
        f"/ingredients/{uuid.uuid4()}",
        f"/authors/{uuid.uuid4()}",
        f"/equipment/{uuid.uuid4()}",
    ):
        response = await client.get(path)
        assert response.status_code == 404, path
        assert GENERIC in response.text and _body(response.text) == ""
        assert _content(response.text, "robots") == ["noindex"]


@pytest.mark.parametrize("who", ["nobody", "bob", "admin", "ann"])
async def test_what_only_a_private_recipe_names_is_never_written(
    admin, adb, people, client, who
) -> None:
    """An ingredient only a private recipe uses, and an author only a
    private collection credits, are as hidden as it is; one a public recipe
    uses too shows only the public recipe."""
    book = await _book(admin, title="Open Book", authors=())
    await _recipe(admin, adb, book, title="Open Bread", ingredients=("Butter",))
    ann = await people("ann")
    box = (
        await ann.post("/api/sources/family", json={"title": "Secret Box", "acknowledged": True})
    ).json()["id"]
    made = await ann.post(
        f"/api/sources/{box}/recipes",
        json={"title": "Secret Stew", "ingredients": ["Zanzibar Moonsalt", "Butter"]},
    )
    assert made.status_code == 201, made.text
    nana = await adb.scalar(
        text(
            "INSERT INTO authors (name, name_key) VALUES ('Nana Secretta', 'nana secretta')"
            " RETURNING id"
        )
    )
    await adb.execute(
        text(
            "INSERT INTO source_credits (source_id, author_id, position, credited_as)"
            " VALUES (:s, :a, 1, 'Nana Secretta')"
        ),
        {"s": uuid.UUID(box), "a": nana},
    )
    salt, butter = [
        await adb.scalar(text("SELECT id FROM ingredients WHERE name = :n"), {"n": n})
        for n in ("Zanzibar Moonsalt", "Butter")
    ]
    asking = {"nobody": client, "ann": ann}.get(who) or await people(who, admin=who == "admin")
    for path in (f"/ingredients/{salt}", f"/authors/{nana}"):
        response = await asking.get(path)
        assert response.status_code == 200, path
        assert not [s for s in SECRETS if s in response.text], path
        assert GENERIC in response.text and _body(response.text) == ""
        assert _content(response.text, "robots") == ["noindex"]
    shared = (await asking.get(f"/ingredients/{butter}")).text
    assert "Open Bread" in shared
    assert not [s for s in SECRETS if s in shared]
    assert _content(shared, "description") == ["Butter is in 1 recipe indexed on OpenLarder."]
    # Nor into the front page or a list, where what's public is: the book,
    # and butter counted for the one recipe anyone can see.
    for path, public in (
        ("/", "Open Book</a>, a book, 1 recipe</li>"),
        ("/sources", "Open Book</a>, a book, 1 recipe</li>"),
        ("/ingredients", "Butter</a>, 1 recipe</li>"),
        ("/authors", ""),
    ):
        response = await asking.get(path)
        assert response.status_code == 200, path
        assert public in _body(response.text), path
        assert not [s for s in SECRETS if s in response.text], path


# The lists


def test_the_front_page_and_the_lists_say_which_address_is_theirs(tmp_path) -> None:
    """One page each for a search engine to keep, whatever is typed or
    chosen on it: the address without its query."""
    (tmp_path / "index.html").write_text(SHELL, encoding="utf-8")
    site = "https://openlarder.com"
    for path, title in (
        ("", "OpenLarder"),
        ("sources", "Sources · OpenLarder"),
        ("ingredients", "Ingredients · OpenLarder"),
        ("authors", "Authors · OpenLarder"),
    ):
        response = spa_response(tmp_path, path, None, "", pages.without_record(path), site)
        page = response.body.decode()
        assert _tag(page, r"<title>(.*?)</title>") == [title], path
        assert _tag(page, r'<link rel="canonical" href="([^"]*)" />') == [f"{site}/{path}"]
        assert _content(page, "og:url") == [f"{site}/{path}"]
        assert len(_content(page, "description")) == 1 and len(_content(page, "og:title")) == 1
        assert len(_content(page, "description")[0]) < 160
        assert _content(page, "robots") == []
    # A page with nothing to say is index.html as it is.
    assert pages.without_record("data") is None


def _said(key: str) -> str:
    """A list's sentence, as its summary has it under the heading."""
    return f"<p>{html.escape(pages.LISTS[key].description)}</p>"


async def test_the_lists_name_their_first_page_as_links(admin, adb, client) -> None:
    """Ray's spec, 2026-11-13: "a short server-sent summary with links to
    the first page of items", for a reader that runs no script."""
    # Nothing indexed: the page as it was, its own head and no body.
    for path in ("/sources", "/ingredients", "/authors"):
        empty = (await client.get(path)).text
        assert _body(empty) == "" and len(_content(empty, "og:url")) == 1, path
    book = await _book(admin, authors=("Danielle Walker",))
    await _recipe(admin, adb, book, ingredients=("Egg", "Almond Flour"))
    await _recipe(admin, adb, book, title="Pancakes", page="12", ingredients=("Egg",))
    bare = await _book(admin, title="Plenty", authors=())
    author = (await client.get(f"/api/sources/{book}")).json()["credits"][0]["author_id"]
    egg, flour = [
        await adb.scalar(text("SELECT id FROM ingredients WHERE name = :n"), {"n": n})
        for n in ("Egg", "Almond Flour")
    ]
    response = await client.get("/sources")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    page = response.text
    assert _body(page) == (
        f'<main><article class="wide"><h1>Sources</h1>{_said("sources")}<ul>'
        f'<li><a href="/sources/{book}">Against All Grain</a>, a book by Danielle Walker,'
        " 2 recipes</li>"
        f'<li><a href="/sources/{bare}">Plenty</a>, a book, 0 recipes</li>'
        "</ul></article></main>"
    )
    # The head it had before, once.
    assert _tag(page, r"<title>(.*?)</title>") == ["Sources · OpenLarder"]
    assert _tag(page, r'<link rel="canonical" href="([^"]*)" />') == [f"{SITE_URL}/sources"]
    assert _content(page, "robots") == [] and "application/ld+json" not in page
    # The most used first, as the Ingredients page opens.
    page = (await client.get("/ingredients")).text
    assert _body(page) == (
        f'<main><article class="wide"><h1>Ingredients</h1>{_said("ingredients")}<ul>'
        f'<li><a href="/ingredients/{egg}">Egg</a>, 2 recipes</li>'
        f'<li><a href="/ingredients/{flour}">Almond Flour</a>, 1 recipe</li>'
        "</ul></article></main>"
    )
    assert _tag(page, r"<title>(.*?)</title>") == ["Ingredients · OpenLarder"]
    page = (await client.get("/authors")).text
    assert _body(page) == (
        f'<main><article class="wide"><h1>Authors</h1>{_said("authors")}<ul>'
        f'<li><a href="/authors/{author}">Danielle Walker</a>, 1 source, 2 recipes</li>'
        "</ul></article></main>"
    )
    assert _tag(page, r"<title>(.*?)</title>") == ["Authors · OpenLarder"]


async def test_a_list_says_when_it_isnt_all_of_them(adb, client) -> None:
    await adb.execute(
        text(
            "INSERT INTO sources (title) SELECT 'Book ' || lpad(n::text, 3, '0')"
            " FROM generate_series(1, 101) n"
        )
    )
    body = _body((await client.get("/sources")).text)
    assert body.count("<li>") == 100
    assert ">Book 100</a>" in body and ">Book 101</a>" not in body
    assert body.endswith("</ul><p>The first 100 of 101 sources.</p></article></main>")


async def test_whats_typed_in_the_address_doesnt_change_the_summary(admin, client) -> None:
    """The summary is the list's first page, and the address a search
    engine keeps is the one without its query; the browser draws what was
    asked for."""
    await _book(admin)
    plain = (await client.get("/sources")).text
    asked = (await client.get("/sources?q=nothing-is-called-this&kind=website&sort=recipes")).text
    assert "Against All Grain" in _body(plain) and _body(asked) == _body(plain)
    assert _content(asked, "og:url") == [f"{SITE_URL}/sources"]


async def test_the_front_page_names_the_ways_in_and_the_newest_sources(admin, adb, client) -> None:
    ways = (
        '<ul><li><a href="/search">Search recipes</a></li>'
        '<li><a href="/sources">Sources</a></li><li><a href="/ingredients">Ingredients</a></li>'
        '<li><a href="/equipment">Equipment</a></li><li><a href="/authors">Authors</a></li></ul>'
    )
    opening = (
        f'<main><article class="wide"><h1>{pages.FRONT_HEADING}</h1><p>{pages.FRONT_LEDE}</p>{ways}'
    )
    # With nothing indexed, what the site is and the ways in.
    assert _body((await client.get("/")).text) == f"{opening}</article></main>"
    book = await _book(admin, authors=("Danielle Walker",))
    await _recipe(admin, adb, book)
    # A source with no recipe isn't in the page's row, so not here either.
    await _book(admin, title="Plenty", authors=())
    response = await client.get("/")
    assert response.status_code == 200
    page = response.text
    assert _body(page) == (
        f"{opening}<h2>Recently added sources</h2><ul>"
        f'<li><a href="/sources/{book}">Against All Grain</a>, a book by Danielle Walker,'
        " 1 recipe</li></ul></article></main>"
    )
    # The site's own title, and its address.
    assert GENERIC in page
    assert _tag(page, r'<link rel="canonical" href="([^"]*)" />') == [f"{SITE_URL}/"]
    # The site, and how it's searched: a title's words, as the page sends them.
    assert _data(page) == [
        {
            "@type": "WebSite",
            "@id": f"{SITE_URL}/#website",
            "name": "OpenLarder",
            "url": f"{SITE_URL}/",
            "potentialAction": {
                "@type": "SearchAction",
                "target": {
                    "@type": "EntryPoint",
                    "urlTemplate": f"{SITE_URL}/search?q={{search_term_string}}",
                },
                "query-input": "required name=search_term_string",
            },
        }
    ]


def test_the_front_pages_words_are_the_ones_the_page_shows() -> None:
    """Said twice, by the server and by the page that replaces it: this
    fails when one is reworded without the other."""
    home = (WEB / "src" / "pages" / "HomePage.vue").read_text(encoding="utf-8")
    shown = " ".join(home.split())
    assert f"<h1>{pages.FRONT_HEADING}</h1>" in shown
    assert f'<p class="home-lede"> {pages.FRONT_LEDE} </p>' in shown
    # And the search the structured data names is the one the page sends to.
    assert '<form class="home-search" role="search" action="/search" method="get">' in shown
    # The box is LiveIndex's, which gives its input the name it's handed.
    assert 'input-id="home-q" name="q"' in shown
    box = (WEB / "src" / "components" / "LiveIndex.vue").read_text(encoding="utf-8")
    assert ':id="inputId"' in box and ':name="name"' in box


async def test_a_lists_summary_is_escaped(admin, adb, client) -> None:
    book = await _book(admin, title="<script>alert(1)</script> & Co", authors=("<b>Bold</b>",))
    await _recipe(admin, adb, book, ingredients=("<i>Salt</i>",))
    for path in ("/", "/sources", "/ingredients", "/authors"):
        page = (await client.get(path)).text
        assert _body(page), path
        for raw in ("<script>alert(1)", "<b>Bold", "<i>Salt"):
            assert raw not in page, (path, raw)


async def test_a_list_is_still_a_page_when_the_database_cant_be_asked(client, monkeypatch) -> None:
    """The summary is a courtesy: without it the page is what it was, for
    the browser to say what's wrong, not a 500."""

    async def down(session):
        raise OperationalError("SELECT 1", {}, Exception("the database is away"))

    for name, path, title in (
        ("front", "/", "OpenLarder"),
        ("sources_list", "/sources", "Sources · OpenLarder"),
        ("ingredients_list", "/ingredients", "Ingredients · OpenLarder"),
        ("authors_list", "/authors", "Authors · OpenLarder"),
    ):
        monkeypatch.setattr(pages, name, down)
        response = await client.get(path)
        assert response.status_code == 200, path
        assert _body(response.text) == "" and '<div id="app"></div>' in response.text
        assert _tag(response.text, r"<title>(.*?)</title>") == [title]
        assert _content(response.text, "og:url") == [f"{SITE_URL}{path}"]


# Structured data


def _data(page: str) -> list[dict]:
    """The page's one JSON-LD block, as its graph."""
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.DOTALL)
    assert len(blocks) == 1, blocks
    graph = json.loads(blocks[0])
    assert graph["@context"] == "https://schema.org"
    return graph["@graph"]


SITE_URL = "http://testserver"


async def test_a_recipes_page_is_a_page_about_it_never_a_recipe(admin, adb, client) -> None:
    """The page has no method and no amounts, so it isn't marked up as a
    Recipe: it's a WebPage, part of its book, about its ingredients."""
    book = await _book(admin)
    recipe = await _recipe(admin, adb, book, ingredients=("Egg", "Almond Flour"))
    page = (await client.get(f"/recipes/{recipe}")).text
    assert _data(page) == [
        {
            "@type": "WebPage",
            "@id": f"{SITE_URL}/recipes/{recipe}",
            "name": "Banana Bread",
            "url": f"{SITE_URL}/recipes/{recipe}",
            "isPartOf": {
                "@type": "Book",
                "@id": f"{SITE_URL}/sources/{book}",
                "name": "Against All Grain",
                "url": f"{SITE_URL}/sources/{book}",
            },
            "about": [
                {"@type": "Thing", "name": "Egg"},
                {"@type": "Thing", "name": "Almond Flour"},
            ],
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "Sources",
                    "item": f"{SITE_URL}/sources",
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": "Against All Grain",
                    "item": f"{SITE_URL}/sources/{book}",
                },
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": "Banana Bread",
                    "item": f"{SITE_URL}/recipes/{recipe}",
                },
            ],
        },
    ]
    assert '"Recipe"' not in page


async def test_a_book_says_who_wrote_it_its_isbn_and_its_year(admin, adb, client) -> None:
    book = await _book(admin, authors=("Danielle Walker", "America's Test Kitchen"))
    await adb.execute(text("UPDATE editions SET isbn13 = '9780393541113', published_year = 2020"))
    credits = (await client.get(f"/api/sources/{book}")).json()["credits"]
    danielle, kitchen = (c["author_id"] for c in credits)
    fixed = await admin.patch(
        f"/api/authors/{kitchen}", json={"name": "America's Test Kitchen", "kind": "organisation"}
    )
    assert fixed.status_code == 200, fixed.text
    work, trail = _data((await client.get(f"/sources/{book}")).text)
    assert work == {
        "@type": "Book",
        "@id": f"{SITE_URL}/sources/{book}",
        "name": "Against All Grain",
        "url": f"{SITE_URL}/sources/{book}",
        "author": [
            {"@type": "Person", "name": "Danielle Walker", "url": f"{SITE_URL}/authors/{danielle}"},
            {
                "@type": "Organization",
                "name": "America's Test Kitchen",
                "url": f"{SITE_URL}/authors/{kitchen}",
            },
        ],
        "isbn": "9780393541113",
        "datePublished": "2020",
    }
    assert [(i["name"], i["item"]) for i in trail["itemListElement"]] == [
        ("Sources", f"{SITE_URL}/sources"),
        ("Against All Grain", f"{SITE_URL}/sources/{book}"),
    ]


async def test_other_sources_are_what_they_are(admin, client) -> None:
    async def kind_of(path, body):
        added = await admin.post(path, json=body)
        assert added.status_code == 200, added.text
        return _data((await client.get(f"/sources/{added.json()['id']}")).text)[0]

    site = await kind_of(
        "/api/sources/websites", {"address": "https://example.com/", "name": "Example Kitchen"}
    )
    assert (site["@type"], site["sameAs"]) == ("WebSite", "https://example.com")
    magazine = await kind_of("/api/sources/periodicals", {"kind": "magazine", "title": "Saveur"})
    assert magazine["@type"] == "Periodical" and "isbn" not in magazine
    show = await kind_of("/api/sources/shows", {"kind": "tv_show", "title": "Salt and Time"})
    assert show["@type"] == "TVSeries"


async def test_an_ingredient_and_an_author_say_where_they_are(admin, adb, client) -> None:
    book = await _book(admin, authors=("Danielle Walker",))
    await _recipe(admin, adb, book)
    egg = await adb.scalar(text("SELECT id FROM ingredients WHERE name = 'Egg'"))
    author = (await client.get(f"/api/sources/{book}")).json()["credits"][0]["author_id"]
    (trail,) = _data((await client.get(f"/ingredients/{egg}")).text)
    assert [(i["name"], i["item"]) for i in trail["itemListElement"]] == [
        ("Ingredients", f"{SITE_URL}/ingredients"),
        ("Egg", f"{SITE_URL}/ingredients/{egg}"),
    ]
    who, trail = _data((await client.get(f"/authors/{author}")).text)
    assert who == {
        "@type": "Person",
        "@id": f"{SITE_URL}/authors/{author}",
        "name": "Danielle Walker",
        "url": f"{SITE_URL}/authors/{author}",
    }
    assert [i["name"] for i in trail["itemListElement"]] == ["Authors", "Danielle Walker"]


async def test_structured_data_cant_end_its_script(admin, adb, client) -> None:
    book = await _book(admin, title="</script><script>alert(1)</script>", authors=())
    recipe = await _recipe(admin, adb, book, title="Pie & <b>Mash</b>")
    for path in (f"/recipes/{recipe}", f"/sources/{book}"):
        page = (await client.get(path)).text
        assert "<script>alert(1)" not in page and "<b>Mash" not in page, path
    # And read back, it still says what the record says.
    assert _data(page)[0]["name"] == "</script><script>alert(1)</script>"
    recipe_page = _data((await client.get(f"/recipes/{recipe}")).text)[0]
    assert recipe_page["name"] == "Pie & <b>Mash</b>"


async def test_a_page_with_nothing_to_say_has_no_structured_data(people, client) -> None:
    ann = await people("ann")
    box = (
        await ann.post("/api/sources/family", json={"title": "Secret Box", "acknowledged": True})
    ).json()["id"]
    for asking in (client, ann):
        for path in (f"/sources/{box}", f"/recipes/{uuid.uuid4()}"):
            assert "application/ld+json" not in (await asking.get(path)).text, path


# What isn't there, and what isn't for everyone


async def test_an_id_that_names_nothing_is_a_404(client) -> None:
    for path in (f"/recipes/{uuid.uuid4()}", f"/sources/{uuid.uuid4()}"):
        response = await client.get(path)
        assert response.status_code == 404, path
        # Still the page the SPA mounts in, to say "not found" itself.
        assert '<div id="app"></div>' in response.text and GENERIC in response.text
        assert _content(response.text, "robots") == ["noindex"]
        assert _content(response.text, "og:url") == []
        assert response.headers["cache-control"] == "no-cache"


SECRETS = ("Secret Box", "Secret Stew", "Zanzibar Moonsalt", "Nana Secretta")


@pytest.mark.parametrize("who", ["nobody", "bob", "admin", "ann"])
async def test_a_private_record_is_never_written_into_its_page(people, client, who) -> None:
    """Whoever asks, its owner included: the page is built for someone
    signed out, and the owner's browser fills it in."""
    ann = await people("ann")
    box = (
        await ann.post("/api/sources/family", json={"title": "Secret Box", "acknowledged": True})
    ).json()["id"]
    stew = (
        await ann.post(
            f"/api/sources/{box}/recipes",
            json={"title": "Secret Stew", "ingredients": ["Zanzibar Moonsalt"]},
        )
    ).json()["id"]
    # It is there: its owner's API answer has it.
    assert (await ann.get(f"/api/recipes/{stew}")).json()["title"] == "Secret Stew"
    asking = {"nobody": client, "ann": ann}.get(who) or await people(who, admin=who == "admin")
    for path in (f"/recipes/{stew}", f"/sources/{box}"):
        response = await asking.get(path)
        # Not a 404: it's there for its owner, whose browser draws it.
        assert response.status_code == 200, path
        assert not [s for s in SECRETS if s in response.text], path
        assert GENERIC in response.text
        assert _content(response.text, "robots") == ["noindex"]
        assert _content(response.text, "og:url") == []


async def test_a_record_waiting_for_review_is_never_written_either(admin, adb, client) -> None:
    book = await _book(admin, title="Waiting Book")
    recipe = await _recipe(admin, adb, book, title="Waiting Pie")
    shown = await _recipe(admin, adb, book, title="Shown Pie", page="3")
    await adb.execute(
        text("UPDATE recipes SET review = 'pending' WHERE id = :r"), {"r": uuid.UUID(recipe)}
    )
    response = await client.get(f"/recipes/{recipe}")
    assert response.status_code == 200
    assert "Waiting Pie" not in response.text and "Waiting Book" not in response.text
    assert _content(response.text, "robots") == ["noindex"]
    # Its book's page counts only what's published.
    assert "1 recipe indexed" in (await client.get(f"/sources/{book}")).text
    await adb.execute(
        text("UPDATE sources SET review = 'pending' WHERE id = :s"), {"s": uuid.UUID(book)}
    )
    for path in (f"/sources/{book}", f"/recipes/{shown}"):
        response = await client.get(path)
        assert response.status_code == 200
        assert "Waiting Book" not in response.text and "Shown Pie" not in response.text
        assert _content(response.text, "robots") == ["noindex"]
    for path in ("/", "/sources", "/ingredients", "/authors"):
        page = (await client.get(path)).text
        assert "Waiting Book" not in page and "Danielle Walker" not in page, path


async def _merged(adb, gone, kept, undone=False):
    await adb.execute(
        text(
            "INSERT INTO book_merges (gone_id, gone_title, kept_id, saved, undone_at)"
            " VALUES (:g, 'Gone', :k, '{}', CASE WHEN :u THEN now() END)"
        ),
        {"g": gone, "k": uuid.UUID(str(kept)), "u": undone},
    )


async def test_a_merged_sources_address_goes_to_the_one_kept(admin, adb, client, people) -> None:
    kept = await _book(admin, title="Kept")
    gone, earlier = uuid.uuid4(), uuid.uuid4()
    await _merged(adb, gone, kept)
    # One merged into the one that then went: followed on.
    await _merged(adb, earlier, gone)
    for old in (gone, earlier):
        response = await client.get(f"/sources/{old}")
        assert response.status_code == 301, old
        assert response.headers["location"] == f"/sources/{kept}"
    # An undone merge put its source back; if that's gone since, it's a 404.
    undone = uuid.uuid4()
    await _merged(adb, undone, kept, undone=True)
    assert (await client.get(f"/sources/{undone}")).status_code == 404
    # Never to a source that isn't everyone's: that would say it's there.
    ann = await people("ann")
    box = (
        await ann.post("/api/sources/family", json={"title": "Secret Box", "acknowledged": True})
    ).json()["id"]
    into_private = uuid.uuid4()
    await _merged(adb, into_private, box)
    assert (await client.get(f"/sources/{into_private}")).status_code == 404


async def test_a_merged_ingredients_address_goes_to_the_one_kept(admin, adb, client) -> None:
    book = await _book(admin)
    await _recipe(
        admin, adb, book, ingredients=("Scallion", "Spring Onion", "Green Onion", "Butter")
    )
    named = {
        n: str(await adb.scalar(text("SELECT id FROM ingredients WHERE name = :n"), {"n": n}))
        for n in ("Scallion", "Spring Onion", "Green Onion", "Butter")
    }

    async def merge(gone, kept):
        done = await admin.post(f"/api/ingredients/{named[gone]}/merge", json={"into": named[kept]})
        assert done.status_code == 200, done.text

    # Before: its own page.
    assert (await client.get(f"/ingredients/{named['Spring Onion']}")).status_code == 200
    await merge("Spring Onion", "Scallion")
    moved = await client.get(f"/ingredients/{named['Spring Onion']}")
    assert moved.status_code == 301
    assert moved.headers["location"] == f"/ingredients/{named['Scallion']}"
    # The one kept is merged on: both old addresses go to where it is now.
    await merge("Scallion", "Green Onion")
    for old in ("Spring Onion", "Scallion"):
        moved = await client.get(f"/ingredients/{named[old]}")
        assert (moved.status_code, moved.headers["location"]) == (
            301,
            f"/ingredients/{named['Green Onion']}",
        ), old
    # One that was never merged, and one that never was: as before.
    assert (await client.get(f"/ingredients/{named['Butter']}")).status_code == 200
    assert (await client.get(f"/ingredients/{uuid.uuid4()}")).status_code == 404


async def test_a_merged_authors_address_goes_to_the_one_kept(admin, client) -> None:
    await _book(admin, title="Plenty", authors=("Yotam Ottolenghi",))
    book = await _book(admin, title="Simple", authors=("Ottolenghi, Y.",))
    credits = {}
    for title in ("Plenty", "Simple"):
        listed = (await client.get("/api/sources", params={"q": title})).json()["sources"]
        shown = (await client.get(f"/api/sources/{listed[0]['id']}")).json()
        credits[title] = shown["credits"][0]["author_id"]
    assert credits["Plenty"] != credits["Simple"], book
    done = await admin.post(
        f"/api/authors/{credits['Simple']}/merge", json={"into": credits["Plenty"]}
    )
    assert done.status_code == 200, done.text
    moved = await client.get(f"/authors/{credits['Simple']}")
    assert (moved.status_code, moved.headers["location"]) == (
        301,
        f"/authors/{credits['Plenty']}",
    )
    assert (await client.get(f"/authors/{credits['Plenty']}")).status_code == 200


async def test_a_merge_never_points_at_what_isnt_everyones(adb, people, client) -> None:
    """An old address says where a record went only if anyone can see where:
    otherwise it would say that an ingredient only a private recipe uses,
    or an author only a private collection credits, is there."""
    ann = await people("ann")
    box = (
        await ann.post("/api/sources/family", json={"title": "Secret Box", "acknowledged": True})
    ).json()["id"]
    made = await ann.post(
        f"/api/sources/{box}/recipes",
        json={"title": "Secret Stew", "ingredients": ["Zanzibar Moonsalt"]},
    )
    assert made.status_code == 201, made.text
    salt = await adb.scalar(text("SELECT id FROM ingredients WHERE name = 'Zanzibar Moonsalt'"))
    nana = await adb.scalar(
        text(
            "INSERT INTO authors (name, name_key) VALUES ('Nana Secretta', 'nana secretta')"
            " RETURNING id"
        )
    )
    await adb.execute(
        text(
            "INSERT INTO source_credits (source_id, author_id, position, credited_as)"
            " VALUES (:s, :a, 1, 'Nana Secretta')"
        ),
        {"s": uuid.UUID(box), "a": nana},
    )
    old_salt, old_nana, nowhere = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    await adb.execute(
        text(
            "INSERT INTO merged_records (gone_id, kind, kept_id) VALUES"
            " (:a, 'ingredient', :salt), (:b, 'author', :nana), (:c, 'ingredient', :gone)"
        ),
        {
            "a": old_salt,
            "salt": salt,
            "b": old_nana,
            "nana": nana,
            "c": nowhere,
            "gone": uuid.uuid4(),
        },
    )
    # Signed out, the owner, and an administrator: the same for all.
    for asking in (client, ann, await people("ad", admin=True)):
        for path in (f"/ingredients/{old_salt}", f"/authors/{old_nana}"):
            response = await asking.get(path)
            assert response.status_code == 404, path
            assert "location" not in response.headers
    # The one kept has gone since: nowhere to go.
    assert (await client.get(f"/ingredients/{nowhere}")).status_code == 404
    # And the kind is the address's: an author's id isn't an ingredient's.
    assert (await client.get(f"/ingredients/{old_nana}")).status_code == 404


async def test_only_a_records_own_page_is_filled(admin, adb, client) -> None:
    """/recipes/<id>/edit and the like are the SPA's alone, as before; here,
    with no built SPA to fall through to, that's a plain 404."""
    book = await _book(admin)
    recipe = await _recipe(admin, adb, book)
    for path in (f"/recipes/{recipe}/edit", f"/sources/{book}/edit", "/recipes/not-an-id"):
        response = await client.get(path)
        assert response.status_code == 404 and "Banana Bread" not in response.text, path


# Pages with no record


@pytest.mark.parametrize(
    "path, robots",
    [
        ("search", "noindex, follow"),
        ("saved", "noindex"),
        ("shelf", "noindex"),
        ("larder", "noindex"),
        ("groups", "noindex"),
        ("groups/123", "noindex"),
        ("account", "noindex"),
        ("admin", "noindex"),
        ("admin/people", "noindex"),
        ("requests", "noindex"),
        # Sign-in's own two pages.
        ("welcome", "noindex"),
        ("welcome/", "noindex"),
        ("sign-in-failed", "noindex"),
        ("", None),
        ("sources", None),
        ("ingredients", None),
        ("authors/123", None),
        # Not the admin pages, whatever it starts with.
        ("administer", None),
        ("recipes/123/edit", None),
    ],
)
def test_personal_and_admin_pages_arent_indexed(tmp_path, path, robots) -> None:
    assert pages.robots_for(path) == robots
    (tmp_path / "index.html").write_text("<html><head><title>x</title></head><body></body></html>")
    response = spa_response(tmp_path, path, None, "", pages.without_record(path))
    if robots is None:
        assert "robots" not in getattr(response, "body", b"").decode()
    else:
        assert f'<meta name="robots" content="{robots}" />' in response.body.decode()
        assert response.headers["cache-control"] == "no-cache"


def test_a_tag_index_html_lacks_is_added_once() -> None:
    page = pages.Page(title="T", description="D", path="/recipes/1")
    filled = pages.fill("<html><head></head><body></body></html>", page, "https://x.example/")
    assert filled == (
        "<html><head><title>T</title>"
        '<meta property="og:title" content="T" />'
        '<meta name="description" content="D" />'
        '<meta property="og:description" content="D" />'
        '<link rel="canonical" href="https://x.example/recipes/1" />'
        '<meta property="og:url" content="https://x.example/recipes/1" />'
        '<meta property="og:type" content="website" />'
        "</head><body></body></html>"
    )
