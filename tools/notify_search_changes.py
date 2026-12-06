# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Notify Bing IndexNow when a canonical page on the public site changes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ORIGIN = "https://openontograph.org"
HOST = "openontograph.org"
KEY = "212caaa58f134b5eb11de12a441cb78b"  # Public IndexNow ownership file.
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def fetch(url, *, data=None):
    headers = {"User-Agent": "OnToGraPh site publication monitor"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    return urlopen(Request(url, headers=headers, data=data), timeout=30)


def page_digest(url):
    with fetch(url) as response:
        if response.url != url or response.headers.get_content_type() != "text/html":
            raise ValueError(f"Expected a canonical HTML page at {url}")
        return sha256(response.read()).hexdigest()


def public_page(url):
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.netloc == HOST
        and not parts.fragment
        and parts.path.lower().split("/")[1] not in {"ontograph", "research-room", "studio"}
    )


def main(state_file):
    with fetch(f"{ORIGIN}/sitemap.xml") as response:
        root = ElementTree.parse(response).getroot()
    urls = sorted({element.text for element in root.findall(f"{NS}url/{NS}loc")})
    if not urls or not all(public_page(url) for url in urls):
        raise ValueError("Expected public OnToGraPh URLs in the sitemap")

    previous = json.loads(state_file.read_text()) if state_file.exists() else None
    with ThreadPoolExecutor(max_workers=4) as pool:
        current = dict(zip(urls, pool.map(page_digest, urls)))
    changed = []
    if previous is not None:
        changed = [url for url in urls if current[url] != previous.get(url)]
        # A page may still exist after leaving the sitemap. Notify only confirmed removals.
        for url in sorted(previous.keys() - current.keys()):
            if not public_page(url):
                raise ValueError("Unexpected URL in the previous snapshot")
            try:
                with fetch(url):
                    pass
            except HTTPError as error:
                if error.code not in (404, 410):
                    raise
                changed.append(url)

    if changed:
        key_url = f"{ORIGIN}/{KEY}.txt"
        with fetch(key_url) as response:
            if response.read().decode().strip() != KEY:
                raise ValueError("IndexNow ownership file did not match")
        for start in range(0, len(changed), 10000):
            batch = changed[start:start + 10000]
            payload = {"host": HOST, "key": KEY, "keyLocation": key_url, "urlList": batch}
            with fetch("https://www.bing.com/indexnow", data=json.dumps(payload).encode()) as response:
                if response.status not in (200, 202):
                    raise RuntimeError(f"Unexpected IndexNow response {response.status}")
                print(f"IndexNow HTTP {response.status} for {len(batch)} changed URLs")
    if previous != current:
        temporary = state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(current, sort_keys=True) + "\n")
        temporary.replace(state_file)
    print(f"Checked {len(urls)} published pages. Submitted {len(changed)} URLs.")
    if previous is None:
        print("Stored the initial snapshot.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state_file", type=Path)
    main(parser.parse_args().state_file)
