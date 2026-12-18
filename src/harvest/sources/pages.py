"""Careers pages without a known ATS: change detection by hash of the visible text.

It does not extract postings — there is no common structure that allows it without JavaScript
or per-company code. It says "this page changed since last time", which is what a human needs
to go and look.
"""

from __future__ import annotations

import hashlib
import re

from bs4 import BeautifulSoup

from ..http import Client
from ..model import Company

NOISE = re.compile(r"\d{1,2}[:/]\d{2}|\b20\d\d\b|cookie|csrf|nonce", re.I)


def page_hash(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        t.decompose()
    text = soup.get_text(" ", strip=True)
    text = NOISE.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return hashlib.sha256(text.encode()).hexdigest()


def current_hash(cl: Client, c: Company) -> str | None:
    if not c.careers_url:
        return None
    try:
        return page_hash(cl.get_text(c.careers_url, use_cache=False))
    except Exception as e:  # noqa: BLE001
        print(f"  ! {c.name}: {c.careers_url} ({e.__class__.__name__})")
        return None
