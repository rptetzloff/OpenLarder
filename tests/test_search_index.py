"""The live index (routers/search_index.py, the redesign's section 2.7):
head terms for the letters typed so far, each with a few recipes, of those
the viewer sees."""

import uuid

import pytest
from sqlalchemy import text

from openlarder.routers import search_index
from openlarder.routers.search_index import Titled, gather, label, label_under, quality, span


def _cut(title: str, typed: str) -> str | None:
    found = span(title, typed)
    return None if found is None else title[found[0] : found[1]]


@pytest.mark.parametrize(
    ("title", "typed", "term"),
    [
        ("Lemon Curd", "lem", "Lemon"),
        ("Brown Butter Lemon Bars", "LEM", "Lemon"),
        # Where it begins a word, before where it's inside one.
        ("Clementine and Lemon Salad", "lem", "Lemon"),
        ("Clementine Cake", "lem", "Clementine"),
        # Text over two words is a term of both.
        ("Lemon Bars", "lemon b", "Lemon Bars"),
        ("Za'atar Chicken", "za'a", "Za'atar"),
        ("Plain Cake", "lem", None),
    ],
)
def test_the_term_is_the_whole_words_the_text_falls_in(title, typed, term) -> None:
    assert _cut(title, typed) == term


@pytest.mark.parametrize(
    ("title", "typed", "shown"),
    [
        ("Lemon Curd", "lem", "Curd"),
        ("Preserved Lemon", "lem", "Preserved"),
        ("Lemon, Whole, Tart", "lem", "Whole, Tart"),
        # In the middle it isn't turned: "Bars, Brown Butter" reads, but
        # "and Thyme, Roast Chicken with" for another wouldn't.
        ("Brown Butter Lemon Bars", "lem", "Brown Butter Lemon Bars"),
        # Nor left hanging.
        ("Chicken with Lemon", "lem", "Chicken with Lemon"),
        # Nothing but the term.
        ("Lemon", "lem", "Lemon"),
    ],
)
def test_a_title_is_turned_round_a_term_at_its_end(title, typed, shown) -> None:
    found = span(title, typed)
    assert found is not None
    assert label(title, *found) == shown


def test_under_an_ingredient_a_title_is_turned_for_its_plural_too() -> None:
    assert label_under("Lemon Curd", "Lemon") == "Curd"
    assert label_under("Preserved Lemons", "Lemon") == "Preserved"
    assert label_under("Lemongrass Broth", "Lemon") == "Lemongrass Broth"
    assert label_under("Roast Chicken", "Lemon") == "Roast Chicken"


def test_terms_matching_better_come_first() -> None:
    assert [quality(t, "lem") for t in ("Lem", "Lemon", "Preserved lemon", "Clementine")] == [
        0,
        1,
        2,
        3,
    ]


def _titled(*titles: str, book: str = "A Book") -> list[Titled]:
    return [Titled(uuid.uuid4(), title, book) for title in titles]


def _shape(terms) -> list[tuple[str, str, list[str]]]:
    return [(t.term, t.kind, [text for text, _ in t.labelled.values()]) for t in terms]


def test_titles_gather_under_their_words() -> None:
    titles = _titled("Lemon Curd", "Clementine Cake", "Lemon Tart", "Preserved Lemons")
    assert _shape(gather("lem", titles, [], [])) == [
        # A word and its plural are one term; the better match first.
        ("Lemon", "word", ["Curd", "Tart", "Preserved"]),
        ("Clementine", "word", ["Cake"]),
    ]


def test_a_word_goes_under_the_ingredient_of_that_name() -> None:
    titles = _titled("Lemon Curd", "Preserved Lemons")
    uses = _titled("Roast Chicken", "Lemon Curd")
    # The same recipe by both ways is one entry: the title's, turned.
    uses[1] = Titled(titles[0].recipe_id, "Lemon Curd", "A Book")
    lemon = uuid.uuid4()
    found = gather("lem", titles, [(lemon, "Lemon", 40, uses)], [])
    assert _shape(found) == [("Lemon", "ingredient", ["Curd", "Preserved", "Roast Chicken"])]
    assert (found[0].id, found[0].recipes) == (lemon, 40)


