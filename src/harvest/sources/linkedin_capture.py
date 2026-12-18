"""LinkedIn postings from a page saved with web-capture, Super+Alt+A (live DOM).

No request to LinkedIn at all: only the file is read. The page carries two sources for the same
posting and both are used:

- The rendered DOM: title, company, top card (location, age, applicants, work mode,
  employment), description and the recruiter. It is the identity of what the user had in
  front of them. LinkedIn serves two different layouts today and both are read:
  - "ember": the split search view (`/jobs/search/?currentJobId=…`), with semantic classes
    (`.jobs-details`, `.jobs-apply-button`…).
  - "sdui": a posting's full page (`/jobs/view/<id>/`, e.g. from "Mis empleos"), with
    obfuscated classes; it anchors on ids (`JobDetails_AboutTheJob_<id>`), aria-labels,
    links and the `<title>`. The results view (`/jobs/search-results/?currentJobId=…`)
    is this same layout with the listing beside it: the open posting's links carry
    `currentJobId=<id>` instead of `/jobs/view/<id>`, and the other cards' links, their own.
- The internal API's JSON embedded in `<code id="bpr-guid-…">` on the initial load: exact
  dates, external application URL (ATS), reposts. Only the ember layout carries it, and it
  only counts if it is for the same posting: when navigating inside the split view the DOM
  changes and the blocks do not.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, Comment, Tag

from ..model import Company, Posting

JOB_URL = "https://www.linkedin.com/jobs/view/{id}/"
RELATIVE = re.compile(r"hace\s+(\d+)\s+(hora|día|dia|semana|mes|año|ano)", re.I)
UNIT_DAYS = {"hora": 0, "día": 1, "dia": 1, "semana": 7, "mes": 30, "año": 365, "ano": 365}
MODALITIES = ("En remoto", "Híbrido", "Presencial")
BLOCKS = {"p", "div", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}
EMPLOYMENT = ("jornada", "tiempo", "contrato", "prácticas", "practicas", "temporal", "voluntar")


class ParseError(Exception):
    pass


@dataclass
class Fields:
    """What each source knows. Empty = it does not know."""

    id: str = ""
    title: str = ""
    company: str = ""
    company_url: str = ""
    location: str = ""
    published: str = ""
    expires: str = ""
    description: str = ""
    modality: str = ""
    employment: str = ""
    applies: str = ""
    recruiter: str = ""
    recruiter_url: str = ""
    apply_url: str = ""
    ats_name: str = ""
    reposted_from: str = ""
    links: list[str] = field(default_factory=list)


def is_job_url(url: str) -> bool:
    return url.startswith("https://www.linkedin.com/jobs/")


def parse(html: str, saved_at: date | None = None) -> Posting:
    soup = BeautifulSoup(html, "lxml")
    dom = from_dom(soup, saved_at)
    if not dom.id or not dom.title:
        raise ParseError("cannot find the posting in the DOM (.jobs-details)")
    js = from_json(soup, dom.id)
    if js.id != dom.id:
        js = Fields()  # blocks of another posting (navigation in the split view): ignored
    return merge(dom, js)


def merge(dom: Fields, js: Fields) -> Posting:
    """The DOM wins on identity and on what only it sees; the JSON on exact dates and URLs."""
    c = Company(name=js.company or dom.company)
    return Posting(
        company=c,
        title=dom.title,
        url=JOB_URL.format(id=dom.id),
        location=js.location or dom.location,
        published=js.published or dom.published,
        description=js.description or dom.description,
        source="linkedin",
        id=f"linkedin:{dom.id}",
        modality=dom.modality,
        employment=dom.employment or js.employment,
        expires=js.expires,
        applies=dom.applies,
        recruiter=dom.recruiter,
        recruiter_url=dom.recruiter_url,
        apply_url=js.apply_url or dom.apply_url,
        ats_name=js.ats_name or dom.ats_name,
        company_url=js.company_url or dom.company_url,
        reposted_from=js.reposted_from,
    )


# --- DOM -----------------------------------------------------------------------------------


def _text(el: Tag | None) -> str:
    return el.get_text(" ", strip=True) if el else ""


def _block_text(el: Tag) -> str:
    """Text with line breaks only at block elements; inline ones (strong, a…) do not break."""
    out: list[str] = []
    for node in el.descendants:
        if isinstance(node, Tag):
            if node.name in BLOCKS:
                out.append("\n")
        elif isinstance(node, str) and not isinstance(node, Comment):
            out.append(node)
    text = "".join(out).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _relative_date(text: str, saved_at: date | None) -> str:
    m = RELATIVE.search(text)
    if not m or saved_at is None:
        return ""
    n, unit = int(m.group(1)), m.group(2).lower()
    return (saved_at - timedelta(days=n * UNIT_DAYS[unit])).isoformat()


def from_dom(soup: BeautifulSoup, saved_at: date | None = None) -> Fields:
    if soup.select_one(".jobs-details"):
        return _from_ember(soup, saved_at)
    if soup.select_one('[id^="JobDetails_AboutTheJob_"]'):
        return _from_sdui(soup, saved_at)
    return Fields()


def _of_this_posting(href: str, jid: str) -> bool:
    """A link that points at this posting and not at another one in the listing."""
    if f"/jobs/view/{jid}" in href:
        return True
    return parse_qs(urlparse(href).query).get("currentJobId") == [jid]


def _is_demand(text: str) -> bool:
    """ "Más de 100 solicitudes"; or, if one applies on the company's website, LinkedIn does not
    see the applications and counts clicks: "5 personas han hecho clic"."""
    t = text.lower()
    return "solicit" in t or "hecho clic" in t


def _classify_pill(f: Fields, text: str) -> None:
    if any(text.startswith(m) for m in MODALITIES):
        f.modality = text
    elif any(k in text.lower() for k in EMPLOYMENT):
        f.employment = text


def _apply_link(href: str) -> tuple[str, str]:
    """(apply_url, ats_name) from the Solicitar button's link. Easy Apply → ("", "LinkedIn")."""
    u = urlparse(href)
    # Two LinkedIn wrappers for the link to the company's website: /externalApply/ and, since
    # September 2026, the /safety/go/ redirect. Without unwrapping them, the domain is
    # linkedin.com and the posting would pass for Easy Apply, losing the ATS URL.
    if "externalApply" in u.path or u.path.startswith("/safety/go"):
        ext = parse_qs(u.query).get("url", [""])[0]
        return ext, ""
    if u.netloc.endswith("linkedin.com"):
        return "", "LinkedIn"
    return href, ""


