"""The countries each cuisine is of, for a map of someone's cookbooks.

*Ray, 2026-12-06: "put someone's cookbooks on a map... so they can see all
their cookbooks that have cuisine from a country". Asked how a cuisine
knows its country: each cuisine names its countries, set by moderators; a
regional one names several.* `tags.countries` is ISO 3166 codes, from the
list in openlarder/countries.py (Natural Earth's); only a cuisine has any.

The fourteen cuisines 0032 began with are given theirs. Ray chose the two
regional ones' lists (2026-12-06): Mediterranean, the main Mediterranean
cuisines; Middle Eastern, the Levant, the Gulf, Iran, Iraq, Turkey and
Egypt. The rest are one country each; Korean is South Korea and Chinese is
China (*Claude's choices*), which a moderator can widen.

Revision ID: 0087
Revises: 0086
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0087"
down_revision: str | None = "0086"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STARTING = {
    "American": ["US"],
    "Chinese": ["CN"],
    "French": ["FR"],
    "Greek": ["GR"],
    "Indian": ["IN"],
    "Italian": ["IT"],
    "Japanese": ["JP"],
    "Korean": ["KR"],
    "Mediterranean": ["ES", "FR", "IT", "GR", "TR", "LB", "MA", "TN", "HR", "CY", "MT"],
    "Mexican": ["MX"],
    "Middle Eastern": [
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
    ],
    "Spanish": ["ES"],
    "Thai": ["TH"],
    "Vietnamese": ["VN"],
}


def upgrade() -> None:
    op.add_column(
        "tags",
        sa.Column(
            "countries",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_tags_countries_only_cuisines"),
        "tags",
        "kind = 'cuisine' OR cardinality(countries) = 0",
    )
    op.create_check_constraint(
        op.f("ck_tags_countries_are_codes"),
        "tags",
        "array_to_string(countries, ',') ~ '^([A-Z]{2}(,[A-Z]{2})*)?$'",
    )
    # A seed, not an edit: kept out of the history (0061's trigger), as
    # 0061's own tags were. A moderator's changes after are in it.
    op.execute("ALTER TABLE tags DISABLE TRIGGER record_revision")
    for name, codes in STARTING.items():
        op.execute(
            sa.text(
                "UPDATE tags SET countries = :codes WHERE kind = 'cuisine' AND name = :name"
            ).bindparams(sa.bindparam("codes", codes, type_=postgresql.ARRAY(sa.Text())), name=name)
        )
    op.execute("ALTER TABLE tags ENABLE TRIGGER record_revision")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tags_countries_are_codes"), "tags", type_="check")
    op.drop_constraint(op.f("ck_tags_countries_only_cuisines"), "tags", type_="check")
    op.drop_column("tags", "countries")