def test_a_source_is_a_term_with_a_few_of_its_recipes() -> None:
    book = uuid.uuid4()
    inside = _titled("Sponge", "Scones", "Shortbread", book="Lemon Days")
    found = gather("lem", [], [], [(book, "Lemon Days", 90, inside)])
    assert _shape(found) == [("Lemon Days", "book", ["Sponge", "Scones", "Shortbread"])]
    assert (found[0].id, found[0].recipes) == (book, 90)


def test_entries_stop_at_six_a_term_and_the_limit_in_all() -> None:
    titles = _titled(*(f"Lemon {n}" for n in range(9)), *(f"Lemongrass {n}" for n in range(9)))
    found = gather("lem", titles, [], [], limit=8)
    assert [(t.term, len(t.labelled), t.recipes) for t in found] == [
        ("Lemon", 6, 9),
        ("Lemongrass", 2, 9),
    ]


def test_the_term_with_more_recipes_comes_first_of_those_matching_alike() -> None:
    titles = _titled("Lemongrass Broth", "Lemon Curd", "Lemongrass Tea")
    assert [t.term for t in gather("lem", titles, [], [])] == ["Lemongrass", "Lemon"]


LINES = ["Egg", "Flour"]


async def _book(c, title: str) -> str:
    made = await c.post("/api/sources/manual", json={"title": title, "authors": ["Ann Author"]})
    assert made.status_code == 200, made.text
    return made.json()["id"]


