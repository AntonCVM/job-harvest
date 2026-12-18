"""Given a company's website: find its careers page and, if it uses a known ATS, which one.

Strategy: home page → links whose text or href smell of jobs → look on the home page and on
those pages for an ATS domain. No JavaScript: what is not in the HTML is not seen, and that
is an accepted limit of the MVP.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .http import Client
from .model import Company

CAREERS_HINT = re.compile(
    r"empleo|emprego|careers?|jobs?|trabaja|traballa|únete|unete|talent|vacantes|"
    r"ofertas|join[- ]us|work[- ]with[- ]us|oportunidades|recruit",
    re.I,
)

# (ats, regex with group 1 = slug, optional group 2 = site)
ATS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("greenhouse", re.compile(r"(?:boards|job-boards(?:\.eu)?)\.greenhouse\.io/([A-Za-z0-9_-]+)")),
    ("greenhouse", re.compile(r"boards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]+)")),
    ("lever", re.compile(r"jobs\.lever\.co/([A-Za-z0-9_-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_-]+)")),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9_-]+)")),
    ("recruitee", re.compile(r"([A-Za-z0-9-]+)\.recruitee\.com")),
    ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)")),
    ("teamtailor", re.compile(r"([A-Za-z0-9-]+)\.teamtailor\.com")),
    ("personio", re.compile(r"([A-Za-z0-9-]+)\.jobs\.personio\.(?:de|com)")),
    ("factorial", re.compile(r"([A-Za-z0-9-]+)\.factorial(?:hr)?\.(?:es|com)")),
    (
        "workday",
        re.compile(
            r"([A-Za-z0-9-]+)\.wd\d+\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)"
        ),
    ),
]


def find_ats(text: str) -> tuple[str, str, str]:
    """(ats, slug, site) of the first pattern found in the text, or ('', '', '')."""
    for ats, rx in ATS_PATTERNS:
        m = rx.search(text)
        if m:
            site = m.group(2) if m.lastindex and m.lastindex >= 2 else ""
            return ats, m.group(1), site
    return "", "", ""


def careers_candidates(base_url: str, html: str, limit: int = 3) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    seen: list[str] = []
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        text = a.get_text(" ", strip=True)
        if CAREERS_HINT.search(text) or CAREERS_HINT.search(href):
            url = urljoin(base_url, href)
            if (
                url.startswith("http")
                and url not in seen
                and not url.lower().endswith((".pdf", ".jpg", ".png"))
            ):
                seen.append(url)
        if len(seen) >= limit:
            break
    return seen


def detect(client: Client, c: Company) -> Company:
    """Returns a copy of the company with careers_url and ats filled in if they were found."""
    if not c.web:
        return c
    try:
        home = client.get_text(c.web)
    except Exception as e:  # noqa: BLE001
        print(f"  ! {c.name}: home page unreachable ({e.__class__.__name__})")
        return c

    ats, slug, site = find_ats(home)
    candidates = careers_candidates(c.web, home)
    careers = candidates[0] if candidates else ""

    for url in candidates:
        if ats:
            break
        try:
            page = client.get_text(url)
        except Exception:  # noqa: BLE001
            continue
        ats, slug, site = find_ats(url + "\n" + page)
        if ats:
            careers = url

    out = Company(**{**c.__dict__})
    out.careers_url = c.careers_url or careers
    if ats and not c.ats:
        out.ats, out.ats_slug, out.ats_site = ats, slug, site
    return out
