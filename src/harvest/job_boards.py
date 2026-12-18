"""Job boards: where each company lists its postings and through which channel you apply.

**The truth is the company note** (company_notes.py): each proven board is a `board` event in
its log, with the proof in the detail, and it stops counting with a `board-removed`. That way a
board checked by hand, or one that does not answer today, is not lost on the next pass.
`<data>/boards.csv` is the cache of what is in force in those notes, with how many postings it
listed and when it was last checked; `jobs` reads what is in force.

`harvest boards` checks what can be checked and records only what is **new or changed**
(listing, channel or contact): seeing the same again writes nothing. Candidates come from
three places:

- companies on the list with `ats` + `ats_slug` (<config>/companies.toml or detect);
- companies on the list with a careers page, whose platform is proven by the signatures of
  `platforms.py` (resources loaded from the ATS);
- notes with a `platform` event: companies that came through LinkedIn have a board too, even
  if they are not on the list.

A board with a platform gets in only if reading it works today and it lists some posting: the
proof is "N postings read from <listing>". With zero, "they have no openings" cannot be told
apart from "this is not the endpoint", so it stays pending. A company's own page, without an
ATS, always gets in (it is watched by hash, as before) and with its channel only if it is
literal: a form with an attachment or a `mailto:` on the page itself. What is not proven is not
written: it is listed as pending.

A board missing today does not prove it no longer counts (a network failure, a change of
shape), so the command does not remove it: it warns, and whoever looked at it records the
removal.
"""

from __future__ import annotations

import csv
import re
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from . import company_notes as cn
from . import tracking as trk
from .config import DATA, Config
from .http import Client
from .model import Company, slugify
from .platforms import EVENT, platform, resources
from .sources.ats import READERS, listing_from_slug

CSV = DATA / "boards.csv"
PAGE = ""  # platform of a company's own page, without an ATS
# The company-note events this module writes and reads, and how the company's own page is
# written in them (an empty attribute would read back as "?", no value).
BOARD, BOARD_REMOVED, PAGE_IN_NOTE = "board", "board-removed", "page"
_HR = re.compile(r"rrhh|hr|empleo|job|talent|cv|curricul|trabaj|people|career|selec|recruit", re.I)


@dataclass
class Board:
    company: str  # slug, the same the notes link: company: [[slug]]
    name: str
    platform: str  # from the vocabulary of [events.platform]; "" = the company's own page
    listing: str  # what is read to list postings: API, RSS or HTML; or the company's own page
    postings: int  # how many it listed when checked; -1 for a company's own page (unknown)
    channel: str  # ats | form | email | "" (no visible way to apply)
    contact: str  # a literal address from a mailto: on the page, if there is one
    proof: str  # the literal evidence of platform, listing or channel
    origin: str  # where it came from: list:<manual|mapatic|…> | note:<file>
    checked: str  # YYYY-MM-DD

    @property
    def key(self) -> str:
        return f"{self.company}:{self.platform or 'page'}"


FIELDS = [f.name for f in fields(Board)]


def read_csv(path: Path | None = None) -> list[Board]:
    path = path or CSV
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return [
            Board(**{**r, "postings": int(r["postings"] or -1)})  # type: ignore[arg-type]
            for r in csv.DictReader(f)
        ]


def write_csv(boards: list[Board], path: Path | None = None) -> None:
    path = path or CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for t in sorted(boards, key=lambda t: t.key):
            w.writerow(asdict(t))


@dataclass
class Result:
    boards: list[Board] = field(default_factory=list)
    pending: list[dict[str, str]] = field(default_factory=list)


def page_channel(url: str, html: str) -> tuple[str, str, str]:
    """(channel, contact, proof) of a company's own careers page, only from what is literal: a
    form with a file field, or a mailto: (the HR one if there are several)."""
    s = BeautifulSoup(html, "lxml")
    upload = next((i for f in s.find_all("form") for i in f.find_all("input", type="file")), None)
    emails = list(
        dict.fromkeys(  # a mailto: can carry several addresses: a@x,b@x
            c.strip().lower()
            for a in s.find_all("a", href=True)
            if str(a["href"]).lower().startswith("mailto:")
            for c in str(a["href"])[7:].split("?")[0].split(",")
        )
    )
    emails = [c for c in emails if "@" in c]
    contact = next((c for c in emails if _HR.search(c)), emails[0] if emails else "")
    proofs = []
    if upload is not None:
        proofs.append(f"form with attachment ({upload.get('name') or 'file'}) on {url}")
    if contact:
        proofs.append(f"mailto:{contact} on {url}")
    channel = "form" if upload is not None else "email" if contact else ""
    return channel, contact, "; ".join(proofs)


