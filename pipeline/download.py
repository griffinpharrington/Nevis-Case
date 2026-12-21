"""Download the SEC monthly Registered Investment Adviser files, Dec 2021 to Dec 2026.

Reads the SEC data page, finds every link labeled
"Registered Investment Advisers, <Month> <Year>", keeps the months in range and saves
each file to data/raw/ as YYYY-MM_<original name>. Months the SEC published with no
data (Oct and Nov 2025, posted as PDFs) are skipped.

The SEC requires automated downloads to identify themselves with a User-Agent that
gives a name and email (https://www.sec.gov/os/accessing-edgar-data). Set it first:

    export SEC_USER_AGENT="Your Name your.email@example.com"
    python pipeline/download.py

Files already present are skipped, so the script can be rerun safely.
"""
import os
import re
import ssl
import sys
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import certifi

PAGE = ("https://www.sec.gov/data-research/sec-markets-data/"
        "information-about-registered-investment-advisers-exempt-reporting-advisers")
START, END = "2021-12", "2026-12"
RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"
# Use certifi's certificate bundle so HTTPS works on any machine, including Macs whose
# Python was installed from python.org without its certificates.
SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
LABEL = re.compile(r"^Registered Investment Advisers?,?\s+([A-Za-z]+)\s+(\d{4})", re.I)


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self._href, self._text = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((" ".join("".join(self._text).split()), self._href))
            self._href = None


def fetch(url, agent):
    return urlopen(Request(url, headers={"User-Agent": agent}), timeout=120, context=SSL_CONTEXT).read()


def main():
    agent = os.environ.get("SEC_USER_AGENT")
    if not agent:
        sys.exit('Set SEC_USER_AGENT first, e.g. export SEC_USER_AGENT="Jane Doe jane@example.com"')
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    parser = LinkParser()
    parser.feed(fetch(PAGE, agent).decode("utf-8", "replace"))

    targets = []
    for text, href in parser.links:
        m = LABEL.match(text)
        if not m or not href:
            continue
        month = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%B %Y").strftime("%Y-%m")
        if START <= month <= END and not href.lower().endswith(".pdf"):
            targets.append((month, urljoin(PAGE, href)))
    print(f"Found {len(targets)} Registered files between {START} and {END}.")

    for month, url in sorted(targets):
        dest = RAW_DIR / f"{month}_{url.rsplit('/', 1)[-1]}"
        if dest.exists():
            continue
        dest.write_bytes(fetch(url, agent))
        print(f"{month}  {dest.name}  {dest.stat().st_size / 1e6:.1f} MB", flush=True)
        time.sleep(1)  # stay well under the SEC's limit of 10 requests per second


if __name__ == "__main__":
    main()
