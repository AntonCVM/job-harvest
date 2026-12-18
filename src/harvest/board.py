"""The `harvest status` dashboard: filter the notes, see what needs a decision, measure the funnel.

Read-only. Everything comes from the log's projection done by `tracking`, so it respects
voids, and what each event means is said by the catalog (which status it leads to and with
which outcome): there are no event names here, just as in the projection.

Each view is built in two steps: first the data, in dicts and lists that can be dumped as is
to JSON (`--json`), then its text presentation. That way what an automation reads and what
you read come from the same count and cannot contradict each other.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from .config import Tracking
from .platforms import platform
from .tracking import STATUSES, VOID, Catalog, Note, in_force, source_path

# Closings that are a reply from the other side. `discarded` and `withdrawn` are your call, and
# `no-response` is just the opposite.
RESPONDING = ("rejected", "accepted")
_COMPANY_WIDTH, _TITLE_WIDTH = 22, 42

Json = dict[str, Any]


@dataclass
class NoteFilter:
    """The CLI's filters. Empty = every note. Within a repeatable filter one of the values
    matching is enough; across different filters, all of them have to match."""

    statuses: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    company: str = ""  # substring of the slug
    origin: str = ""  # exact, without [[ ]]
    search: str = ""  # substring of the title, the company or the file name
    titles: list[str] = field(default_factory=list)  # substrings of the posting title only
    since: str = ""  # YYYY-MM-DD, on the date the note entered tracking
    until: str = ""
    idle: int = 0  # minimum days without moving

    @property
    def active(self) -> bool:
        return any(
            (
                self.statuses,
                self.outcomes,
                self.company,
                self.origin,
                self.search,
                self.titles,
                self.since,
                self.until,
                self.idle,
            )
        )

    def matches(self, n: Note, today: date) -> bool:
        text = f"{n.title} {n.company} {n.path.name}".lower()
        return bool(
            (not self.statuses or n.status in self.statuses)
            and (not self.outcomes or n.outcome in self.outcomes)
            and self.company.lower() in n.company.lower()
            and (not self.origin or n.origin == self.origin)
            and self.search.lower() in text
            and (not self.titles or any(p.lower() in n.title.lower() for p in self.titles))
            and (not self.since or n.start >= self.since)
            and (not self.until or (n.start and n.start <= self.until))
            and (not self.idle or n.days(today) >= self.idle)
        )

    def apply(self, notes: Iterable[Note], today: date) -> list[Note]:
        return [n for n in notes if self.matches(n, today)]


# --- what follows from each note -------------------------------------------------------------


def response(n: Note, cat: Catalog) -> str:
    """Date of the other side's first reply since the submission: an event that makes the note
    `active` (a person expects something from you) or a closing in `RESPONDING`. An ack does
    not count: it does not move the note. "" if there was no submission or nothing arrived."""
    if not n.submitted:
        return ""
    for ln in sorted(in_force(n.lines), key=lambda x: x.date):
        ev = cat.get(ln.event)
        if ln.date >= n.submitted and ev and (ev.status == "active" or ev.outcome in RESPONDING):
            return ln.date
    return ""


def reached_active(n: Note, cat: Catalog) -> bool:
    """Whether a person ever went ahead with it, even if it was closed later."""
    return any((ev := cat.get(ln.event)) and ev.status == "active" for ln in in_force(n.lines))


def submission_fields(n: Note, cat: Catalog) -> dict[str, str]:
    """The attributes (without the source) of the line that set `submitted`: how it was sent."""
    for ln in sorted(in_force(n.lines), key=lambda x: x.date):
        ev = cat.get(ln.event)
        if ev and ev.status == "applied" and ln.date == n.submitted:
            return {k: v for k, v in ln.fields.items() if k in ev.fields}
    return {}


def _days(since: str, until: date) -> int:
    return (until - date.fromisoformat(since)).days


def appointment(n: Note, today: date) -> Json | None:
    """An open note's appointment, or None if there is nothing to look at. `state` is `past`
    (and nothing recorded after it: how did it go?), `upcoming` or `no-date`. A past
    appointment with something recorded after it was already followed up and is not shown."""
    c = n.appointment_line()
    if n.status == "closed" or c is None:
        return None
    ln, value = c
    if not value:
        return {"event": ln.event, "date": None, "state": "no-date", "days": None}
    d = _days(value, today)
    if d > 0 and any(x.date > value for x in in_force(n.lines)):
        return None
    return {
        "event": ln.event,
        "date": value,
        "state": "past" if d > 0 else "upcoming",
        "days": -d,
    }


# On screen, a whole Message-ID adds nothing and breaks the line; the JSON carries it whole.
_LONG_SOURCE = re.compile(r"(source: [\w-]+:[^,)]{16})[^,)]+")
_APPOINTMENT_ORDER = {"past": 0, "upcoming": 1, "no-date": 2}


def _appointment_text(c: Json) -> str:
    if c["state"] == "no-date":
        return f"{c['event']}: no date"
    if c["state"] == "past":
        return f"{c['event']} {c['date']}: {-c['days']}d ago, how did it go?"
    return f"{c['event']} {c['date']}: " + ("today" if c["days"] == 0 else f"in {c['days']}d")


def note_row(n: Note, cat: Catalog, today: date) -> Json:
    """A note as data: what in the frontmatter matters to decide and what follows from it."""
    d = n.days(today)
    return {
        "file": n.path.name,
        "status": n.status,
        "outcome": n.outcome or None,
        "company": n.company,
        "title": n.title,
        "origin": n.origin or None,
        "detected": n.detected or None,
        "submitted": n.submitted or None,
        "response": response(n, cat) or None,
        "last": n.last or None,
        "idle_days": d if d >= 0 else None,
        "appointment": appointment(n, today),
        "platform": platform(n) or None,
        "url": n.fm.get("url") or None,
        "ats_url": n.fm.get("ats_url") or None,
    }


def _names(cat: Catalog, pred: Callable[[str, str], bool]) -> list[str]:
    """The catalog's events that satisfy `pred(status, outcome)`, to suggest which to record."""
    return [ev.name for ev in cat.values() if pred(ev.status, ev.outcome)]