def _name_in_note(n: trk.Note) -> str:
    """The company's name as the source wrote it: the heading "# title — Company"."""
    m = re.search(r"^# .+ — (.+)$", n.path.read_text(), re.M)
    return m.group(1).strip() if m and slugify(m.group(1)) == n.company else n.company


def reason(e: Exception) -> str:
    """The reason a read failed, put so that it is clear what to do about it."""
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code in (401, 403):
            return (
                f"HTTP {code}: it does not serve job-harvest and we do not pose as a "
                "browser; look at it with dev-browser"
            )
        return f"HTTP {code}"
    return f"{e.__class__.__name__}: {e}" if str(e) else e.__class__.__name__


def _probe(cl: Client, name: str, plat: str, urls: list[str]) -> tuple[str, int, str]:
    """The first listing that can be read and lists some posting: (listing, postings, "").
    If none: ("", 0, reason)."""
    reader = READERS[plat]
    tried: list[str] = []
    failure = "no URL gives a listing"
    for url in urls:
        listing = reader.from_url(url)
        if not listing or listing in tried:
            continue
        tried.append(listing)
        try:
            n = len(reader.read(cl, Company(name), listing))
        except Exception as e:  # noqa: BLE001 — a board that is down does not stop the rest
            failure = f"{listing}: {reason(e)}"
            continue
        if n:
            return listing, n, ""
        failure = f"{listing}: lists 0 postings (no openings, or not the endpoint?)"
    return "", 0, failure


def build(
    cl: Client, companies: list[Company], notes: list[trk.Note], today: date | None = None
) -> Result:
    today_s = (today or date.today()).isoformat()
    res = Result()
    done: set[tuple[str, str]] = set()

    def with_platform(
        company: str,
        name: str,
        plat: str,
        urls: list[str],
        origin: str,
    ) -> None:
        if (company, plat) in done:
            return
        done.add((company, plat))
        listing, n, failure = _probe(cl, name, plat, urls)
        if not listing:
            res.pending.append(
                {"company": company, "platform": plat, "origin": origin, "reason": failure}
            )
            return
        res.boards.append(
            Board(
                company,
                name,
                plat,
                listing,
                n,
                "ats",
                "",
                f"{n} postings read from {listing}",
                origin,
                today_s,
            )
        )

    for c in companies:
        if c.ats in READERS and c.ats_slug:
            # The slug gives the tenant, but not always the domain (emetel.factorialhr.es, not
            # .factorial.es): the URLs the careers page loads from the ATS come after it.
            urls = [listing_from_slug(c.ats, c.ats_slug, c.ats_site) or ""]
            if c.careers_url:
                try:
                    final, html = cl.get_page(c.careers_url)
                    urls += resources(final, html).get(c.ats, [])
                except Exception:  # noqa: BLE001, S110 — the slug is enough if it works
                    pass
            with_platform(c.slug, c.name, c.ats, [u for u in urls if u], f"list:{c.source}")
            continue
        if not c.careers_url:
            continue
        try:
            final, html = cl.get_page(c.careers_url)
        except Exception as e:  # noqa: BLE001
            res.pending.append(
                {
                    "company": c.slug,
                    "platform": "",
                    "origin": f"list:{c.source}",
                    "reason": f"{c.careers_url}: {reason(e)}",
                }
            )
            continue
        rec = {k: v for k, v in resources(final, html).items() if k in READERS}
        if len(rec) == 1:
            plat, urls = next(iter(rec.items()))
            with_platform(c.slug, c.name, plat, [final, *urls], f"list:{c.source}")
        elif len(rec) > 1:
            res.pending.append(
                {
                    "company": c.slug,
                    "platform": "",
                    "origin": f"list:{c.source}",
                    "reason": f"resources from several: {', '.join(sorted(rec))}",
                }
            )
        else:
            channel, contact, proof = page_channel(final, html)
            res.boards.append(
                Board(
                    c.slug,
                    c.name,
                    PAGE,
                    c.careers_url,
                    -1,
                    channel,
                    contact,
                    proof,
                    f"list:{c.source}",
                    today_s,
                )
            )

    for n in notes:
        plat = platform(n)
        if not plat or plat not in READERS:
            continue
        quote = next((ln.detail for ln in reversed(trk.in_force(n.lines)) if ln.event == EVENT), "")
        urls = [n.fm.get("ats_url", ""), *re.findall(r"https?://[^\s,)]+", quote)]
        with_platform(
            n.company, _name_in_note(n), plat, [u for u in urls if u], f"note:{n.path.name}"
        )
    return res


def _in_note(platform: str) -> str:
    return platform or PAGE_IN_NOTE


def _attribute(url: str) -> str:
    """A URL that can be written as a log attribute: "," and ")" would break the line when it
    is read back, and encoded they are the same URL."""
    return url.replace(",", "%2C").replace(")", "%29")


