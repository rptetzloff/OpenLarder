"""Writes src/openlarder/countries.py, the countries a cuisine can name,
from Natural Earth's countries at 1:50m (release v5.1.2).

    python scripts/countries.py

*Ray, 2026-12-06: each cuisine names its countries, for a map of someone's
cookbooks.* The map's outlines will come from the same release, so a
country a cuisine can name is one the map can draw. Natural Earth is in the
public domain: "No permission is needed to use Natural Earth", and
"Crediting the authors is unnecessary" (its terms of use, read 2026-12-06).

At 1:50m it has 242 countries and territories; at 1:110m, 177, without
Singapore, Malta, Hong Kong or Bahrain, each a cuisine of its own. A code
is its ISO_A2_EH, which gives France, Norway and Kosovo theirs where
ISO_A2 has -99; three it gives none (Somaliland, Northern Cyprus, the
Siachen Glacier) aren't nameable. A name is the shorter of NAME_LONG and
NAME_EN, leaving out one abbreviated with a full stop: NAME_LONG alone gave
"Dem. Rep. Korea" and "Republic of Korea", and NAME_EN alone "People's
Republic of China"; NAME abbreviates ("Antigua and Barb.").
"""

import json
import sys
import urllib.request
from pathlib import Path

RELEASE = "v5.1.2"
URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    f"{RELEASE}/geojson/ne_50m_admin_0_countries.geojson"
)
OUT = Path(__file__).resolve().parents[1] / "src" / "openlarder" / "countries.py"


def _name(props: dict) -> str:
    named = [n for n in (props["NAME_EN"], props["NAME_LONG"]) if "." not in n]
    return min(named or [props["NAME_EN"]], key=len)


def countries(features: list[dict]) -> dict[str, str]:
    """Where several share a code (Australia, with its Indian Ocean
    Territories and the Ashmore and Cartier Islands, all AU), the name is
    the one whose own ISO_A2 is that code: the rest are drawn as part of
    it."""
    found: dict[str, str] = {}
    own: set[str] = set()
    for feature in features:
        props = feature["properties"]
        code = props["ISO_A2_EH"]
        if code == "-99":
            continue
        assert len(code) == 2 and code.isascii() and code.isupper(), code
        mine = props["ISO_A2"] == code
        assert not (mine and code in own), code
        if mine or code not in found:
            found[code] = _name(props)
        if mine:
            own.add(code)
    return dict(sorted(found.items(), key=lambda kv: kv[1].casefold()))


def main() -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "OpenLarder/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    found = countries(data["features"])
    lines = [
        '"""The countries a cuisine can name, by ISO 3166 code, A to Z by name.',
        "",
        f"Written by scripts/countries.py from Natural Earth {RELEASE} (public domain);",
        'run it again rather than editing this by hand."""',
        "",
        "COUNTRIES: dict[str, str] = {",
        *(
            f"    {json.dumps(code)}: {json.dumps(name, ensure_ascii=False)},"
            for code, name in found.items()
        ),
        "}",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{len(found)} countries written to {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