# --- the dashboard: what asks for a decision, and the listing ---------------------------------


def decisions(notes: list[Note], cat: Catalog, threshold: Tracking, today: date) -> list[Json]:
    """What asks for a decision today, in blocks from most to least urgent. Each block says
    which catalog events are usually recorded to resolve it."""

    def by_idle(ns: Iterable[Note]) -> list[Note]:
        return sorted(ns, key=lambda n: -n.days(today))

    active = by_idle(n for n in notes if n.status == "active")
    active.sort(
        key=lambda n: (
            (c := appointment(n, today)) is None,
            _APPOINTMENT_ORDER[c["state"]] if c else 0,
            (c or {}).get("date") or "",
        )
    )
    return [
        {
            "key": "active",
            "title": "active — your move",
            "events": [],
            "notes": [note_row(n, cat, today) for n in active],
        },
        {
            "key": "silence",
            "threshold_days": threshold.silence_days,
            "title": f"applied, not moving for ≥ {threshold.silence_days}d — give it up as dead?",
            "events": _names(cat, lambda e, r: r == "no-response"),
            "notes": [
                note_row(n, cat, today)
                for n in by_idle(
                    n
                    for n in notes
                    if n.status == "applied" and n.days(today) >= threshold.silence_days
                )
            ],
        },
        {
            "key": "detected",
            "threshold_days": threshold.detected_days,
            "title": f"detected ≥ {threshold.detected_days}d ago — apply or discard?",
            "events": _names(cat, lambda e, r: e == "applied" or r == "discarded"),
            "notes": [
                note_row(n, cat, today)
                for n in by_idle(
                    n
                    for n in notes
                    if n.status == "detected" and n.days(today) >= threshold.detected_days
                )
            ],
        },
    ]


def _clip(s: str, width: int) -> str:
    return s if len(s) <= width else s[: width - 1] + "…"


