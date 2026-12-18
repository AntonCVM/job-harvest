"""Company notes: `<data>/notes/companies/<slug>.md`, one per company with something to record.

It is the same mechanism as posting notes (tracking.py): **the log is the truth**, the
append-only "Updates", with events from config.toml's catalog (those that say
`applies_to = [… "company"]`), `source` on every fact and `void` for mistakes. What changes is
the projection: a company has no status, and only the last value in force of the events that
declare `projects` (the `priority`) goes to the frontmatter.

The note does not exist until there is something to record: the first event writes it, from a
command (`boards`, `jobs`) or from `harvest company log`. The slug is the same one posting
notes link to (`company: [[slug]]`), so that link finally points at something.

The why: docs/entity-model.md, "Empresa".
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import tracking as trk
from .config import NOTES, Event
from .emit import append_update
from .model import slugify

COMPANIES = NOTES / "companies"
# The event `signals` reads: written by the agent that analyses (docs/analyze-company.md).
SIGNAL, FOR = "signal", "for"


def project(lines: list[trk.Line], catalog: trk.Catalog) -> dict[str, str]:
    """{event: value} for each event that declares `projects`: the value of that event's last
    line in force, or "" if there is none. With no event names in the code."""
    out = {ev.name: "" for ev in catalog.values() if ev.projects}
    for ln in sorted(trk.in_force(lines), key=lambda x: x.date):
        ev = catalog.get(ln.event)
        if ev is not None and ev.projects:
            out[ev.name] = ln.fields.get(ev.projects, "")
    return out


@dataclass
class CompanyNote:
    path: Path
    slug: str
    name: str
    lines: list[trk.Line] = field(default_factory=list)
    loose: list[str] = field(default_factory=list)
    fm: dict[str, str] = field(default_factory=dict)  # what the frontmatter holds today
    projection: dict[str, str] = field(default_factory=dict)  # what the log says

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    @property
    def last(self) -> str:
        return max((ln.date for ln in self.lines), default="")

    def problems(
        self,
        catalog: trk.Catalog,
        today: date | None = None,
        sources: Collection[str] | None = None,
    ) -> list[str]:
        return trk.mismatches(self.fm, self.projection) + trk.log_problems(
            self.lines, self.loose, catalog, today, sources
        )


def signals(e: CompanyNote) -> dict[str, dict[str, int]]:
    """{criterion: {direction: how many}} of the signals in force, to decide in aggregate."""
    out: dict[str, dict[str, int]] = {}
    for ln in trk.in_force(e.lines):
        if ln.event == SIGNAL and (c := ln.fields.get("criterion")):
            s = ln.fields.get("direction", "")
            out.setdefault(c, {})[s] = out.get(c, {}).get(s, 0) + 1
    return out


def balance(sig: dict[str, dict[str, int]]) -> int:
    """For minus against, counting every signal."""
    return sum(n if s == FOR else -n for per in sig.values() for s, n in per.items())


def read(path: Path, catalog: trk.Catalog) -> CompanyNote:
    text = path.read_text()
    fm = trk._fields(text)
    lines, loose = trk._lines(text)
    return CompanyNote(
        path,
        path.stem,
        fm.get("name", path.stem),
        lines,
        loose,
        fm,
        project(lines, catalog),
    )


def load(catalog: trk.Catalog, d: Path | None = None) -> list[CompanyNote]:
    d = d or COMPANIES
    return [read(p, catalog) for p in sorted(d.glob("*.md"))] if d.is_dir() else []


def get(catalog: trk.Catalog, slug: str, name: str = "", d: Path | None = None) -> CompanyNote:
    """That company's note; if it does not exist yet, one in memory that the first event will
    write. `name` is only used for the new one."""
    path = (d or COMPANIES) / f"{slug}.md"
    if path.is_file():
        return read(path, catalog)
    return CompanyNote(path, slug, name or slug, projection=project([], catalog))


def find(
    catalog: trk.Catalog,
    pattern: str,
    known: dict[str, str],
    name: str = "",
    d: Path | None = None,
) -> CompanyNote:
    """The company of `pattern`: the exact slug or, failing that, the only note containing it.

    A company without a note is accepted if it is a known one (`known`: {slug: name} from the
    list and from the posting notes) or if it comes with `name`: that way a typo does not
    create a company."""
    slug = pattern.strip().lower()
    every = load(catalog, d)
    if exact := next((e for e in every if e.slug == slug), None):
        return exact
    hits = [e for e in every if slug in e.slug]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise LookupError(
            f'"{pattern}" matches {len(hits)} companies:\n  ' + "\n  ".join(e.slug for e in hits)
        )
    if slug in known or name:
        if slug != slugify(slug):
            raise ValueError(f'"{pattern}" is not a slug; it would be "{slugify(slug)}"')
        return get(catalog, slug, name or known.get(slug, ""), d)
    similar = [s for s in known if slug in s]
    hint = f"; one of these? {', '.join(sorted(similar)[:8])}" if similar else ""
    raise LookupError(
        f'there is no company "{pattern}" in <data>/notes/companies/ nor in the list{hint}. '
        "If it is new, --name 'Name' creates it"
    )


def repetition(e: CompanyNote, event: str, day: date) -> int:
    """The number another `event` gets that day (0 if it is the first), for the commands that
    record on their own: a company can have two boards checked on the same day."""
    earlier = sum(1 for ln in e.lines if ln.date == day.isoformat() and ln.event == event)
    return earlier + 1 if earlier else 0


def _skeleton(e: CompanyNote, projection: dict[str, str]) -> str:
    fields = "".join(f"{k}: {v}".rstrip() + "\n" for k, v in projection.items())
    name = e.name.replace('"', "'")
    return f'---\nname: "{name}"\n{fields}---\n\n# {name}\n\n## Updates\n'


def rebuild(e: CompanyNote, apply: bool = True) -> list[str]:
    """Rewrites the projected frontmatter from the log; idempotent."""
    changes = [
        f"{c}: {e.fm.get(c) or '(empty)'} → {v or '(empty)'}"
        for c, v in e.projection.items()
        if e.fm.get(c, "") != v
    ]
    if apply and changes:
        text = e.path.read_text()
        for c, v in e.projection.items():
            text = trk._put(text, c, v)
        e.path.write_text(text)
    return changes


def record(
    e: CompanyNote,
    ev: Event,
    catalog: trk.Catalog,
    *,
    detail: str = "",
    fields: dict[str, str] | None = None,
    when: date | None = None,
    apply: bool = True,
    repeat: int = 0,
    source: str = "",
) -> list[str]:
    """Records an event on the company, creating the note if it is the first, and projects
    again. The same rules as on a posting (tracking.record): idempotent, validated against the
    catalog, and a repetition on the same day is numbered."""
    line = trk.prepare(
        e.lines, ev, detail=detail, fields=fields, when=when, repeat=repeat, source=source
    )
    if line is None:
        return []
    after = project([*e.lines, line], catalog)
    changes = [] if e.exists else [f"new note: {e.path.name}"]
    changes.append(f"updates: + {line.render()}")
    changes += [
        f"{c}: {e.projection.get(c) or '(empty)'} → {v or '(empty)'}"
        for c, v in after.items()
        if e.projection.get(c, "") != v
    ]
    if apply:
        if not e.exists:
            e.path.parent.mkdir(parents=True, exist_ok=True)
            e.path.write_text(_skeleton(e, project([], catalog)))
        append_update(e.path, line.render())
        rebuild(read(e.path, catalog))
        new = read(e.path, catalog)
        e.lines, e.fm, e.projection = new.lines, new.fm, new.projection
    else:
        e.lines = [*e.lines, line]  # so that a dry run does not repeat the same fact
        e.projection = after
    return changes