def _from_ember(soup: BeautifulSoup, saved_at: date | None = None) -> Fields:
    f = Fields()
    root = soup.select_one(".jobs-details") or soup
    btn = root.select_one(".jobs-apply-button[data-job-id]")
    if btn:
        f.id = str(btn["data-job-id"])
    h1 = root.select_one("h1")
    f.title = _text(h1)
    if not f.id and h1:
        a = h1.select_one("a[href]")
        m = re.search(r"/jobs/view/(\d+)", str(a["href"])) if a else None
        f.id = m.group(1) if m else ""
    co = root.select_one(".job-details-jobs-unified-top-card__company-name")
    f.company = _text(co)
    a = co.select_one("a[href]") if co else None
    if a:
        f.company_url = re.sub(r"/life/?$", "/", str(a["href"]))

    tertiary = root.select_one(".job-details-jobs-unified-top-card__tertiary-description-container")
    spans = tertiary.select(":scope > span > span") if tertiary else []
    parts = [t for t in (_text(s) for s in spans) if t and t != "·"]
    if parts:
        f.location = parts[0]
    for p in parts:
        if RELATIVE.search(p):
            f.published = _relative_date(p, saved_at)
        elif _is_demand(p):
            f.applies = p

    for b in root.select(".job-details-fit-level-preferences button"):
        _classify_pill(f, _text(b.select_one("strong")) or _text(b))

    desc = root.select_one("#job-details")
    if desc:
        for h in desc.select("h2"):
            h.decompose()
        f.description = _block_text(desc)
        f.links = [str(a["href"]) for a in desc.select("a[href]")]

    name = root.select_one(".jobs-poster__name")
    if name:
        card = name.find_parent(class_="hirer-card__hirer-information")
        role = _text(card.select_one(".text-body-small")) if isinstance(card, Tag) else ""
        f.recruiter = f"{_text(name)} · {role}" if role else _text(name)
        link = name.find_parent("a")
        if isinstance(link, Tag) and link.has_attr("href"):
            f.recruiter_url = str(link["href"]).split("?")[0]
    return f