def row(d: Json, queue: str = "") -> str:
    idle = "   —" if d["idle_days"] is None else f"{d['idle_days']:3}d"
    return (
        f"  {idle}  {_clip(d['company'], _COMPANY_WIDTH):{_COMPANY_WIDTH}} "
        f"{_clip(d['title'], _TITLE_WIDTH):{_TITLE_WIDTH}} {queue}"
    ).rstrip()


def queue(d: Json, today: date) -> str:
    """What is added to the row depending on the status: the most useful thing to decide on it."""
    if d["outcome"]:
        return f"[{d['outcome']}]"
    if d["appointment"]:
        return f"← {_appointment_text(d['appointment'])}"
    if d["submitted"]:
        return f"sent {_days(d['submitted'], today)}d ago"
    return ""


def decisions_text(blocks: list[Json], today: date) -> list[str]:
    out = []
    for b in blocks:
        if not b["notes"]:
            continue
        suggest = f" ({' / '.join(b['events'])})" if b["events"] else ""
        out.append(f"\n{b['title']}{suggest} ({len(b['notes'])})")
        out.extend(row(d, queue(d, today)) for d in b["notes"])
    return out or ["\nNothing asks for a decision today."]


def listing(notes: list[Note], cat: Catalog, today: date) -> list[Json]:
    """The notes grouped by status, in the cycle's order, the most idle first."""
    return [
        {
            "status": e,
            "notes": [
                note_row(n, cat, today)
                for n in sorted((n for n in notes if n.status == e), key=lambda n: -n.days(today))
            ],
        }
        for e in STATUSES
        if any(n.status == e for n in notes)
    ]


def listing_text(groups: list[Json], today: date, *, fold: Iterable[str] = ()) -> list[str]:
    """The statuses in `fold` come out as a count: closed ones grow without end and are not
    looked at day to day."""
    out: list[str] = []
    for g in groups:
        e, ns = g["status"], g["notes"]
        if e in fold:
            count = Counter(d["outcome"] or "?" for d in ns)
            out.append(
                f"\n{e} ({len(ns)}): "
                + " · ".join(f"{v} {k}" for k, v in count.most_common())
                + " — --all to see them"
            )
            continue
        out.append(f"\n{e} ({len(ns)})")
        out.extend(row(d, queue(d, today)) for d in ns)
    return out


TSV_FIELDS = (
    "file",
    "status",
    "outcome",
    "company",
    "title",
    "origin",
    "platform",
    "detected",
    "submitted",
    "response",
    "last",
    "idle_days",
)


def tsv(notes: list[Note], cat: Catalog, today: date) -> list[str]:
    """One row per note with a header, for a spreadsheet."""
    rows = ["\t".join((*TSV_FIELDS, "appointment"))]
    for n in notes:
        d = note_row(n, cat, today)
        vals = [str(d[k]) if d[k] is not None else "" for k in TSV_FIELDS]
        rows.append("\t".join(v.replace("\t", " ") for v in [*vals, n.appointment]))
    return rows


# --- a whole note ------------------------------------------------------------------------------


def card(n: Note, cat: Catalog, today: date, problems: list[str]) -> Json:
    """A whole note: where it stands, what happened to it (voided lines included), what is off."""
    alive = {ln.ref for ln in in_force(n.lines)}
    log = []
    for ln in n.lines:
        ev = cat.get(ln.event)
        counts = ln.ref in alive
        log.append(
            {
                "ref": ln.ref,
                "date": ln.date,
                "event": ln.event,
                "detail": ln.detail or None,
                "fields": {k: v or None for k, v in ln.fields.items()},
                "voided": not counts and ln.event != VOID,
                # None: the source is not a file of ours (an email) or there is no source.
                # False: it was, and the retention already deleted it, which is normal; the
                # proof is the quote in the detail.
                "source_available": (r.exists() if (r := source_path(ln.source)) else None),
                "leads_to": (
                    {"status": ev.status, "outcome": ev.outcome or None}
                    if counts and ev and ev.status
                    else None
                ),
                "text": ln.render(),
            }
        )
    return {
        **note_row(n, cat, today),
        "log": log,
        "not_understood": n.loose,
        "problems": problems,
    }