def of_company(e: cn.CompanyNote) -> list[Board]:
    """A company's boards in force: the last `board` of each platform, unless a
    `board-removed` comes after it. `postings` and `origin` are not in the note: the cache
    sets them."""
    live: dict[str, trk.Line] = {}
    for ln in sorted(trk.in_force(e.lines), key=lambda x: x.date):
        plat = ln.fields.get("platform", "")
        if ln.event == BOARD:
            live[plat] = ln
        elif ln.event == BOARD_REMOVED:
            live.pop(plat, None)
    return [
        Board(
            e.slug,
            e.name,
            "" if plat == PAGE_IN_NOTE else plat,
            ln.fields.get("listing", ""),
            -1,
            ln.fields.get("channel", ""),
            ln.fields.get("contact", ""),
            ln.detail,
            f"company:{e.slug}",
            ln.date,
        )
        for plat, ln in sorted(live.items())
    ]


def _seen(e: cn.CompanyNote, platform: str) -> bool:
    """Whether the note already says something about that board, in force or removed."""
    return any(
        ln.event in (BOARD, BOARD_REMOVED) and ln.fields.get("platform") == _in_note(platform)
        for ln in e.lines
    )


def record(cfg: Config, e: cn.CompanyNote, t: Board, apply: bool = True) -> list[str]:
    """Records the board in the company if it is new or has changed; empty if it was already
    there as is."""
    current = next((v for v in of_company(e) if v.platform == t.platform), None)
    listing = _attribute(t.listing)
    if current and (current.listing, current.channel, current.contact) == (
        listing,
        t.channel,
        t.contact,
    ):
        return []
    attrs = {
        "platform": _in_note(t.platform),
        "listing": listing,
        "channel": t.channel,
        "contact": t.contact,
    }
    day = date.fromisoformat(t.checked)
    return cn.record(
        e,
        cfg.company_event(BOARD),
        cfg.company_events,
        fields={k: v for k, v in attrs.items() if v},
        detail=t.proof,
        when=day,
        repeat=cn.repetition(e, BOARD, day),
        apply=apply,
    )


def load(companies: list[cn.CompanyNote], cache: list[Board]) -> list[Board]:
    """What is in force in the company notes, with the cache's figures (the first in `cache`
    with the same key and the same listing): how many postings it listed, where it came from
    and when it was last checked."""
    seen: dict[tuple[str, str], Board] = {}
    for c in cache:
        seen.setdefault((c.key, _attribute(c.listing)), c)
    out = []
    for e in companies:
        for t in of_company(e):
            if cc := seen.get((t.key, t.listing)):
                t.postings, t.origin, t.checked = cc.postings, cc.origin, cc.checked
            out.append(t)
    return out


@dataclass
class Saved:
    """What `save` did with a pass of `build`."""

    boards: list[Board]  # what is in force, which goes to the CSV
    recorded: list[str] = field(default_factory=list)  # keys new or changed today
    adopted: list[str] = field(default_factory=list)  # from the CSV from before the notes
    errors: list[dict[str, str]] = field(default_factory=list)  # what could not be recorded
    not_rechecked: list[Board] = field(default_factory=list)  # pending today
    missing: list[Board] = field(default_factory=list)  # the company was looked at; not there


def save(cfg: Config, res: Result, previous: list[Board], apply: bool = True) -> Saved:
    """Writes a pass into the company notes and computes the new CSV.

    The previous CSV is adopted: one of its boards whose platform the note does not mention is
    recorded with its date and its proof, which are still true. It happens the first time, when
    the boards were only in the CSV, and in a fresh clone: the CSV is versioned and the notes
    are not. After that, everything in the CSV comes from the notes."""
    cat = cfg.company_events
    companies = {e.slug: e for e in cn.load(cat)}

    def company(t: Board) -> cn.CompanyNote:
        return companies.setdefault(t.company, cn.get(cat, t.company, t.name))

    g = Saved([])

    def attempt(t: Board, into: list[str]) -> None:
        # A value the log does not accept does not stop the pass: it is reported and we go on.
        try:
            if record(cfg, company(t), t, apply):
                into.append(t.key)
        except ValueError as err:
            g.errors.append({"board": t.key, "reason": str(err)})

    for t in res.boards:
        attempt(t, g.recorded)
    for t in previous:
        if not _seen(company(t), t.platform):
            attempt(t, g.adopted)
    g.boards = load(list(companies.values()), res.boards + previous)
    today = {t.key for t in res.boards}
    pending = {p["company"] for p in res.pending}
    looked_at = {t.company for t in res.boards}
    for t in g.boards:
        if t.key in today:
            continue
        if t.company in pending:
            g.not_rechecked.append(t)
        elif t.company in looked_at:
            g.missing.append(t)
    return g
