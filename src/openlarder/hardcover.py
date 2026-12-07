"""Book covers from Hardcover (hardcover.app), beside Open Library's.

*Ray, 2026-12-06: "the covers on openlibrary are horrible"; shown both side
by side for the 86 of the public dump's books Hardcover knows, "way better
covers generally".* Measured that day: Hardcover had a cover for 82 of
those editions, 13 of them where Open Library has none, and real covers
for about a dozen where Open Library's is a scan of a blank title page.
It was wrong for three (an author's photo, a placeholder, a person).

Only an edition's own image, by its ISBN: never the image of the book
Hardcover files the edition under, since its grouping is as wrong as
Open Library's in places (it put Plenty under Plenty More). And only
covers: its titles and editions wait on whether its data may go into the
ODbL dumps, which Ray is asking.

Its API terms (docs, 22 October 2026) ask a site with ads not to load its
images from Hardcover but to keep and serve them itself, which
routers/covers.py does, and to have a takedown policy, since its images
are uploaded by its members (the Terms' Copyright section, and the form
for it, routers/takedowns.py). Without a token
(OPENLARDER_HARDCOVER_TOKEN) nothing is asked and covers are Open
Library's, as before. The free plan allows 5,000 requests a day, 60 a
minute; one request looks up many ISBNs.
"""

import hashlib
import logging

import httpx2

log = logging.getLogger(__name__)

API = "https://api.hardcover.app/v1/graphql"
# Where its images are; nothing else is fetched, whatever the API says.
ASSETS = "https://assets.hardcover.app/"
USER_AGENT = "OpenLarder/0.1 (https://openlarder.com; privacy@openlarder.com)"
TIMEOUT = 10.0
# ISBNs a request: one top-level field, so one request against the limits,
# however many; kept to what a query can answer in its 30 seconds.
BATCH = 100

QUERY = """
query($isbns: [String!]) {
  editions(where: {isbn_13: {_in: $isbns}}) {
    isbn_13
    image { url }
  }
}
"""


class Unavailable(RuntimeError):
    pass


async def covers_for(
    isbns: list[str], token: str, transport: httpx2.AsyncBaseTransport | None = None
) -> dict[str, str | None]:
    """Each ISBN asked, with its edition's cover on Hardcover, or None when
    it has none or doesn't know the ISBN."""
    found: dict[str, str | None] = dict.fromkeys(isbns)
    auth = token if token.lower().startswith("bearer ") else f"Bearer {token}"
    async with httpx2.AsyncClient(
        transport=transport,
        headers={"User-Agent": USER_AGENT, "authorization": auth},
        timeout=TIMEOUT,
    ) as client:
        for start in range(0, len(isbns), BATCH):
            batch = isbns[start : start + BATCH]
            try:
                response = await client.post(
                    API, json={"query": QUERY, "variables": {"isbns": batch}}
                )
            except httpx2.HTTPError as exc:
                raise Unavailable(f"Hardcover could not be reached: {exc!r}") from exc
            body = response.json() if response.status_code == 200 else {}
            if response.status_code != 200 or body.get("errors") or "data" not in body:
                raise Unavailable(f"Hardcover answered {response.status_code}: {str(body)[:300]}")
            for edition in body["data"]["editions"]:
                url = (edition.get("image") or {}).get("url")
                if edition.get("isbn_13") in found and url and url.startswith(ASSETS):
                    found[edition["isbn_13"]] = url
    return found


def digest(url: str) -> str:
    """A cover's part of its address here: a new image is a new address, so
    the old one may be cached for good."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


async def fetch_cover(
    url: str, transport: httpx2.AsyncBaseTransport | None = None
) -> tuple[bytes, str]:
    """The image and its type."""
    if not url.startswith(ASSETS):
        raise Unavailable(f"not a Hardcover image: {url}")
    async with httpx2.AsyncClient(
        transport=transport, headers={"User-Agent": USER_AGENT}, timeout=15.0
    ) as client:
        try:
            response = await client.get(url)
        except httpx2.HTTPError as exc:
            raise Unavailable(f"Hardcover's images could not be reached: {exc!r}") from exc
    kind = response.headers.get("content-type", "").split(";")[0]
    if response.status_code != 200 or kind not in ("image/jpeg", "image/png", "image/webp"):
        raise Unavailable(f"Hardcover's images answered {response.status_code} ({kind}) for {url}")
    return response.content, kind
