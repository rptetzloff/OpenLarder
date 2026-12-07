"""A stand-in for Hardcover's API and its images (hardcover.py): editions'
covers by ISBN, as tests set them, and the images at those addresses."""

import json

import httpx2

TOKEN = "test-hardcover-token"
ASSETS = "https://assets.hardcover.app/edition/"
# The smallest JPEG and PNG a browser would show: their first bytes are
# enough for a test of what's served.
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"
PNG = b"\x89PNG\r\n\x1a\nfake-png"


class FakeHardcover:
    def __init__(self) -> None:
        # ISBN to the image's address.
        self.covers: dict[str, str] = {}
        self.images: dict[str, tuple[bytes, str]] = {}
        self.asked: list[list[str]] = []
        self.fetched: list[str] = []
        self.auth: set[str] = set()
        self.fail_with: int | None = None

    def add(self, isbn13: str, name: str = "a", png: bool = False) -> str:
        url = f"{ASSETS}{isbn13}/{name}.{'png' if png else 'jpeg'}"
        self.covers[isbn13] = url
        self.images[url] = (PNG, "image/png") if png else (JPEG, "image/jpeg")
        return url

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.fail_with:
            return httpx2.Response(self.fail_with)
        if request.url.host == "api.hardcover.app":
            self.auth.add(request.headers.get("authorization", ""))
            isbns = json.loads(request.content)["variables"]["isbns"]
            self.asked.append(isbns)
            editions = [
                {"isbn_13": i, "image": {"url": self.covers[i]} if i in self.covers else None}
                for i in isbns
                if i in self.covers
            ]
            return httpx2.Response(200, json={"data": {"editions": editions}})
        self.fetched.append(str(request.url))
        image = self.images.get(str(request.url))
        if image is None:
            return httpx2.Response(404)
        return httpx2.Response(200, content=image[0], headers={"content-type": image[1]})
