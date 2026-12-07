"""The order titles are listed in: A to Z without a leading "A", "An" or
"The". *Ray, 2026-12-06: "We also have to sort ignoring articles, a an
the".* So "The Joy of Cooking" is under J, and "A Modern Way to Eat" under
M, as a library or a bookshop files them.

One rule, said twice: as SQL for ORDER BY (`key`) and as Python for a
list sorted here (`of`). tests/test_title_order.py holds them to the same
answers.

What it does not do: other languages' articles ("Le", "La", "Il", "Der")
stay, since in English "La" or "Il" can begin a title as a name; an
article after a quotation mark or a number stays too ("'The' Cookbook").
A title that is only "The" or "A" keeps it: there's nothing after it to
file under.

No index for it. Measured 2026-12-07 on 20,000 made-up titles, a quarter
each with "The" and "A" (the live catalog has about 19,000 recipes):
ordering by this took 19 to 21 ms, against 17 ms by lower(title) alone.
An expression index would only pay where a list is ordered and cut short
before it's read, and the lists that are (a page of books) are small.
"""

import re

from sqlalchemy import func
from sqlalchemy.sql.elements import ColumnElement

# Postgres's regular expressions and Python's read this the same: \s is
# whitespace in both, and the flag makes it case-blind.
LEADING_ARTICLE = r"^(the|an|a)\s+"
_LEADING = re.compile(LEADING_ARTICLE, re.IGNORECASE)


def key(column: ColumnElement[str]) -> ColumnElement[str]:
    """The column as it's sorted: lower case, any leading article gone."""
    return func.lower(func.regexp_replace(column, LEADING_ARTICLE, "", "i"))


def of(title: str) -> str:
    """The same, for a title in Python."""
    return _LEADING.sub("", title, count=1).lower()
