"""Writes src/openlarder/cuisine_adjectives.py: each country's cuisine, as
its adjective (India, Indian), for a cuisine typed as a country.

    python scripts/cuisine_adjectives.py

*Ray, 2026-12-06: "country can be named but would transorm to the
adjectival -> india -> indian"; asked, a fixed list checked once.* The
adjectives are Wikidata's English demonyms (property P1549), which are CC0
("All structured data ... is released into the public domain under Creative
Commons Zero"; Wikidata:Licensing, read 2026-12-06), for the countries in
openlarder/countries.py.

Wikidata has one for 156 of the 237, several for 66 (Spain's "Spaniard" and
"Spanish") and none for 15. PICKS chooses among Wikidata's; CHANGED gives
the rest, and replaces single ones that don't read as a cuisine; Ray checked both lists
(2026-12-06: "go generally, but yes, admin can override", so a moderator
can change a name on approving it). NONE are places nobody lives, which
have no cuisine. A pick that's no longer among Wikidata's values for its
country stops the script, so a change there is looked at, not taken.
"""

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from openlarder.countries import COUNTRIES  # noqa: E402

OUT = ROOT / "src" / "openlarder" / "cuisine_adjectives.py"
QUERY = """SELECT ?code (GROUP_CONCAT(DISTINCT ?d; separator="|") AS ?ds) WHERE {
  ?c wdt:P297 ?code .
  OPTIONAL { ?c wdt:P1549 ?d . FILTER(LANG(?d) = "en") }
} GROUP BY ?code"""

# Where Wikidata has several: the one that reads as a cuisine.
PICKS = {
    "AL": "Albanian",
    "AG": "Antiguan",
    "AR": "Argentine",
    "AU": "Australian",
    "AZ": "Azerbaijani",
    "BM": "Bermudian",
    "BA": "Bosnian",
    "BW": "Botswanan",
    "BR": "Brazilian",
    "BF": "Burkinabè",
    "CA": "Canadian",
    "CV": "Cape Verdean",
    "KM": "Comorian",
    "CR": "Costa Rican",
    "DK": "Danish",
    "EC": "Ecuadorian",
    "GQ": "Equatorial Guinean",
    "SZ": "Swazi",
    "FI": "Finnish",
    "GU": "Guamanian",
    "GW": "Bissau-Guinean",
    "HK": "Hong Kong",
    "IR": "Iranian",
    "IL": "Israeli",
    "CI": "Ivorian",
    "KZ": "Kazakh",
    "XK": "Kosovar",
    "KG": "Kyrgyz",
    "LA": "Lao",
    "LV": "Latvian",
    "LS": "Basotho",
    "LU": "Luxembourgish",
    "MX": "Mexican",
    "MD": "Moldovan",
    "MC": "Monégasque",
    "MN": "Mongolian",
    "MM": "Burmese",
    "NP": "Nepali",
    "NC": "New Caledonian",
    "NZ": "New Zealand",
    "NG": "Nigerian",
    "MP": "Chamorro",
    "PH": "Filipino",
    "RW": "Rwandan",
    "KN": "Kittitian",
    "VC": "Vincentian",
    "SC": "Seychellois",
    "SI": "Slovenian",
    "SB": "Solomon Islands",
    "SO": "Somali",
    "ES": "Spanish",
    "ST": "Santomean",
    "TW": "Taiwanese",
    "TM": "Turkmen",
    "AE": "Emirati",
    "GB": "British",
    "US": "American",
    "UZ": "Uzbek",
    "VU": "Ni-Vanuatu",
    "VE": "Venezuelan",
    "ZM": "Zambian",
    "ZW": "Zimbabwean",
}
# Not among Wikidata's, or where it has none: Ray's check, 2026-12-06.
CHANGED = {
    "BN": "Bruneian",
    "IS": "Icelandic",
    "UA": "Ukrainian",
    "SA": "Saudi",
    "FO": "Faroese",
    "MO": "Macanese",
    "EH": "Sahrawi",
    "SH": "Saint Helenian",
    "AX": "Åland",
    "FK": "Falkland Islands",
    "GG": "Guernsey",
    "JE": "Jersey",
    "NF": "Norfolk Island",
    "BL": "Saint Barthélemy",
    "PM": "Saint Pierre and Miquelon",
    "VG": "British Virgin Islands",
    "VI": "US Virgin Islands",
    "WF": "Wallisian and Futunan",
    # Dominica and the Dominican Republic are both "Dominican" to Wikidata.
    "DM": "Dominica",
    "LI": "Liechtenstein",
    "CK": "Cook Islands",
    "TC": "Turks and Caicos",
    "PN": "Pitcairn",
    "SX": "Sint Maarten",
    "MF": "Saint Martin",
}
# Nobody lives there, or Wikidata's word is another country's ("British").
NONE = {"AQ", "HM", "GS", "TF", "IO"}


def adjectives(demonyms: dict[str, set[str]]) -> dict[str, str]:
    found: dict[str, str] = {}
    for code in COUNTRIES:
        if code in NONE:
            continue
        if code in CHANGED:
            found[code] = CHANGED[code]
        elif code in PICKS:
            assert PICKS[code] in demonyms.get(code, set()), (code, demonyms.get(code))
            found[code] = PICKS[code]
        else:
            [only] = demonyms[code]
            found[code] = only
    assert not (PICKS.keys() | CHANGED.keys() | NONE) - COUNTRIES.keys()
    return found


def _wikidata() -> dict[str, set[str]]:
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": QUERY})
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "OpenLarder/0.1 (https://openlarder.com)",
            "Accept": "application/sparql-results+json",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        rows = json.load(response)["results"]["bindings"]
    found: dict[str, set[str]] = {}
    for row in rows:
        values = row.get("ds", {}).get("value", "")
        found.setdefault(row["code"]["value"], set()).update(v for v in values.split("|") if v)
    return found


def main() -> None:
    found = adjectives(_wikidata())
    lines = [
        '"""Each country\'s cuisine, as its adjective, by ISO 3166 code.',
        "",
        "Written by scripts/cuisine_adjectives.py from Wikidata (CC0), with the",
        'picks Ray checked; run it again rather than editing this by hand."""',
        "",
        "ADJECTIVES: dict[str, str] = {",
        *(
            f"    {json.dumps(code)}: {json.dumps(name, ensure_ascii=False)},"
            for code, name in sorted(found.items())
        ),
        "}",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{len(found)} adjectives written to {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