def card_text(f: Json, today: date) -> list[str]:
    facts = [f["status"] + (f" / {f['outcome']}" if f["outcome"] else "")]
    if f["submitted"]:
        facts.append(f"sent {f['submitted']} ({_days(f['submitted'], today)}d ago)")
    if f["response"]:
        a = _days(f["submitted"], date.fromisoformat(f["response"]))
        facts.append(f"first reply after {a}d")
    if f["idle_days"] is not None:
        facts.append(f"idle {f['idle_days']}d")
    out = [f"{f['title']} — {f['company']}", "  " + " · ".join(facts)]
    provenance = [
        f"detected {f['detected']}" if f["detected"] else "",
        f"origin {f['origin']}" if f["origin"] else "",
    ]
    if p := " · ".join(x for x in provenance if x):
        out.append(f"  {p}")
    for k, label in (("url", "posting"), ("ats_url", "apply")):
        if f[k]:
            out.append(f"  {label}: {f[k]}")
    if f["appointment"]:
        out.append(f"  ← {_appointment_text(f['appointment'])}")
    out.append(f"\nLog ({len(f['log'])})" if f["log"] else "\nEmpty log")
    for ln in f["log"]:
        leads = ln["leads_to"]
        mark = (
            "  ✗ voided"
            if ln["voided"]
            else f"  → {leads['status']}" + (f"/{leads['outcome']}" if leads["outcome"] else "")
            if leads
            else ""
        )
        if ln["source_available"] is False:
            mark += "  (source expired)"
        out.append(f"  {_LONG_SOURCE.sub(r'\1…', ln['text'])}{mark}")
    out.extend(f"  ? {s}  (cannot be understood: does not count)" for s in f["not_understood"])
    if f["problems"]:
        out.append("\nProblems")
        out.extend(f"  {p}" for p in f["problems"])
    return out


# --- aggregates ------------------------------------------------------------------------------


def _monday(d: str) -> date:
    f = date.fromisoformat(d)
    return f - timedelta(days=f.weekday())


def _stats(xs: list[int]) -> Json | None:
    return {"n": len(xs), "median": median(xs), "min": min(xs), "max": max(xs)} if xs else None


def metrics(notes: list[Note], cat: Catalog, today: date, weeks: int = 8) -> Json:
    """The funnel's figures, to see what works. Rates are not stored: they are computed from
    the counts when shown, so nobody has to guess what base they are over."""
    sent = [n for n in notes if n.submitted]
    resp: dict[Path, str] = {n.path: r for n in sent if (r := response(n, cat))}
    this_monday = _monday(today.isoformat())
    since = this_monday - timedelta(weeks=weeks - 1)
    det = Counter(_monday(n.start) for n in notes if n.start)
    sub = Counter(_monday(n.submitted) for n in sent)
    res = Counter(_monday(r) for r in resp.values())
    events = Counter(ev for n in notes for ev in {ln.event for ln in in_force(n.lines)})

    def breakdown(ns: list[Note], key: Callable[[Note], str]) -> list[Json]:
        groups: dict[str, list[Note]] = {}
        for n in ns:
            groups.setdefault(key(n), []).append(n)
        return [
            {
                "key": k,
                "notes": len(g),
                "applied": sum(1 for n in g if n.submitted),
                "responded": sum(1 for n in g if n.path in resp),
            }
            for k, g in sorted(groups.items(), key=lambda x: -len(x[1]))
        ]

    return {
        "today": today.isoformat(),
        "funnel": {
            "detected": len(notes),
            "applied": len(sent),
            "responded": len(resp),
            "reached_active": sum(1 for n in notes if reached_active(n, cat)),
            "accepted": sum(1 for n in notes if n.outcome == "accepted"),
        },
        "now": {e: c for e in STATUSES if (c := sum(1 for n in notes if n.status == e))},
        "closed": dict(Counter(n.outcome for n in notes if n.outcome).most_common()),
        "days_to_response": _stats(
            [_days(n.submitted, date.fromisoformat(resp[n.path])) for n in sent if n.path in resp]
        ),
        "days_waiting": _stats(
            [
                _days(n.submitted, today)
                for n in sent
                if n.path not in resp and n.status == "applied"
            ]
        ),
        "notes_with_event": {ev: events[ev] for ev in cat if events[ev]},
        "weeks": [
            {
                "monday": (s := since + timedelta(weeks=i)).isoformat(),
                "detected": det[s],
                "submitted": sub[s],
                "responses": res[s],
            }
            for i in range(weeks)
        ],
        "submitted_before": sum(v for k, v in sub.items() if k < since),
        "by_origin": breakdown(notes, lambda n: n.origin or "(no origin)"),
        "by_platform": breakdown(notes, lambda n: platform(n) or "(unidentified)"),
        "by_submission": breakdown(
            sent,
            lambda n: (
                ", ".join(f"{k}: {v or '?'}" for k, v in submission_fields(n, cat).items())
                or "(not recorded)"
            ),
        ),
    }


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:3.0f}%" if b else "   —"


