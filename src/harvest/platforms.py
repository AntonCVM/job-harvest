"""Which ATS is behind each posting's application, proven with the application page.

The platform is not guessed. Many companies serve their ATS under a domain of their own
(careers.letmino.ai is Teamtailor, unete-al-equipo.redegal.com is Bizneo), so the domain of
`ats_url` is not enough. What does not lie is the application page loading resources from the
ATS itself: `images.teamtailor-cdn.com/…`, `assets.bizneo.com/…`. If the page shows resources of
exactly one known platform, it is recorded; if of none or of several, nothing is recorded and
the posting stays pending, which is work for someone with a browser (an agent with
dev-browser, when the ATS is loaded with JavaScript).

What gets recorded is a `platform` event in the log, with its `source: page:<id>` and, in the
detail, the literal signature that proves it. The page saved in <data>/evidence/ has retention
and exists only for debugging: the proof that lasts is that quote.

A note that already has a `platform` event, even a voided one, is not looked at again: if it
was voided, the signature misled, and repeating the same deduction would repeat the same error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from . import config as cfgmod
from . import tracking as trk
from .http import Client

EVENT = "platform"
ATTRIBUTE = "name"

# (platform, domain). It counts only as a resource loaded from that domain or a subdomain
# (`//x.domain/`), not as a loose word: a "we work with Workday" in the text proves nothing.
# Each name has to be in values.name of [events.platform]; a test watches it.
SIGNATURES: list[tuple[str, str]] = [
    ("ashby", r"ashbyhq\.com"),
    ("bizneo", r"bizneo\.com"),
    ("factorial", r"factorialhr\.(?:com|es)|factorial\.(?:es|com)"),
    ("greenhouse", r"greenhouse\.io"),
    ("hiringroom", r"hiringroom\.com"),
    ("lever", r"lever\.co"),
    ("personio", r"personio\.(?:de|com)"),
    ("recruitee", r"recruitee\.com"),
    ("smartrecruiters", r"smartrecruiters\.com"),
    ("teamtailor", r"teamtailor(?:-cdn)?\.com"),
    ("viterbit", r"viterbit\.(?:site|net|com)"),
    ("workable", r"workable\.com"),
    ("workday", r"myworkdayjobs\.com"),
]
_RX = [
    (n, re.compile(rf"(?:https?:)?//(?:[\w-]+\.)*(?:{d})(?![\w.-])[^\s\"'<>)]*", re.I))
    for n, d in SIGNATURES
]


def resources(url: str, html: str) -> dict[str, list[str]]:
    """The URLs of each platform that appear on the page, in order and without repeats. The
    final URL counts as one more resource: if you are redirected to x.viterbit.site, it is
    Viterbit."""
    text = f"{url}\n{html}"
    out = {}
    for name, rx in _RX:
        hits = [h if h.startswith("http") else "https:" + h for h in rx.findall(text)]
        if hits:
            out[name] = list(dict.fromkeys(hits))
    return out


def identify(url: str, html: str) -> dict[str, tuple[int, str]]:
    """The platforms whose resources appear on the page: {name: (times, one example)}."""
    text = f"{url}\n{html}"
    out = {}
    for name, rx in _RX:
        hits = rx.findall(text)
        if hits:
            out[name] = (len(hits), hits[0][:140])
    return out


def _without_query(url: str) -> str:
    """No query or fragment: utm_* and S3 signatures prove nothing and clutter the quote."""
    return re.split(r"[?#]|&amp;", url, maxsplit=1)[0]


def _quote(final: str, example: str, times: int) -> str:
    """The literal evidence, for the event's detail: it is what lasts once the saved page has
    been deleted. If the proof is the domain of the page itself, it says so."""
    page, resource = _without_query(final), _without_query(example)
    host = urlsplit(final).netloc
    if host and host in urlsplit(resource if "//" in resource else f"//{resource}").netloc:
        return f"the application page is served from {host}"
    return f"{resource} ({times} {'time' if times == 1 else 'times'}) on {page}"


def already_checked(n: trk.Note) -> bool:
    return any(ln.event == EVENT for ln in n.lines)


@dataclass
class Result:
    identified: list[dict[str, str]] = field(default_factory=list)
    pending: list[dict[str, str]] = field(default_factory=list)
    no_ats_url: int = 0
    already_checked: int = 0
    evidence_deleted: int = 0


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def evidence_id(n: trk.Note, today: date) -> str:
    """`<download date>_<note without its date>`, like the browser ones. If there is already
    one with that name (two notes with the same title), `_2`, `_3`…"""
    base = f"{today.isoformat()}_{_DATE.sub('', n.path.stem)}"
    ident, i = base, 2
    while (cfgmod.EVIDENCE / f"{ident}.html").exists():
        ident, i = f"{base}_{i}", i + 1
    return ident


def sweep(
    cfg: cfgmod.Config,
    notes: list[trk.Note],
    cl: Client,
    *,
    apply: bool = True,
    today: date | None = None,
) -> Result:
    """Looks at the application page of each note without a platform and records what is
    proven."""
    today = today or date.today()
    ev = cfg.event(EVENT)
    res = Result()
    for n in notes:
        url = n.fm.get("ats_url", "")
        if not url:
            res.no_ats_url += 1
            continue
        if already_checked(n):
            res.already_checked += 1
            continue
        base = {"file": n.path.name, "url": url}
        try:
            final, html = cl.get_page(url)
        except Exception as e:  # noqa: BLE001 — any network failure leaves the note pending
            why = f"could not download it ({e.__class__.__name__})"
            res.pending.append({**base, "reason": why})
            continue
        ident = evidence_id(n, today)
        if apply:
            cfgmod.EVIDENCE.mkdir(parents=True, exist_ok=True)
            (cfgmod.EVIDENCE / f"{ident}.html").write_text(f"<!-- {final} -->\n{html}")
        hits = identify(final, html)
        if len(hits) != 1:
            why = (
                f"resources from several: {', '.join(sorted(hits))}"
                if hits
                else "no resources from any known platform (loaded with JavaScript?)"
            )
            res.pending.append({**base, "reason": why})
            continue
        name, (times, example) = next(iter(hits.items()))
        quote = _quote(final, example, times)
        trk.record(
            n,
            ev,
            cfg.events,
            fields={ATTRIBUTE: name},
            detail=quote,
            source=f"page:{ident}",
            when=today,
            apply=apply,
        )
        res.identified.append({**base, "platform": name, "quote": quote, "source": f"page:{ident}"})
    res.evidence_deleted = len(prune(cfg.evidence, apply=apply)) + len(
        prune(cfg.evidence, cfgmod.BROWSER, apply=apply)
    )
    return res


def prune(
    ret: cfgmod.Captures, d: Path | None = None, now: datetime | None = None, *, apply: bool = True
) -> list[Path]:
    """The retention of <data>/evidence/: the `keep` most recent always; the rest, after
    `max_age_days` days. Returns what is surplus (and deletes it if apply)."""
    d = d or cfgmod.EVIDENCE
    if not d.is_dir():
        return []
    now = now or datetime.now(UTC)
    files = sorted(d.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    old = [
        p
        for p in files[ret.keep :]
        if now - datetime.fromtimestamp(p.stat().st_mtime, UTC) >= timedelta(days=ret.max_age_days)
    ]
    if apply:
        for p in old:
            p.unlink(missing_ok=True)
    return old


def platform(n: trk.Note) -> str:
    """The platform the log records (the last one in force), or "" if none."""
    for ln in reversed(trk.in_force(n.lines)):
        if ln.event == EVENT and ln.fields.get(ATTRIBUTE):
            return ln.fields[ATTRIBUTE]
    return ""
