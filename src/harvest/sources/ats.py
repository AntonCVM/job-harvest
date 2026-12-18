"""ATS board readers: how to list all of a company's postings on each platform.

Each platform declares three things:

- `from_url`: from any URL of the company on that platform (the application page, the board,
  a resource loaded from the tenant) to the URL of its listing: the API, the RSS or the page
  that enumerates the postings. It is a rule, so it proves nothing on its own: a board only
  counts when reading it works (`harvest boards` checks that).
- `read`: the listing → list[Posting].
- optionally, what has to be fetched from each posting's page: the description, when the
  listing does not bring it, and the literal link to the application form.

Which endpoint serves each platform is checked against real boards (2026-09-26): Teamtailor
with its own domain serves `/jobs.rss`; Bizneo, Viterbit, HiringRoom and Factorial list their
postings in the HTML, without JavaScript. The form comes literally in Ashby (the API gives
`applyUrl`), Viterbit, HiringRoom and Personio (a link on the posting's page); in Teamtailor,
Bizneo and Factorial it does not, and it is left empty.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

from ..http import Client
from ..model import Company, Posting


def _day(s: object) -> str:
    return str(s)[:10] if s else ""


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _text(el: Any) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def _site_root(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme or 'https'}://{p.netloc}" if p.netloc else ""


# Hosts of an ATS's static resources: they prove the platform, but they are nobody's board.
_CDN = re.compile(r"^(?:assets|images|cdn|static)[\w-]*\.|-cdn\.", re.I)


def _tenant(url: str) -> str:
    """The root of the company's careers site, or "" if the URL is from the ATS's CDN."""
    host = urlsplit(url).netloc
    return "" if not host or _CDN.search(host) else _site_root(url)


# --- platforms with an API or a feed ---------------------------------------------------------


def _greenhouse_url(url: str) -> str | None:
    m = re.search(
        r"(?:boards(?:-api)?|job-boards(?:\.eu)?)\.greenhouse\.io/(?:v1/boards/)?"
        r"([\w-]+)",
        url,
    )
    return (
        f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs?content=true" if m else None
    )


def _greenhouse(cl: Client, c: Company, listing: str) -> list[Posting]:
    data: Any = cl.get_json(listing)
    return [
        Posting(
            c,
            j["title"],
            j["absolute_url"],
            (j.get("location") or {}).get("name", ""),
            _day(j.get("updated_at")),
            _plain(j.get("content", "")),
            "greenhouse",
        )
        for j in data.get("jobs", [])
    ]


def _lever_url(url: str) -> str | None:
    m = re.search(r"(?:jobs|api)\.lever\.co/(?:v0/postings/)?([\w-]+)", url)
    return f"https://api.lever.co/v0/postings/{m.group(1)}?mode=json" if m else None


def _lever(cl: Client, c: Company, listing: str) -> list[Posting]:
    data: Any = cl.get_json(listing)
    return [
        Posting(
            c,
            j["text"],
            j["hostedUrl"],
            (j.get("categories") or {}).get("location", ""),
            _day(j.get("createdAt")),
            j.get("descriptionPlain", ""),
            "lever",
            form_url=j.get("applyUrl", ""),
        )
        for j in data
    ]


def _ashby_url(url: str) -> str | None:
    m = re.search(r"(?:jobs\.ashbyhq\.com/|api\.ashbyhq\.com/posting-api/job-board/)([\w.-]+)", url)
    return f"https://api.ashbyhq.com/posting-api/job-board/{m.group(1)}" if m else None


def _ashby(cl: Client, c: Company, listing: str) -> list[Posting]:
    data: Any = cl.get_json(listing)
    return [
        Posting(
            c,
            j["title"],
            j["jobUrl"],
            j.get("location", ""),
            _day(j.get("publishedAt")),
            _plain(j.get("descriptionHtml", "")),
            "ashby",
            form_url=j.get("applyUrl", ""),
        )
        for j in data.get("jobs", [])
    ]


def _workable_url(url: str) -> str | None:
    m = re.search(r"apply\.workable\.com/(?:api/v1/widget/accounts/)?([\w-]+)", url)
    return f"https://apply.workable.com/api/v1/widget/accounts/{m.group(1)}" if m else None


def _workable(cl: Client, c: Company, listing: str) -> list[Posting]:
    data: Any = cl.get_json(listing)
    out = []
    for j in data.get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        out.append(
            Posting(
                c,
                j["title"],
                j["url"],
                loc,
                _day(j.get("published_on")),
                _plain(j.get("description", "")),
                "workable",
            )
        )
    return out


def _recruitee_url(url: str) -> str | None:
    m = re.search(r"([\w-]+)\.recruitee\.com", url)
    return f"https://{m.group(1)}.recruitee.com/api/offers/" if m else None


def _recruitee(cl: Client, c: Company, listing: str) -> list[Posting]:
    data: Any = cl.get_json(listing)
    return [
        Posting(
            c,
            j["title"],
            j["careers_url"],
            j.get("location", ""),
            _day(j.get("created_at")),
            _plain(j.get("description", "")),
            "recruitee",
        )
        for j in data.get("offers", [])
    ]


def _smartrecruiters_url(url: str) -> str | None:
    m = re.search(
        r"(?:(?:jobs|careers)\.smartrecruiters\.com/|"
        r"api\.smartrecruiters\.com/v1/companies/)([\w-]+)",
        url,
    )
    return (
        f"https://api.smartrecruiters.com/v1/companies/{m.group(1)}/postings?limit=100"
        if m
        else None
    )


def _smartrecruiters(cl: Client, c: Company, listing: str) -> list[Posting]:
    slug = re.search(r"/companies/([\w-]+)/", listing)
    data: Any = cl.get_json(listing)
    return [
        Posting(
            c,
            j["name"],
            f"https://jobs.smartrecruiters.com/{slug.group(1) if slug else ''}/{j['id']}",
            (j.get("location") or {}).get("city", ""),
            _day(j.get("releasedDate")),
            "",
            "smartrecruiters",
        )
        for j in data.get("content", [])
    ]


def _workday_url(url: str) -> str | None:
    m = re.search(
        r"([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:wday/cxs/[\w-]+/)?"
        r"(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)",
        url,
    )
    if not m:
        return None
    tenant, wd, site = m.groups()
    return f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"


def _workday(cl: Client, c: Company, listing: str) -> list[Posting]:
    m = re.match(r"(https://[^/]+)/wday/cxs/[\w-]+/([\w-]+)/jobs", listing)
    base, site = (m.group(1), m.group(2)) if m else ("", "")
    data: Any = cl.post_json(
        listing, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}
    )
    return [
        Posting(
            c,
            j["title"],
            f"{base}/{site}{j['externalPath']}",
            j.get("locationsText", ""),
            "",
            "",
            "workday",
        )
        for j in data.get("jobPostings", [])
    ]


def _teamtailor_url(url: str) -> str | None:
    """The RSS lives at the root of the careers site, also with a custom domain
    (careers.letmino.ai/jobs.rss): whoever passes the URL has already proven the platform."""
    base = _tenant(url)
    return f"{base}/jobs.rss" if base else None


def _teamtailor(cl: Client, c: Company, listing: str) -> list[Posting]:
    root = ET.fromstring(cl.get_text(listing, use_cache=False))
    return [
        Posting(
            c,
            it.findtext("title", ""),
            it.findtext("link", ""),
            "",
            _pubdate(it.findtext("pubDate", "")),
            _plain(it.findtext("description", "")),
            "teamtailor",
        )
        for it in root.iter("item")
    ]


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def _pubdate(s: str) -> str:
    """ "Mon, 21 Sep 2026 10:00:00 +0200" → 2026-09-21. No locale: the RSS is in English."""
    m = re.search(r"(\d{1,2}) (\w{3}) (\d{4})", s)
    if not m or m.group(2).lower() not in _MONTHS:
        return ""
    return f"{m.group(3)}-{_MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"


def _personio_url(url: str) -> str | None:
    base = _tenant(url)
    return f"{base}/xml" if base else None


def _personio(cl: Client, c: Company, listing: str) -> list[Posting]:
    base = _site_root(listing)
    root = ET.fromstring(cl.get_text(listing, use_cache=False))
    out = []
    for pos in root.iter("position"):
        pid = pos.findtext("id", "")
        desc = " ".join(_plain(d.findtext("value", "")) for d in pos.iter("jobDescription"))
        out.append(
            Posting(
                c,
                pos.findtext("name", ""),
                f"{base}/job/{pid}",
                pos.findtext("office", ""),
                _day(pos.findtext("createdAt", "")),
                desc,
                "personio",
            )
        )
    return out


# --- platforms that list their postings in the HTML ------------------------------------------


def _html(cl: Client, listing: str) -> Any:
    return BeautifulSoup(cl.get_text(listing, use_cache=False), "lxml")


def _bizneo_url(url: str) -> str | None:
    base = _tenant(url)
    return f"{base}/jobs" if base else None


def _bizneo(cl: Client, c: Company, listing: str) -> list[Posting]:
    return [
        Posting(
            c,
            _text(a.select_one(".title")),
            urljoin(listing, str(a["href"])),
            _text(a.select_one(".details")),
            "",
            "",
            "bizneo",
        )
        for a in _html(cl, listing).select("a.job-card[href]")
    ]


def _viterbit_url(url: str) -> str | None:
    base = _tenant(url)
    return f"{base}/" if base else None


def _viterbit(cl: Client, c: Company, listing: str) -> list[Posting]:
    out = []
    for a in _html(cl, listing).select("a.vb-job-title[href]"):
        place = a.parent.select_one(".la-map-marker") if a.parent else None
        out.append(
            Posting(
                c,
                _text(a),
                urljoin(listing, str(a["href"])),
                _text(place.parent) if place else "",
                "",
                "",
                "viterbit",
            )
        )
    return out


def _hiringroom_url(url: str) -> str | None:
    base = _tenant(url)
    # bare hiringroom.com is where the shared form lives, not a company's board
    return f"{base}/jobs" if base and urlsplit(base).netloc != "hiringroom.com" else None


def _hiringroom(cl: Client, c: Company, listing: str) -> list[Posting]:
    out = []
    for a in _html(cl, listing).find_all("a", href=re.compile(r"/jobs/get_vacancy/[a-f0-9]+/?$")):
        title = _text(a.select_one(".name__vacancy"))
        if title:  # the other links to the vacancy are buttons with no data
            p = a.select_one("p.card-text")
            out.append(
                Posting(c, title, urljoin(listing, str(a["href"])), _text(p), "", "", "hiringroom")
            )
    return out


def _factorial_url(url: str) -> str | None:
    base = _tenant(url)
    return f"{base}/" if base else None


def _factorial(cl: Client, c: Company, listing: str) -> list[Posting]:
    """Each posting is a row: title and two columns, the team and where ("Híbrido", sometimes
    without a city). The team is not a location: it is left out."""
    out = []
    for li in _html(cl, listing).select("li.job-offer-item[data-job-postings-url]"):
        title = li.select_one(".factorial__headingFontFamily")
        cols = li.select("div.flex-grow")
        out.append(
            Posting(
                c,
                _text(title),
                str(li["data-job-postings-url"]),
                _text(cols[-1]) if cols else "",
                "",
                "",
                "factorial",
            )
        )
    return out


# --- each posting's page: description and literal form --------------------------------------

_BLOCKS = ["p", "li", "div", "ul", "ol", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]


def page_text(html: str, selector: str = "") -> str:
    """The visible text of a posting's page, without navigation or forms: it is the
    description when the listing does not bring it. With `selector`, only that block and with
    its line breaks, if the platform marks where the description is."""
    s = BeautifulSoup(html, "lxml")
    if selector and (block := s.select_one(selector)):
        # One line per block; what sits inside a line (a bold run) stays in it.
        for br in block.find_all("br"):
            br.replace_with("\n")
        for el in block.find_all(_BLOCKS):
            el.append("\n")
        lines = (re.sub(r"\s+", " ", ln).strip() for ln in block.get_text().splitlines())
        return "\n".join(ln for ln in lines if ln)
    for t in s(["script", "style", "noscript", "nav", "header", "footer", "form", "svg"]):
        t.decompose()
    return re.sub(r"\s+", " ", s.get_text(" ", strip=True)).strip()


_AGO = re.compile(r"\bhace (\d+) (hora|día|dia|semana)s?\b", re.I)
_UNIT = {
    "hora": timedelta(hours=1),
    "día": timedelta(days=1),
    "dia": timedelta(days=1),
    "semana": timedelta(weeks=1),
}


def ago(text: str, read_at: datetime, until: str = "") -> str:
    """ "hace 12 días" → the date, counting from when the page was read. Only hours, days and
    weeks: "hace 1 mes" is anything between 30 and 59 days, and that is not a date. With
    `until`, only what comes before that text (the header, not the description)."""
    if until and (i := text.find(until)) >= 0:
        text = text[:i]
    m = _AGO.search(text)
    if not m:
        return ""
    return (read_at - int(m.group(1)) * _UNIT[m.group(2).lower()]).date().isoformat()


def _viterbit_date(html: str, read_at: datetime) -> str:
    """Viterbit says "hace 20 días" in the posting's header, before "Descripción"."""
    return ago(page_text(html), read_at, until="Descripción")