def _bar(n: int, top: int, width: int = 24) -> str:
    """A proportional bar; a small but non-zero value still shows, as "▏"."""
    if not n or not top:
        return ""
    return "█" * round(width * n / top) or "▏"


def summary_text(m: Json) -> list[str]:
    e = m["funnel"]
    width = 20
    out = [
        "Funnel",
        f"  {'detected':{width}} {e['detected']:4}",
        f"  {'applied':{width}} {e['applied']:4}  "
        f"{_pct(e['applied'], e['detected'])} of those detected",
        f"  {'with a reply':{width}} {e['responded']:4}  "
        f"{_pct(e['responded'], e['applied'])} of those applied",
        f"  {'a person went on':{width}} {e['reached_active']:4}  "
        f"{_pct(e['reached_active'], e['applied'])} of those applied (reached active)",
        f"  {'accepted':{width}} {e['accepted']:4}",
    ]

    out.append("\nNow\n  " + " · ".join(f"{v} {k}" for k, v in m["now"].items()))
    if m["closed"]:
        out.append("  closed: " + " · ".join(f"{v} {k}" for k, v in m["closed"].items()))

    out.append("\nTimes (days since submission)")
    if t := m["days_to_response"]:
        out.append(
            f"  to the first reply: median {t['median']:g}, "
            f"from {t['min']} to {t['max']} (n={t['n']})"
        )
    else:
        out.append("  to the first reply: none yet")
    if t := m["days_waiting"]:
        out.append(
            f"  waiting for a reply: {t['n']}, median {t['median']:g}, the oldest {t['max']}"
        )

    if m["notes_with_event"]:
        out.append("\nNotes with each event (voided ones excluded)")
        out.extend(f"  {ev:14} {c:4}" for ev, c in m["notes_with_event"].items())

    wk = m["weeks"]
    top = max([1, *(s["detected"] for s in wk), *(s["submitted"] for s in wk)])
    out.append(f"\nBy week, last {len(wk)} (monday · detected · submitted · replies)")
    for s in wk:
        monday = date.fromisoformat(s["monday"])
        out.append(
            f"  {monday:%d/%m}  {s['detected']:3} {s['submitted']:3} {s['responses']:3}"
            f"  {_bar(s['submitted'], top)}".rstrip()
        )
    if m["submitted_before"]:
        out.append(f"  (and {m['submitted_before']} submitted earlier)")

    for title, key in (
        ("By origin", "by_origin"),
        ("By ATS platform", "by_platform"),
        ("By how it was sent", "by_submission"),
    ):
        if not m[key]:
            continue
        out.append(f"\n{title} (notes · applied · with a reply)")
        out.extend(
            f"  {_clip(g['key'], 24):24} {g['notes']:4} {g['applied']:4} "
            f"{g['responded']:4}  {_pct(g['responded'], g['applied'])} "
            "reply"
            for g in m[key]
        )
    return out