def _from_sdui(soup: BeautifulSoup, saved_at: date | None = None) -> Fields:
    f = Fields()
    about = soup.select_one('[id^="JobDetails_AboutTheJob_"]')
    assert about is not None
    f.id = str(about["id"]).rsplit("_", 1)[-1]

    # <title> = "Title | Company | LinkedIn"; it is the most stable thing in this layout
    parts = [p.strip() for p in (soup.title.get_text() if soup.title else "").split("|")]
    if len(parts) >= 3 and parts[-1] == "LinkedIn":
        f.title, f.company = parts[0], parts[1]
    co = soup.select_one('[aria-label^="Empresa, "]')
    if co:
        f.company = f.company or str(co["aria-label"]).split(",", 1)[1].strip()
        a = co.select_one("a[href]") or co.find_parent("a")
        if isinstance(a, Tag) and a.has_attr("href"):
            f.company_url = re.sub(r"/life/?$", "/", str(a["href"]))
    # top card: the block that contains the company; the title is the <p> after that block
    card = co
    while card is not None and not card.find(string=RELATIVE):
        card = card.parent
    if isinstance(card, Tag):
        if not f.title:
            ps = [t for t in (_text(p) for p in card.find_all("p")) if t and t != f.company]
            f.title = ps[0] if ps else ""
        for p in card.find_all("p"):
            spans = [t for t in (_text(sp) for sp in p.find_all("span", recursive=False)) if t]
            if spans and any(RELATIVE.search(t) for t in spans):
                f.location = spans[0] if not RELATIVE.search(spans[0]) else ""
                for t in spans:
                    if RELATIVE.search(t):
                        f.published = _relative_date(t, saved_at)
                    elif _is_demand(t):
                        f.applies = t
                break
    # Pills (work mode, employment) and the Solicitar button: links to the posting itself, anywhere
    # on the page; those of "Más empleos" and the listing's other cards point at other postings.
    for a in soup.select("a[href]"):
        href = str(a["href"])
        if not _of_this_posting(href, f.id):
            continue
        if "/apply" in href or "externalApply" in href:
            f.apply_url, f.ats_name = _apply_link(href)
        elif len(_text(a)) < 40:
            _classify_pill(f, _text(a))
    if not f.ats_name and not f.apply_url:
        ext = soup.select_one('a[aria-label^="Solicitar"][href]')
        if ext is not None:
            f.apply_url, f.ats_name = _apply_link(str(ext["href"]))
        elif soup.select_one('button[aria-label^="Solicitud sencilla"]'):
            f.ats_name = "LinkedIn"  # in the results view, Easy Apply is a button without a link

    for h in about.select("h2, button"):
        h.decompose()
    f.description = _block_text(about)
    f.links = [str(a["href"]) for a in about.select("a[href]")]

    slot = soup.select_one('[id^="JobDetailsPeopleWhoCanHelpSlot_"]')
    head = slot.find(string=re.compile("equipo de contrataci")) if slot else None
    block = head.find_parent(["p", "h2"]) if head else None
    link = block.find_next("a", href=re.compile("/in/")) if isinstance(block, Tag) else None
    if isinstance(link, Tag):
        texts = [t for t in (_text(p) for p in link.find_all("p")) if t]
        name = texts[0] if texts else ""
        role = next((t for t in texts[1:] if not t.startswith("•") and "Anunciante" not in t), "")
        f.recruiter = f"{name} · {role}" if role else name
        f.recruiter_url = str(link["href"]).split("?")[0]
    return f


# --- embedded JSON -----------------------------------------------------------------------------


def _blocks(soup: BeautifulSoup) -> list[dict[str, Any]]:
    out = []
    for c in soup.select('code[id^="bpr-guid-"]'):
        try:
            b = json.loads(c.get_text())
        except ValueError:
            continue
        if isinstance(b, dict) and isinstance(b.get("included"), list):
            out.append(b)
    return out


def _date(ms: Any) -> str:
    return datetime.fromtimestamp(int(ms) / 1000).date().isoformat() if ms else ""


def _urn_id(urn: Any) -> str:
    return str(urn).rsplit(":", 1)[-1] if urn else ""


def from_json(soup: BeautifulSoup, want_id: str = "") -> Fields:
    """Fields from the embedded JSON for the posting `want_id` (or the only one there is).

    The same entity appears in several blocks with different subsets of fields
    (the full view, the top card…): they are merged without a partial block overwriting
    with nulls what another one already said."""
    f = Fields()
    by_urn: dict[str, dict[str, Any]] = {}
    for b in _blocks(soup):
        for item in b["included"]:
            if isinstance(item, dict) and "entityUrn" in item:
                cur = by_urn.setdefault(str(item["entityUrn"]), {})
                cur.update({k: v for k, v in item.items() if v is not None or k not in cur})
    postings = [i for i in by_urn.values() if str(i.get("$type", "")).endswith(".jobs.JobPosting")]
    posting = next((i for i in postings if _urn_id(i.get("entityUrn")) == want_id), None)
    if posting is None and len(postings) == 1 and not want_id:
        posting = postings[0]
    if posting is None:
        return f
    f.id = _urn_id(posting.get("entityUrn"))
    f.title = str(posting.get("title") or "")
    f.published = _date(posting.get("originalListedAt") or posting.get("listedAt"))
    f.expires = _date(posting.get("expireAt"))
    desc = posting.get("description") or {}
    f.description = str(desc.get("text") or "") if isinstance(desc, dict) else ""
    f.apply_url = str(posting.get("companyApplyUrl") or "")
    if posting.get("repostedJob"):
        f.reposted_from = _urn_id(posting.get("repostedJobId"))
    cd = posting.get("companyDetails") or {}
    f.company = str(cd.get("name") or "")
    co = by_urn.get(str((cd.get("jobCompany") or {}).get("*company", "")))
    if co:
        f.company = str(co.get("name") or f.company)
        f.company_url = str(co.get("url") or "")
    geo = by_urn.get(str(posting.get("*location", "")))
    if geo:
        f.location = str(geo.get("defaultLocalizedName") or "")
    emp = by_urn.get(str(posting.get("*employmentStatus", "")))
    if emp:
        f.employment = str(emp.get("localizedName") or "")
    detail = by_urn.get(f"urn:li:fsd_jobSeekerApplicationDetail:{f.id}")
    if detail:
        f.ats_name = str(detail.get("applicantTrackingSystemName") or "")
        if not detail.get("onsiteApply"):
            f.apply_url = f.apply_url or str(detail.get("companyApplyUrl") or "")
        elif f.ats_name == "LinkedIn":
            f.apply_url = ""  # Easy Apply: there is no external ATS
    return f
