"""What cuisine a typed word names. *Ray, 2026-12-06: a new cuisine is typed
and reviewed, and a country typed becomes its cuisine ("india -> indian").*

In order, case and spacing aside:

1. A cuisine there is already: "korean", Korean.
2. A country: the cuisine of that country alone if there is one ("South
   Korea", Korean; "Mexico", Mexican; but "Malta", Maltese, not
   Mediterranean), else its adjective (cuisine_adjectives.py: "india",
   Indian, of India). A country nobody lives in has none.
3. An adjective: "moroccan", Moroccan, of Morocco; "Congolese", of both
   Congos.
4. Anything else, as typed, a capital to each word ("cajun", Cajun), of no
   country until a moderator gives it some.

A pure function, so the rules are tested without a database.
"""

import uuid
from dataclasses import dataclass

from openlarder.countries import COUNTRIES
from openlarder.cuisine_adjectives import ADJECTIVES

MAX_NAME = 60


@dataclass(frozen=True)
class Cuisine:
    """One there is: its id, name and countries."""

    id: uuid.UUID
    name: str
    countries: tuple[str, ...]


@dataclass(frozen=True)
class Named:
    name: str
    countries: tuple[str, ...]
    # The cuisine there is already, if it's one.
    existing: uuid.UUID | None = None


class NoCuisine(ValueError):
    """What was typed names no cuisine: said to the person who typed it."""


def _of(c: Cuisine) -> Named:
    return Named(c.name, c.countries, c.id)


def _capitalised(text: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in text.split(" "))


def name_cuisine(typed: str, cuisines: list[Cuisine]) -> Named:
    text = " ".join(typed.split())
    if not text:
        raise NoCuisine("Type a cuisine, or a country.")
    if len(text) > MAX_NAME:
        raise NoCuisine(f"A cuisine's name is at most {MAX_NAME} letters.")
    key = text.casefold()
    by_name = {c.name.casefold(): c for c in cuisines}
    if key in by_name:
        return _of(by_name[key])
    country = next((code for code, name in COUNTRIES.items() if name.casefold() == key), None)
    if country:
        alone = next((c for c in cuisines if c.countries == (country,)), None)
        if alone:
            return _of(alone)
        if country not in ADJECTIVES:
            raise NoCuisine(f"{COUNTRIES[country]} has no cuisine of its own.")
        key = ADJECTIVES[country].casefold()
        if key in by_name:
            return _of(by_name[key])
    codes = tuple(sorted(code for code, a in ADJECTIVES.items() if a.casefold() == key))
    if codes:
        return Named(ADJECTIVES[codes[0]], codes)
    return Named(_capitalised(text), ())