def _link(pattern: str) -> Callable[[str, str], str]:
    """A finder for the form link on the posting's page: the first href that matches `pattern`
    (formatted with the posting's path), made absolute. "" if it does not appear."""

    def find(url: str, html: str) -> str:
        path = re.escape(urlsplit(url).path.rstrip("/"))
        rx = re.compile(pattern.format(path=path))
        for a in BeautifulSoup(html, "lxml").find_all("a", href=True):
            if rx.search(str(a["href"])):
                return urljoin(url, str(a["href"]))
        return ""

    return find


@dataclass(frozen=True)
class Reader:
    from_url: Callable[[str], str | None]
    read: Callable[[Client, Company, str], list[Posting]]
    # What has to be fetched from the posting's page, if the listing does not bring it.
    description_on_page: bool = False
    description_selector: str = ""  # the description's block, if the platform marks it
    # The publication date, if it is only on the page (and sometimes only relative).
    date_on_page: Callable[[str, datetime], str] | None = None
    form: Callable[[str, str], str] | None = None


READERS: dict[str, Reader] = {
    "ashby": Reader(_ashby_url, _ashby),
    "bizneo": Reader(_bizneo_url, _bizneo, description_on_page=True),
    # Factorial sometimes returns 404 to whoever does not present as a browser, on the posting's
    # page and on the listing: that day the note comes out without a description, with a notice,
    # and is completed with `harvest status describe`. We do not impersonate anyone (AGENTS.md).
    "factorial": Reader(
        _factorial_url, _factorial, description_on_page=True, description_selector=".styledText"
    ),
    "greenhouse": Reader(_greenhouse_url, _greenhouse),
    "hiringroom": Reader(
        _hiringroom_url,
        _hiringroom,
        description_on_page=True,
        form=_link(
            r"hiringroom\.com/jobs/get_vacancy/[a-f0-9]+/"
            r"candidates/new"
        ),
    ),
    "lever": Reader(_lever_url, _lever),
    "personio": Reader(_personio_url, _personio, form=_link(r"{path}/apply$")),
    "recruitee": Reader(_recruitee_url, _recruitee),
    "smartrecruiters": Reader(_smartrecruiters_url, _smartrecruiters),
    "teamtailor": Reader(_teamtailor_url, _teamtailor),
    "viterbit": Reader(
        _viterbit_url,
        _viterbit,
        description_on_page=True,
        form=_link(r"{path}/apply/?$"),
        date_on_page=_viterbit_date,
    ),
    "workable": Reader(_workable_url, _workable),
    "workday": Reader(_workday_url, _workday),
}


def listing_from_slug(ats: str, slug: str, site: str = "") -> str | None:
    """For the listed companies that carry `ats` + `ats_slug` (<config>/companies.toml,
    detect): the tenant's canonical URL, which `from_url` turns into a listing."""
    canon = {
        "greenhouse": f"https://boards.greenhouse.io/{slug}",
        "lever": f"https://jobs.lever.co/{slug}",
        "ashby": f"https://jobs.ashbyhq.com/{slug}",
        "workable": f"https://apply.workable.com/{slug}",
        "recruitee": f"https://{slug}.recruitee.com",
        "smartrecruiters": f"https://jobs.smartrecruiters.com/{slug}",
        "teamtailor": f"https://{slug}.teamtailor.com",
        "personio": f"https://{slug}.jobs.personio.de",
        "workday": f"https://{slug}.wd3.myworkdayjobs.com/{site or slug}",
        "factorial": f"https://{slug}.factorial.es",
    }.get(ats)
    reader = READERS.get(ats)
    return reader.from_url(canon) if canon and reader else None
