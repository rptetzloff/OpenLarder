"""Writes web/src/worldmap.json, the outlines for the map of someone's
cookbooks, from Natural Earth's countries at 1:50m (release v5.1.2): the
same release scripts/countries.py takes the countries from, so each country
a cuisine can name has an outline.

    python scripts/world_map.py            # fetches the release from GitHub
    python scripts/world_map.py DIR        # or reads its two files from DIR

*Ray, 2026-12-06: a shaded world map, tap a country.* Natural Earth is in
the public domain ("No permission is needed to use Natural Earth"; its
terms of use, read 2026-12-06).

**Disputed places** (*Ray, 2026-12-06: "the most neutral approach"*). Natural
Earth draws a border where control is on the ground; its separate layer of
breakaway and disputed areas (Kashmir, Crimea, Western Sahara, the Golan
Heights and 24 others) is drawn here over the countries, as places of no
country's: hatched, never shaded with anyone's books, and over their land so
tapping one doesn't choose the country it's drawn in. *Claude's reading of
"most neutral".* Somaliland, Northern Cyprus and the Siachen Glacier, which
Natural Earth gives no code, are only drawn that way.

Projected to Equal Earth, which keeps each country's area true, so a
country near a pole isn't drawn larger than one at the equator (Mercator
draws Greenland as Africa's size; it's a fourteenth). Simplified to a
tolerance of TOLERANCE units in a map 1000 wide, and an island smaller than
MIN_AREA left out unless it's all the country has: measured, 2026-12-06,
in the size of the file written (see TOLERANCE below). A country smaller than
DOT across is given a dot, so it can be seen and tapped.
"""

import json
import math
import sys
import urllib.request
from pathlib import Path

RELEASE = "v5.1.2"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{RELEASE}/geojson/"
COUNTRIES = "ne_50m_admin_0_countries.geojson"
DISPUTED = "ne_50m_admin_0_breakaway_disputed_areas.geojson"
OUT = Path(__file__).resolve().parents[1] / "web" / "src" / "worldmap.json"

WIDTH = 1000.0
# Measured 2026-12-06, the file written and gzipped: 0.2 and 0.5, 229 KB
# (83 KB); 0.35 and 1, 154 KB (57 KB); 0.5 and 1, 124 KB (46 KB); 0.8 and
# 2, 92 KB (33 KB). 0.5 and 1 drawn at twice the page's width still has
# the Danish islands, the Aegean's and Japan's; 0.8 began losing coast.
TOLERANCE = 0.5
MIN_AREA = 1.0
DOT = 6.0

# Equal Earth (Šavrič, Patterson and Jenny, 2018).
A1, A2, A3, A4 = 1.340264, -0.081106, 0.000893, 0.003796
M = math.sqrt(3) / 2
X_MAX = 2.7066299836960743  # x at longitude 180, latitude 0
Y_MAX = 1.3173627591574133  # y at latitude 90
SCALE = WIDTH / (2 * X_MAX)
HEIGHT = round(2 * Y_MAX * SCALE, 1)


def project(lon: float, lat: float) -> tuple[float, float]:
    lam, phi = math.radians(lon), math.radians(lat)
    theta = math.asin(M * math.sin(phi))
    t2 = theta * theta
    t6 = t2 * t2 * t2
    x = (2 * math.sqrt(3) * lam * math.cos(theta)) / (
        3 * (A1 + 3 * A2 * t2 + t6 * (7 * A3 + 9 * A4 * t2))
    )
    y = theta * (A1 + A2 * t2 + t6 * (A3 + A4 * t2))
    return (x + X_MAX) * SCALE, (Y_MAX - y) * SCALE


def _simplify(points: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    """Douglas-Peucker, without recursion (a coast has thousands of points)."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = points[first], points[last]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        far, at = -1.0, -1
        for i in range(first + 1, last):
            px, py = points[i]
            if length == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                d = abs(dy * px - dx * py + bx * ay - by * ax) / length
            if d > far:
                far, at = d, i
        if far > tolerance:
            keep[at] = True
            stack += [(first, at), (at, last)]
    return [p for p, k in zip(points, keep, strict=True) if k]


def _area(ring: list[tuple[float, float]]) -> float:
    return abs(
        sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True))
        / 2
    )


def _polygons(geometry: dict) -> list[list[list[list[float]]]]:
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    return geometry["coordinates"]


def _rings(features: list[dict]) -> list[list[tuple[float, float]]]:
    """Each outer ring and hole, projected and simplified; small islands left
    out, unless that would leave nothing."""
    rings = []
    for feature in features:
        for polygon in _polygons(feature["geometry"]):
            for ring in polygon:
                # Simplified closed (its first point again at the end), so
                # the farthest point from its start is kept, then opened.
                closed = [project(lon, lat) for lon, lat in ring]
                whole, simpler = closed[:-1], _simplify(closed, TOLERANCE)[:-1]
                # An islet simplified to a line keeps its points: a country
                # of one (Nauru, Tuvalu) still has a shape for its dot.
                rings.append(simpler if len(simpler) >= 3 else whole)
    kept = [r for r in rings if _area(r) >= MIN_AREA]
    return kept or sorted(rings, key=_area, reverse=True)[:1]


def _path(rings: list[list[tuple[float, float]]]) -> str:
    def n(v: float) -> str:
        return f"{v:.1f}".rstrip("0").rstrip(".")

    return "".join("M" + "L".join(f"{n(x)} {n(y)}" for x, y in ring) + "Z" for ring in rings)


def _dot(rings: list[list[tuple[float, float]]]) -> list[float] | None:
    """The middle of its largest piece, when the whole is under DOT across."""
    xs = [x for r in rings for x, _ in r]
    ys = [y for r in rings for _, y in r]
    if max(max(xs) - min(xs), max(ys) - min(ys)) >= DOT:
        return None
    big = max(rings, key=_area)
    middle_x = sum(x for x, _ in big) / len(big)
    middle_y = sum(y for _, y in big) / len(big)
    return [round(middle_x, 1), round(middle_y, 1)]


def world_map(countries: list[dict], disputed: list[dict]) -> dict:
    by_code: dict[str, list[dict]] = {}
    for feature in countries:
        code = feature["properties"]["ISO_A2_EH"]
        if code != "-99":
            by_code.setdefault(code, []).append(feature)
    shapes = []
    for code in sorted(by_code):
        rings = _rings(by_code[code])
        shape = {"code": code, "d": _path(rings)}
        dot = _dot(rings)
        if dot:
            shape["dot"] = dot
        shapes.append(shape)
    places = []
    for feature in sorted(disputed, key=lambda f: f["properties"]["BRK_NAME"]):
        rings = _rings([feature])
        places.append({"name": feature["properties"]["BRK_NAME"], "d": _path(rings)})
    return {
        "release": RELEASE,
        "width": WIDTH,
        "height": HEIGHT,
        "countries": shapes,
        "disputed": places,
    }


def _load(name: str, folder: Path | None) -> list[dict]:
    if folder:
        return json.loads((folder / name).read_text(encoding="utf-8"))["features"]
    request = urllib.request.Request(BASE + name, headers={"User-Agent": "OpenLarder/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)["features"]


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    found = world_map(_load(COUNTRIES, folder), _load(DISPUTED, folder))
    text = json.dumps(found, ensure_ascii=False, separators=(",", ":")) + "\n"
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(
        f"{len(found['countries'])} countries, {len(found['disputed'])} disputed places,"
        f" {len(text.encode()):,} bytes, to {OUT}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
