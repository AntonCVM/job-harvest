"""`harvest jobs`: read each board and turn the new postings into notes.

It reads the boards in force in the company notes (`harvest boards` records them; the cache
`<data>/boards.csv` says how many postings they listed):

- **ATS board**: lists its postings. A new posting that passes the profile's `[filter]` becomes
  a note, unless there is already a note for that same posting (the one you captured from
  LinkedIn, whose `ats_url` is the posting's URL on the ATS): then it is only linked in the
  index, without duplicating it or writing anything into it. If the listing does not bring the
  description or the form, they are fetched from the posting's page (the form, only if the link
  is literal).
- **Company's own page**: fingerprint of the visible text. When it changes, it records it in the
  company (`board-changed`) and warns; it does not extract postings: whoever looks at it does.

A posting the board already listed before it was recorded (a board's first read, or one the
filter left out until it was widened) can be of any age: its note gets `baseline`, so that its
`detected` is not read as a publication date. If the listing does not bring the date and the
page only gives it as relative («hace 12 días», Viterbit), it is converted; «hace 1 mes» is
not, since that is not a date.

Seeing a posting again is not recorded. Only a **change** reaches a note's log: it was on the
board and is no longer (`unlisted`, which closes nothing), or it was not and is back
(`reposted`). An empty listing where there used to be postings does not count as a change: it
is far more likely that the board changed shape than that everything closed at once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import company_notes as cn
from . import config as cfgmod
from . import emit
from . import tracking as trk
from .filter import passes
from .http import Client
from .job_boards import PAGE, Board, reason
from .model import Company, fingerprint, slugify
from .seen import Seen
from .sources.ats import READERS, page_text
from .sources.pages import page_hash

UNLISTED, REPOSTED = "unlisted", "reposted"
BASELINE = "baseline"
CHANGED = "board-changed"  # in the company note
REVIEWED = "board-reviewed"  # recorded by whoever looks at the page (docs/review-boards.md)


def unreviewed(e: cn.CompanyNote) -> str:
    """The date of the last `board-changed` nobody has reviewed yet, or ""."""
    pending = ""
    for ln in sorted(trk.in_force(e.lines), key=lambda x: x.date):
        if ln.event == CHANGED:
            pending = ln.date
        elif ln.event == REVIEWED:
            pending = ""
    return pending


def without_query(url: str) -> str:
    """The URL without query, fragment or trailing slash: the same posting arrives with utm_*
    from LinkedIn and without them from the ATS."""
    p = urlsplit(url.strip())
    return f"{p.netloc.lower()}{p.path.rstrip('/')}"


def note_index(notes: list[trk.Note]) -> dict[str, Path]:
    """{URL without query: note} with each note's `url` and `ats_url`."""
    idx = {}
    for n in notes:
        for key in ("url", "ats_url"):
            if v := n.fm.get(key, ""):
                idx[without_query(v)] = n.path
    return idx


@dataclass
class Result:
    new: list[dict[str, str]] = field(default_factory=list)
    linked: list[dict[str, str]] = field(default_factory=list)
    unlisted: list[dict[str, str]] = field(default_factory=list)
    reposted: list[dict[str, str]] = field(default_factory=list)
    changed_pages: list[dict[str, str]] = field(default_factory=list)
    first_seen_pages: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


def _company(t: Board) -> Company:
    """The company with the board's name, but whose slug is the board's: it is the one the
    notes link (`company: [[slug]]`) even if the name is written differently."""
    return Company(t.name if slugify(t.name) == t.company else t.company)


def _record(
    cfg: cfgmod.Config, seen: Seen, key: str, event: str, detail: str, apply: bool, today: date
) -> str:
    """Records a transition in that posting's note, if there is one. Returns the file or ""."""
    note = Path(seen.note_for(key)) if seen.note_for(key) else None
    if note is None or not note.is_file():
        return ""
    trk.record(
        trk.read(note, cfg.events),
        cfg.event(event),
        cfg.events,
        detail=detail,
        when=today,
        apply=apply,
    )
    return note.name