async def _recipe(c, source: str, title: str, page: str, lines=LINES) -> str:
    editions = (await c.get(f"/api/sources/{source}")).json()["editions"]
    body = {
        "title": title,
        "ingredients": list(lines),
        "editions": [{"edition_id": editions[0]["id"], "page": page}],
    }
    made = await c.post(f"/api/sources/{source}/recipes", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _asked(c, typed: str, **more) -> dict:
    response = await c.get("/api/search/index", params={"q": typed, **more})
    assert response.status_code == 200, response.text
    return response.json()


def _terms(index: dict) -> list[tuple[str, str, list[tuple[str, str, str | None]]]]:
    return [
        (
            g["term"],
            g["term_kind"],
            [(e["label"], e["source_title"], e["page"]) for e in g["entries"]],
        )
        for g in index["groups"]
    ]


async def test_the_index_has_ingredients_words_and_sources(people, client) -> None:
    mo = await people("mo", role="moderator")
    book, days = await _book(mo, "Plain Cakes"), await _book(mo, "Quince Days")
    curd = await _recipe(mo, book, "Quince Curd", "12", ["Quince", "Egg"])
    await _recipe(mo, book, "Roast Pork", "40", ["Quince", "Pork"])
    await _recipe(mo, days, "Sponge", "7")
    await _recipe(mo, book, "Harlequin Cake", "90")
    index = await _asked(client, "quin")
    assert _terms(index) == [
        (
            "Quince",
            "ingredient",
            [("Curd", "Plain Cakes", "12"), ("Roast Pork", "Plain Cakes", "40")],
        ),
        ("Quince Days", "book", [("Sponge", "Quince Days", "7")]),
        ("Harlequin", "word", [("Cake", "Plain Cakes", "90")]),
    ]
    assert index["groups"][0]["entries"][0]["recipe_id"] == curd
    assert index["groups"][1]["id"] == days
    # Each recipe once, however it was found: two by the ingredient (one of
    # them by its title too), one by its book, one by its title.
    assert index["total"] == 4


async def test_under_two_letters_there_is_no_index(people, client) -> None:
    mo = await people("mo", role="moderator")
    await _recipe(mo, await _book(mo, "Plain Cakes"), "Quince Curd", "12")
    assert await _asked(client, "q") == {"groups": [], "total": 0}
    assert await _asked(client, "  ") == {"groups": [], "total": 0}
    assert (await _asked(client, "qu"))["total"] == 1


async def test_what_is_typed_is_not_a_pattern(people, client) -> None:
    mo = await people("mo", role="moderator")
    await _recipe(mo, await _book(mo, "Plain Cakes"), "Quince Curd", "12")
    for typed in ("q%", "__", "(q", "q.*", "\\m"):
        assert (await _asked(client, typed))["total"] == 0, typed


async def test_a_waiting_recipe_is_only_its_makers_and_a_moderators(people, client) -> None:
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", "10")
    # Found three ways were it shown: its title, and the ingredient only it
    # uses, twice over (the ingredient's term and the count).
    await _recipe(con, book, "Quince Stew", "11", ["Quinceberry", "Egg"])
    for c in (client, await people("plain")):
        assert await _asked(c, "quin") == {"groups": [], "total": 0}
    for c in (con, mo):
        index = await _asked(c, "quin")
        assert [(g["term"], g["term_kind"]) for g in index["groups"]] == [
            # Alike in how they match and in how many: A to Z.
            ("Quince", "word"),
            ("Quinceberry", "ingredient"),
        ]
        assert index["total"] == 1


async def test_a_term_everyone_sees_lists_only_the_recipes_they_see(people, client) -> None:
    """The ingredient and the book are public; one recipe of each waits."""
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Sponge", "10", ["Quince", "Egg"])
    await _recipe(con, book, "Hidden Stew", "11", ["Quince", "Egg"])
    for typed, kind in (("quin", "ingredient"), ("plain", "book")):
        for c, shown in ((client, ["Sponge"]), (con, ["Hidden Stew", "Sponge"])):
            index = await _asked(c, typed)
            (group,) = index["groups"]
            assert (group["term_kind"], group["recipes"]) == (kind, len(shown)), (typed, c)
            assert [e["label"] for e in group["entries"]] == shown
            assert index["total"] == len(shown)


async def test_a_private_collection_is_only_its_owners(people, client) -> None:
    ann = await people("ann")
    made = await ann.post("/api/sources/family", json={"title": "Quince Box", "acknowledged": True})
    assert made.status_code == 200, made.text
    box = made.json()["id"]
    stew = await ann.post(
        f"/api/sources/{box}/recipes", json={"title": "Nana's Stew", "ingredients": ["Quinceberry"]}
    )
    assert stew.status_code == 201, stew.text
    for c in (client, await people("bob"), await people("ada", admin=True)):
        assert await _asked(c, "quin") == {"groups": [], "total": 0}
    mine = await _asked(ann, "quin")
    assert [(g["term"], g["term_kind"]) for g in mine["groups"]] == [
        ("Quince Box", "book"),
        ("Quinceberry", "ingredient"),
    ]
    assert mine["total"] == 1


async def test_an_answer_is_kept_a_minute_for_each_viewer(people, client, monkeypatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(search_index, "_now", lambda: clock[0])
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Quince Curd", "12")
    assert (await _asked(client, "quin"))["total"] == 1
    await _recipe(mo, book, "Quince Tart", "13")
    # Capitals and spaces are the same question.
    assert (await _asked(client, " QUIN "))["total"] == 1
    # Someone else's is worked out for them: never another viewer's answer.
    await _recipe(con, book, "Quince Stew", "14")
    assert (await _asked(con, "quin"))["total"] == 3
    assert (await _asked(client, "quin"))["total"] == 1
    clock[0] += search_index.KEEP_SECONDS
    assert (await _asked(client, "quin"))["total"] == 2


async def test_typing_is_limited_by_address(client, monkeypatch) -> None:
    monkeypatch.setattr(search_index, "PER_MINUTE", 3)
    for _ in range(3):
        assert (await client.get("/api/search/index", params={"q": "quin"})).status_code == 200
    refused = await client.get("/api/search/index", params={"q": "quin"})
    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) >= 1
    assert refused.headers["cache-control"] == "no-store"


# Another name for an ingredient, and the count the search agrees with


def test_an_ingredient_found_by_another_name_says_which() -> None:
    titles = _titled("Aubergine Parmigiana", "Aubergines in Oil")
    uses = _titled("Baked Eggplant", "Aubergine Dip")
    eggplant = uuid.uuid4()
    found = gather(
        "auber", titles, [(eggplant, "Eggplant", 9, uses)], [], other_names={eggplant: "Aubergine"}
    )
    # One term, not the ingredient and the word: the titles with the other
    # name go under it, turned round that name as round its own.
    assert _shape(found) == [
        ("Eggplant", "ingredient", ["Parmigiana", "in Oil", "Baked", "Dip"]),
    ]
    assert (found[0].also, found[0].recipes) == ("Aubergine", 9)


def test_another_name_is_what_a_term_found_by_it_is_ranked_on() -> None:
    eggplant, berry = uuid.uuid4(), uuid.uuid4()
    found = gather(
        "auber",
        [],
        [
            (berry, "Sauberry", 50, _titled("Jam")),
            (eggplant, "Eggplant", 2, _titled("Dip")),
        ],
        [],
        other_names={eggplant: "Aubergine"},
    )
    # Aubergine begins with the letters; Sauberry only has them, for all
    # its recipes.
    assert [t.term for t in found] == ["Eggplant", "Sauberry"]


async def _found(c, typed: str) -> int:
    response = await c.get("/api/search", params={"q": typed})
    assert response.status_code == 200, response.text
    return response.json()["total"]


async def test_an_ingredient_is_found_by_another_name(people, client, adb) -> None:
    mo = await people("mo", role="moderator")
    book = await _book(mo, "Plain Cakes")
    await _recipe(mo, book, "Parmigiana", "12", ["Eggplant", "Egg"])
    await _recipe(mo, book, "Aubergine Dip", "14", ["Eggplant"])
    await _recipe(mo, book, "Sponge", "20")
    assert _terms(await _asked(client, "auber")) == [
        ("Aubergine", "word", [("Dip", "Plain Cakes", "14")]),
    ]
    await adb.execute(
        text(
            "INSERT INTO ingredient_aliases (ingredient_id, name, match_key, region)"
            " SELECT id, 'Aubergine', 'aubergine', 'UK' FROM ingredients WHERE name = 'Eggplant'"
        )
    )
    search_index.reset()
    index = await _asked(client, "auber")
    assert _terms(index) == [
        (
            "Eggplant",
            "ingredient",
            [("Dip", "Plain Cakes", "14"), ("Parmigiana", "Plain Cakes", "12")],
        ),
    ]
    assert (index["groups"][0]["also"], index["total"]) == ("Aubergine", 2)
    # Found by its own name, it doesn't say another.
    assert (await _asked(client, "eggp"))["groups"][0]["also"] is None


async def test_see_them_all_finds_as_many_as_the_index_counted(people, client, adb) -> None:
    mo = await people("mo", role="moderator")
    con = await people("con", role="contributor")
    ann = await people("ann")
    book, days = await _book(mo, "Plain Cakes"), await _book(mo, "Quince Days")
    await _recipe(mo, book, "Quince Curd", "12", ["Quince", "Egg"])
    await _recipe(mo, book, "Roast Pork", "40", ["Quince", "Pork"])
    await _recipe(mo, days, "Sponge", "7")
    await _recipe(mo, book, "Harlequin Cake", "90")
    await _recipe(con, book, "Waiting Stew", "91", ["Quince", "Pork"])
    made = await ann.post("/api/sources/family", json={"title": "Quince Box", "acknowledged": True})
    assert made.status_code == 200, made.text
    stew = await ann.post(
        f"/api/sources/{made.json()['id']}/recipes",
        json={"title": "Nana's Stew", "ingredients": ["Pork"]},
    )
    assert stew.status_code == 201, stew.text
    await adb.execute(
        text(
            "INSERT INTO ingredient_aliases (ingredient_id, name, match_key)"
            " SELECT id, 'Coing', 'coing' FROM ingredients WHERE name = 'Quince'"
        )
    )
    counted = {}
    for who, c in (("nobody", client), ("con", con), ("ann", ann), ("mo", mo)):
        for typed in ("quin", "pork", "coing", "quince pork", "plain cake", "days", "zz"):
            total = (await _asked(c, typed))["total"]
            assert total == await _found(c, typed), (who, typed)
            counted[who, typed] = total
    # And the counts aren't all nought, or all alike: by title, ingredient
    # and book (4); with the one waiting (5); with a family's own (5).
    assert [counted[who, "quin"] for who in ("nobody", "con", "ann", "mo")] == [4, 5, 5, 5]
    assert [counted[who, "pork"] for who in ("nobody", "con", "ann")] == [1, 2, 2]
    assert counted["nobody", "coing"] == 2
    # Each word somewhere: no title has the two together.
    assert (counted["nobody", "quince pork"], counted["con", "quince pork"]) == (1, 2)
    assert counted["nobody", "zz"] == 0


async def test_more_words_than_a_search_takes_have_no_index(people, client) -> None:
    mo = await people("mo", role="moderator")
    await _recipe(mo, await _book(mo, "Plain Cakes"), "A B C D E F G H I J K", "12")
    assert (await _asked(client, "a b c d e f g h i j"))["total"] == 1
    assert await _asked(client, "a b c d e f g h i j k") == {"groups": [], "total": 0}
