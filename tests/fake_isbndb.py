"""A stand-in for ISBNdb's API and its images (isbndb.py): books by ISBN, as
tests set them, and the images at their addresses."""

from urllib.parse import parse_qs

import httpx2

KEY = "test-isbndb-key"
IMAGES = "https://images.isbndb.com/covers/"
JPEG = b"\xff\xd8\xff\xe0fake-isbndb-jpeg"


class FakeIsbndb:
    def __init__(self) -> None:
        self.books: dict[str, dict] = {}
        self.images: dict[str, bytes] = {}
        self.asked: list[list[str]] = []
        self.fetched: list[str] = []
        self.auth: set[str] = set()
        self.fail_with: int | None = None

    def add(self, isbn13: str, **book) -> dict:
        image = f"{IMAGES}{isbn13}.jpg"
        record = {
            "isbn13": isbn13,
            "title": "Pink Cake",
            "title_long": "Pink Cake: Bakes for Every Day",
            "publisher": "Norton",
            "date_published": "2023-05-02",
            "pages": 240,
            "binding": "Hardcover",
            "authors": ["Ann Author", "Co Writer"],
            "image": image,
            **book,
        }
        self.books[isbn13] = record
        self.images[image] = JPEG
        return record

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.fail_with:
            return httpx2.Response(self.fail_with)
        if request.url.host == "api2.isbndb.com":
            self.auth.add(request.headers.get("authorization", ""))
            isbns = parse_qs(request.content.decode())["isbns"][0].split(",")
            self.asked.append(isbns)
            data = [self.books[i] for i in isbns if i in self.books]
            if not data:
                return httpx2.Response(404, json={"errorMessage": "Not Found"})
            return httpx2.Response(200, json={"total": len(data), "data": data})
        self.fetched.append(str(request.url))
        image = self.images.get(str(request.url))
        if image is None:
            return httpx2.Response(404)
        return httpx2.Response(200, content=image, headers={"content-type": "image/jpeg"})