def sweep(
    cfg: cfgmod.Config,
    cl: Client,
    seen: Seen,
    boards: list[Board],
    notes: list[trk.Note],
    *,
    apply: bool = True,
    today: date | None = None,
) -> Result:
    today = today or date.today()
    res = Result()
    idx = note_index(notes)
    for t in boards:
        if t.platform == PAGE:
            _page(cfg, cl, seen, t, res, apply, today)
            continue
        reader = READERS.get(t.platform)
        if reader is None:
            res.errors.append({"board": t.key, "reason": "platform without a reader"})
            continue
        try:
            postings = reader.read(cl, _company(t), t.listing)
        except Exception as e:  # noqa: BLE001 — a board that is down does not stop the rest
            res.errors.append({"board": t.key, "reason": reason(e)})
            continue
        if not postings and any(seen.presence(t.key).values()):
            res.notices.append(
                f"{t.key}: the listing comes out empty and it did not before; nothing recorded "
                f"(has {t.listing} changed?)"
            )
            continue
        # A posting the board already listed before (the first read, or one the filter left
        # out until it was widened) can be of any age: its `detected` is today, but that does
        # not say when it was published. One that shows up for the first time does (with a
        # day's margin, if jobs runs every day).
        before = seen.presence(t.key)
        gone, back = seen.mark_presence(t.key, {o.key for o in postings}, record=apply)
        for key in gone:
            file = _record(
                cfg,
                seen,
                key,
                UNLISTED,
                f"no longer on {t.listing}, which lists {len(postings)} postings",
                apply,
                today,
            )
            res.unlisted.append({"board": t.key, "url": key, "file": file})
        for key in back:
            file = _record(cfg, seen, key, REPOSTED, f"back on {t.listing}", apply, today)
            res.reposted.append({"board": t.key, "url": key, "file": file})
        for o in postings:
            if not seen.offer_is_new(o.key) or not passes(cfg.filter, o):
                continue
            known = idx.get(without_query(o.url))
            if known is not None:
                if apply:
                    seen.mark_offer(o.key, fingerprint(o), str(known))
                res.linked.append({"board": t.key, "url": o.url, "file": known.name})
                continue
            if apply and (reader.description_on_page or reader.form or reader.date_on_page):
                try:
                    final, html = cl.get_page(o.url)
                    if reader.description_on_page and not o.description:
                        o.description = page_text(html, reader.description_selector)
                    if reader.form:
                        o.form_url = reader.form(final, html)
                    if reader.date_on_page and not o.published:
                        o.published = reader.date_on_page(html, datetime.now())
                except Exception as e:  # noqa: BLE001 — the note comes out anyway, without it
                    res.notices.append(f"{o.url}: no posting page ({e.__class__.__name__})")
            # Where you apply: the form, or the posting itself on the ATS. It is what
            # `harvest platforms` looks at to prove which ATS is behind it.
            o.apply_url = o.apply_url or o.form_url or o.url
            row = {
                "board": t.key,
                "company": t.company,
                "title": o.title,
                "url": o.url,
                "form": o.form_url,
                "file": "",
            }
            if apply:
                p = emit.write(o)
                if not before or o.key in before:
                    when = (
                        "the first time jobs read it"
                        if not before
                        else "in earlier reads, outside the filter"
                    )
                    trk.record(
                        trk.read(p, cfg.events),
                        cfg.event(BASELINE),
                        cfg.events,
                        detail=f"already on {t.listing} {when}",
                        when=today,
                    )
                seen.mark_offer(o.key, fingerprint(o), str(p))
                idx[without_query(o.url)] = p
                row["file"] = p.name
            res.new.append(row)
    return res


def _page(
    cfg: cfgmod.Config, cl: Client, seen: Seen, t: Board, res: Result, apply: bool, today: date
) -> None:
    try:
        h = page_hash(cl.get_text(t.listing, use_cache=False))
    except Exception as e:  # noqa: BLE001
        res.errors.append({"board": t.key, "reason": reason(e)})
        return
    changed = seen.page_changed(t.company, h, record=apply)
    if changed is None:
        res.first_seen_pages += 1
    elif changed:
        company = cn.get(cfg.company_events, t.company, t.name)
        cn.record(
            company,
            cfg.company_event(CHANGED),
            cfg.company_events,
            when=today,
            detail=f"the visible text of {t.listing} changed",
            apply=apply,
            repeat=cn.repetition(company, CHANGED, today),
        )
        res.changed_pages.append(
            {
                "company": t.company,
                "url": t.listing,
                "channel": t.channel,
                "contact": t.contact,
                "file": company.path.name,
            }
        )
