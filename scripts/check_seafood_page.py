#!/usr/bin/env python3
"""Verify that Hugo's SEAFOOD page and the published Pages site are usable."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin
from urllib.request import Request, urlopen

ARTICLE = "news/2026-11-seafood-press-release/"
SOURCE = Path("content") / ARTICLE / "index.md"
PANEL = re.compile(r'\{\{< coverage-list title="([^"]+)" >\}\}([\s\S]*?)\{\{< /coverage-list >\}\}')


class CoverageHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.panels = []
        self.panel = None
        self.summary = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "details" and "coverage-list" in (attrs.get("class") or "").split():
            if self.panel is not None:
                raise ValueError("Unexpected nested coverage panel")
            self.panel = {"text": "", "items": 0, "open": "open" in attrs}
        elif self.panel is not None:
            if tag == "summary":
                self.summary = True
            elif tag == "li":
                self.panel["items"] += 1

    def handle_data(self, data):
        if self.panel is not None and self.summary:
            self.panel["text"] += data

    def handle_endtag(self, tag):
        if tag == "summary":
            self.summary = False
        elif tag == "details" and self.panel is not None:
            self.panels.append(self.panel)
            self.panel = None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def normalized(text):
    return re.sub(r"\s+", "", text)


def verify(read, expected):
    home = read("")
    require("<html" in home.lower(), "Homepage is not HTML")
    require(not ("Local Development" in home and "Repository Structure" in home),
            "Homepage appears to be the repository README rather than the Hugo site")
    news = read("news/")
    require("<html" in news.lower() and "News" in news,
            "News index is missing or not the expected page")
    article = read(ARTICLE)
    require("SEAFOOD" in article, "SEAFOOD article content missing")
    parser = CoverageHTML()
    parser.feed(article)
    parser.close()
    require(parser.panel is None, "Unclosed coverage panel")
    require(len(parser.panels) == len(expected),
            f"Expected {len(expected)} coverage panels, found {len(parser.panels)}")
    for panel, (title, count) in zip(parser.panels, expected):
        require(normalized(panel["text"]) == normalized(f"{title} ({count})"),
                f"Wrong summary for {title}: {panel['text']!r}")
        require(panel["items"] == count,
                f"{title}: expected {count} list items, found {panel['items']}")
        require(not panel["open"], f"{title}: should be initially collapsed")
        print(f"OK: {title} ({count})")
    print(f"Verified homepage, news index, and {sum(count for _, count in expected)} coverage entries.")


def main():
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--public-dir", type=Path)
    group.add_argument("--url")
    ap.add_argument("--attempts", type=int, default=1)
    args = ap.parse_args()
    expected = [(title, len(re.findall(r"^-[ \t]+[^ \t\r\n]", body, re.M)))
                for title, body in PANEL.findall(SOURCE.read_text(encoding="utf-8"))]
    require(bool(expected), "No coverage panels found in Markdown")
    if args.public_dir is not None:
        verify(lambda path: (args.public_dir / path / "index.html").read_text(encoding="utf-8"), expected)
        return

    for attempt in range(1, args.attempts + 1):
        try:
            def read(path):
                url = urljoin(args.url.rstrip("/") + "/", path)
                req = Request(url + f"?pages-check={time.time_ns()}",
                              headers={"User-Agent": "UedaGroupPagesCheck/1.0",
                                       "Cache-Control": "no-cache"})
                with urlopen(req, timeout=15) as res:
                    print(f"HTTP {res.status}: {res.geturl()}", flush=True)
                    return res.read().decode("utf-8", errors="replace")
            verify(read, expected)
            return
        except Exception as exc:
            print(f"Public verification attempt {attempt}/{args.attempts}: {exc}",
                  file=sys.stderr, flush=True)
            if attempt < args.attempts:
                time.sleep(15)
    sys.exit("Public website verification failed after deployment.")


if __name__ == "__main__":
    main()
