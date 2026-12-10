"""The admin overview's numbers about the catalog, for moderators.

The first (*Ray's equipment spec, 2026-11-15*: "the admin overview shows
how many recipes have equipment recorded, as a percentage"). A recipe's
equipment is recorded when it lists a need or says it needs nothing
special; one nobody has looked at is neither (needs.py).

It counts the recipes anyone can see: published, in a published source
that isn't a private collection. A recipe in someone's family collection
is counted nowhere, so the numbers are the same for every moderator and
say nothing of what a moderator can't see. Recipes waiting for review
aren't counted either: the share is of the catalog as it's published.

Then the counts beside the overview's rows that no other request the page
makes would give it (*Ray's redesign spec, 2026-12-08*: "compact rows with
counts"). Each counts what its own page lists, by that page's rule: the
changes are those the list of changes shows this moderator (history.py),
so one in a family collection is counted for nobody. Merged books and
shops are administrators' pages, and their counts are null for a
moderator.
"""

from datetime import timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import exists, func, or_, select

from openlarder import visibility
from openlarder.auth import ModeratorUser
from openlarder.db import Session
from openlarder.models import (
    BookMerge,
    BookRequest,
    Proposal,
    Recipe,
    RecipeEquipment,
    Revision,
    Shop,
    User,
)
from openlarder.routers import book_requests, history, shops

router = APIRouter(prefix="/api/admin/overview", tags=["admin"])


def share(part: int, whole: int) -> str:
    """A part of a whole as a percentage to say in a sentence: "12%".

    Rounded to a whole number, except at the ends, where rounding would
    say something untrue: one recipe of ten thousand is "under 1%" and not
    "0%", and all but one is "over 99%" and not "100%". Nothing of nothing
    is no share at all, and the empty string.
    """
    if whole <= 0:
        return ""
    if part <= 0:
        return "0%"
    if part >= whole:
        return "100%"
    percent = 100 * part / whole
    if percent < 1:
        return "under 1%"
    if percent > 99:
        return "over 99%"
    # Halves go up, as people round them: round() would call 12.5 twelve.
    return f"{(200 * part + whole) // (2 * whole)}%"


class EquipmentRecorded(BaseModel):
    # Published recipes anyone can see, and those of them with equipment
    # recorded: a need listed, or nothing special said.
    recipes: int
    recorded: int
    # `recorded` of `recipes`, as share() says it; empty with no recipes.
    share: str


class Overview(BaseModel):
    equipment: EquipmentRecorded
    # Changes contributors have proposed that wait for a moderator, and
    # books asked for that nobody has taken up (a claim gone quiet is open
    # again, as on the requests' page).
    proposals: int
    requests: int
    # Changes in the last 24 hours, of those the list of changes shows:
    # a day's worth whatever the reader's time zone, where "today" would
    # be the server's.
    changes: int
    # Everyone above user, as the people's page lists with nothing typed.
    people: int
    # Merges still standing, and the shops and producers listed; null for
    # a moderator, whose pages these aren't.
    merges: int | None
    shops: int | None


@router.get("", response_model=Overview)
async def overview(moderator: ModeratorUser, session: Session) -> Overview:
    has_needs = exists().where(RecipeEquipment.recipe_id == Recipe.id)
    recipes, recorded = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(or_(Recipe.equipment_checked, has_needs)),
            )
            .select_from(Recipe)
            # What someone signed out sees, whoever is asking.
            .where(visibility.recipes_seen_by(None))
        )
    ).one()

    async def count(of, *where) -> int:
        return await session.scalar(select(of).where(*where)) or 0

    admin = moderator.at_least("admin")
    return Overview(
        equipment=EquipmentRecorded(
            recipes=recipes, recorded=recorded, share=share(recorded, recipes)
        ),
        proposals=await count(func.count(Proposal.id), Proposal.status == "open"),
        requests=await count(func.count(BookRequest.id), book_requests.is_open()),
        changes=await count(
            func.count(Revision.change_id.distinct()),
            history.shown_to(moderator),
            Revision.at > func.now() - timedelta(hours=24),
        ),
        people=await count(func.count(User.id), User.role != "user"),
        merges=await count(func.count(BookMerge.id), BookMerge.undone_at.is_(None))
        if admin
        else None,
        shops=await count(func.count(Shop.id), Shop.kind.in_(shops.KINDS)) if admin else None,
    )
