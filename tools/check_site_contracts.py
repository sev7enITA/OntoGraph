# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Check the downloadable fixtures and reciprocal English/Chinese routes."""

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
ORIGIN = "https://openontograph.org/"


class LanguageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.language = None
        self.links = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "html":
            self.language = values.get("lang")
        elif tag == "link" and values.get("rel") == "alternate":
            self.links[values.get("hreflang")] = values.get("href")


def page(route):
    return SITE / (route + "index.html" if route.endswith("/") or not route else route)


def check_locales():
    routes = [
        ("", "zh/"),
        ("demo/", "demo/zh/"),
        ("changelog/", "zh/changelog/"),
        ("source-review/", "zh/source-review/"),
        ("wbs/", "wbs/zh/"),
        ("weights/", "weights/zh/"),
        ("guide/index.html", "guide/zh-Hans.html"),
    ]
    for section in ("explore", "journey"):
        for file in sorted((SITE / section).rglob("index.html")):
            route = file.parent.relative_to(SITE).as_posix() + "/"
            routes.append((route, "zh/" + route))
    for english, chinese in routes:
        for locale, route in (("en", english), ("zh-Hans", chinese)):
            parsed = LanguageLinks()
            parsed.feed(page(route).read_text(encoding="utf-8"))
            if parsed.language != locale:
                raise ValueError(f"{route} declares {parsed.language}, expected {locale}")
            for lang, target in (("en", english), ("zh-Hans", chinese)):
                link = parsed.links.get(lang)
                if not link or urljoin(ORIGIN + route, link) != ORIGIN + target:
                    raise ValueError(f"{route}: incorrect {lang} alternate {link}")


def check_fixtures():
    fixtures = {
        name: ROOT / "examples/adoption" / name
        for name in ("personal-library.json", "department-wbs.json", "wbs-glossary.csv")
    }
    for name, source in fixtures.items():
        if source.read_bytes() != (SITE / "guide" / name).read_bytes():
            raise ValueError(f"Stale guide fixture: {name}")
    fixtures.update(
        {
            "finance-close.json": ROOT / "examples/weighted/finance-close.json",
            "wbs-unresolved.json": SITE / "wbs/unresolved.json",
            "wbs-resolved.json": SITE / "wbs/resolved.json",
        }
    )
    with ZipFile(SITE / "guide/OnToGraPh-practical-guide.zip") as archive:
        for name, source in fixtures.items():
            if archive.read(name) != source.read_bytes():
                raise ValueError(f"Stale offline guide fixture: {name}")


if __name__ == "__main__":
    check_locales()
    check_fixtures()
