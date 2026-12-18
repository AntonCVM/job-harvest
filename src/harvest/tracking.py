"""Application tracking: each note's log and what follows from it.

**The log is the truth**, the list of events under "Updates". It is written by appending and
never rewritten. `status`, `outcome` and `submitted` in the frontmatter are a *projection* of
that list: they are there because they are the surface read at a glance and the one Obsidian
queries, but nobody writes them by hand, they are recomputed. That is why the log and the
fields cannot disagree: checking is projecting again and comparing.

An event is a name from the `[events]` catalog in config.toml, which declares which status it
takes the note to. There are exactly two ways for something to change: a new fact happened
(one more event, and the last one that moves rules: `closed` is not a lock) or the record was
wrong (a `void` pointing at the line that stops counting, which stays written so that who gets
it wrong, and how often, can be measured).

A line is `- YYYY-MM-DD event (field: value, …): free detail`, detail and attributes optional.
An attribute without a value is written `?`, which is information too: an interview scheduled
without a time can be searched for.

The vocabulary and the procedure, in `docs/application-tracking.md`.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Protocol

from .config import BROWSER, CAPTURES, EVIDENCE, POSTINGS, Event
from .emit import append_update

STATUSES = ("detected", "applied", "active", "closed")
OUTCOMES = ("discarded", "rejected", "no-response", "withdrawn", "accepted")
# The closings that can only happen after the application was sent.
_AFTER_SUBMITTING = ("rejected", "no-response", "withdrawn", "accepted")
VOID = "void"  # the only event with semantics of its own in the code
PROJECTED = ("status", "outcome", "submitted")
NO_VALUE = "?"  # attribute declared but with no data yet
# Attribute any event accepts: where the fact came from, as `type:identifier`
# (`email:<Message-ID>`, `capture:<name>`…). The types are config.toml's [sources] catalog.
SOURCE = "source"
# The source types that point at a file of this project, and where. Those files have retention
# (they exist for debugging, they are not data), so the source expires: what proves the fact
# has to be quoted in the line itself. The other types (an email) do not expire here.
_SOURCE_FILE = {"capture": CAPTURES, "page": EVIDENCE, "browser": BROWSER}


def source_path(source: str) -> Path | None:
    """The file an expiring source points at; None if the source is not one of those."""
    kind, _, ident = source.partition(":")
    d = _SOURCE_FILE.get(kind)
    return d / f"{ident}.html" if d and ident else None


Catalog = dict[str, Event]

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FM = re.compile(r"\A---\n(.*?\n)---\n", re.S)
_LINE = re.compile(r"- (\d{4}-\d{2}-\d{2}) ([a-z][\w-]*)(?:#(\d+))?(?: \(([^)]*)\))?(?:: (.*))?")


@dataclass
class Line:
    """An entry of "Updates", already parsed."""

    date: str
    event: str
    fields: dict[str, str] = field(default_factory=dict)
    detail: str = ""
    rep: int = 0  # 2, 3… if the same fact repeats on the same day; 0 = the first

    @property
    def ref(self) -> str:
        """How a void names it. It is unique within a note: that is why a repetition carries
        an explicit number instead of leaving two indistinguishable lines."""
        return f"{self.date} {self.event}" + (f"#{self.rep}" if self.rep else "")

    @property
    def source(self) -> str:
        return self.fields.get(SOURCE, "")

    def same_fact(self, other: Line) -> bool:
        """Two records of the same fact. The source does not count if one of them lacks it:
        writing down again what is already there, now knowing which email it came from, is not
        a new fact."""
        mine = {k: v for k, v in self.fields.items() if k != SOURCE}
        theirs = {k: v for k, v in other.fields.items() if k != SOURCE}
        return (
            self.ref == other.ref
            and self.detail == other.detail
            and mine == theirs
            and (self.source == other.source or not self.source or not other.source)
        )

    def render(self) -> str:
        attrs = ", ".join(f"{k}: {v or NO_VALUE}" for k, v in self.fields.items())
        return (
            self.ref
            + (f" ({attrs})" if attrs else "")
            + (f": {self.detail}" if self.detail else "")
        )


@dataclass
class Projection:
    """What the log says the note is. It is what the frontmatter should hold."""

    status: str = "detected"
    outcome: str = ""
    submitted: str = ""


def project(lines: list[Line], catalog: Catalog) -> Projection:
    """The status comes from the last event that moves; `submitted`, from the first one that
    leads to `applied`. Both come from the catalog, with no event names in the code.

    A rejection implies you applied, but does not say when: if the submission is not recorded,
    `submitted` stays empty and `problems` flags it, rather than filling in a made-up date."""
    p = Projection()
    for ln in sorted(in_force(lines), key=lambda x: x.date):
        ev = catalog.get(ln.event)
        if ev is None or not ev.status:
            continue
        p.status, p.outcome = ev.status, ev.outcome
        if not p.submitted and ev.status == "applied":
            p.submitted = ln.date
    return p


def in_force(lines: list[Line]) -> list[Line]:
    """The lines that still count: neither voided nor voids.

    A void can be voided, at any depth. It comes for free walking backwards: since a void can
    only point at earlier lines, by the time it is reached everything that could kill it has
    been seen, and a dead void does not kill its target."""
    dead: set[str] = set()
    for ln in reversed(lines):
        if ln.event == VOID and ln.ref not in dead:
            dead.add(ln.fields.get("voids", ""))
    return [ln for ln in lines if ln.event != VOID and ln.ref not in dead]


@dataclass
class Note:
    path: Path
    title: str
    company: str
    lines: list[Line] = field(default_factory=list)
    written: Projection = field(default_factory=Projection)  # what the frontmatter holds today
    projection: Projection = field(default_factory=Projection)  # what the log says
    loose: list[str] = field(default_factory=list)  # log lines that cannot be understood
    fm: dict[str, str] = field(default_factory=dict)  # the top-level frontmatter, unquoted

    @property
    def status(self) -> str:
        return self.projection.status

    @property
    def outcome(self) -> str:
        return self.projection.outcome

    @property
    def submitted(self) -> str:
        return self.projection.submitted

    @property
    def detected(self) -> str:
        return self.fm.get("detected", "")

    @property
    def origin(self) -> str:
        return self.fm.get("origin", "").strip("[]")

    @property
    def start(self) -> str:
        """When the note entered tracking: its detection or, if missing, its first record."""
        return self.detected or min((ln.date for ln in self.lines), default="")

    @property
    def last(self) -> str:
        """Date of the most recent movement recorded in the note."""
        return max([ln.date for ln in self.lines] + [self.detected], default="")

    def days(self, today: date | None = None) -> int:
        """Days since the last movement; -1 if the note has no date at all."""
        return ((today or date.today()) - date.fromisoformat(self.last)).days if self.last else -1

    @property
    def appointment(self) -> str:
        """What is pending on the calendar: the dated attribute of the last event that carries
        one. `interview: ?` is one scheduled without a time, and is found like one with it."""
        c = self.appointment_line()
        return f"{c[0].event}: {c[1] or NO_VALUE}" if c else ""

    def appointment_line(self) -> tuple[Line, str] | None:
        """The line `appointment` comes from and the attribute's value ("" = no date yet)."""
        for ln in reversed(in_force(self.lines)):
            for v in ln.fields.values():
                if _DATE.match(v) or not v:
                    return ln, v
        return None

    def problems(
        self, catalog: Catalog, today: date | None = None, sources: Collection[str] | None = None
    ) -> list[str]:
        """A note's medical check-up. There are no longer fields that can contradict each
        other: either the frontmatter is not the projection of the log, or the log itself does
        not hold up (an unreadable line, a made-up event, a broken reference)."""
        p = mismatches(
            {c: getattr(self.written, c) for c in PROJECTED},
            {c: getattr(self.projection, c) for c in PROJECTED},
        )
        p += log_problems(self.lines, self.loose, catalog, today, sources)
        pr = self.projection
        if not pr.submitted and (pr.status == "active" or pr.outcome in _AFTER_SUBMITTING):
            who = f'closed as "{pr.outcome}"' if pr.outcome else "active"
            p.append(f"{who} with no submission recorded (missing event, or one void too many)")
        return p


def mismatches(written: dict[str, str], projection: dict[str, str]) -> list[str]:
    """The frontmatter fields that are not what the log says."""
    return [
        f'{c}: the frontmatter says "{written.get(c) or "(empty)"}" and the log '
        f'"{v or "(empty)"}" (rebuild)'
        for c, v in projection.items()
        if written.get(c, "") != v
    ]


def log_problems(
    lines: list[Line],
    loose: list[str],
    catalog: Catalog,
    today: date | None = None,
    sources: Collection[str] | None = None,
) -> list[str]:
    """What does not hold up in a log, of a posting or of a company: an unreadable line, a
    made-up event, a broken reference, a value outside its vocabulary."""
    p = [f'cannot be understood and counts for nothing: "{s}"' for s in loose]
    refs, seen = {ln.ref for ln in lines}, set[str]()
    alive = {id(ln) for ln in in_force(lines)}
    limit = (today or date.today()).isoformat()
    for ln in lines:
        if ln.event not in catalog:
            p.append(f"{ln.ref}: event not in the catalog")
        if ln.event == VOID and ln.fields.get("voids", "") not in refs:
            target = ln.fields.get("voids") or "(nothing)"
            p.append(f'{ln.ref}: voids "{target}", which does not exist')
        if ln.ref in seen:
            p.append(f"{ln.ref}: repeated without a number, so it cannot be referenced")
        if ln.date > limit:
            p.append(f"{ln.ref}: dated in the future (a mistyped year?)")
        seen.add(ln.ref)
        accepts = [*catalog[ln.event].fields, SOURCE] if ln.event in catalog else None
        if accepts is not None and (extra := [k for k in ln.fields if k not in accepts]):
            p.append(f"{ln.ref}: attribute the event does not accept: {', '.join(extra)}")
        kind = ln.source.partition(":")[0]
        if ln.source and sources is not None and kind not in sources:
            p.append(f'{ln.ref}: source of unknown type "{kind}"')
        if ln.event in catalog:
            p += [
                f'{ln.ref}: {k} "{v}" outside its vocabulary ({", ".join(vs)})'
                for k, vs in catalog[ln.event].values.items()
                if (v := ln.fields.get(k, "")) and v not in vs
            ]
        extracted = any(v for k, v in ln.fields.items() if k != SOURCE)
        # a voided line does not count, so neither does what it fails to prove
        if extracted and source_path(ln.source) and not ln.detail and id(ln) in alive:
            p.append(
                f"{ln.ref}: data taken from an expiring source ({kind}) without quoting the "
                "evidence in the detail"
            )
    return p


def _fields(text: str) -> dict[str, str]:
    """The top-level frontmatter keys, unquoted. Not a YAML parser: lists and indented blocks
    are ignored, they are not needed here."""
    m = _FM.match(text)
    if not m:
        return {}
    out = {}
    for line in m.group(1).split("\n"):
        if not line or line[0] in " -#" or ":" not in line:
            continue
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip().strip('"')
    return out


def _line(raw: str) -> Line | None:
    m = _LINE.fullmatch(raw)
    if not m:
        return None
    day, ev, rep, attrs, detail = m.groups()
    fields = {}
    for pair in (attrs or "").split(", "):
        k, sep, v = pair.partition(": ")
        if sep:
            fields[k] = "" if v == NO_VALUE else v
    return Line(day, ev, fields, detail or "", int(rep or 0))


def _lines(text: str) -> tuple[list[Line], list[str]]:
    """The log's lines, and separately those that cannot be understood. The second part
    matters: a badly written line is not projected, so without a warning it would be a fact
    that vanishes."""
    _, _, updates = text.partition("\n## Updates\n")
    out, loose = [], []
    for raw in updates.split("\n"):
        if not raw.strip():
            continue
        ln = _line(raw)
        if ln is None:
            loose.append(raw.strip())
        else:
            out.append(ln)
    return out, loose


def source_of(value: str, types: Collection[str]) -> str:
    """A clean `type:identifier`, with a type from the [sources] catalog. Accepts the identifier
    as it is usually copied: with `<>` (Message-ID header) or with the `id:` notmuch prints."""
    kind, sep, ident = value.strip().partition(":")
    listed = ", ".join(sorted(types)) or "(none: they are declared in [sources] of config.toml)"
    if not sep or not ident.strip():
        raise ValueError(f"a source is written type:identifier; types: {listed}")
    if kind not in types:
        raise ValueError(
            f'source of unknown type "{kind}"; types: {listed} '
            "(extended in [sources] of config.toml)"
        )
    ident = ident.strip().removeprefix("id:").strip("<>").strip()
    if not ident or any(c in ident for c in ",) \t"):
        raise ValueError(
            f'invalid source identifier: "{ident}" '
            '(it cannot be empty nor contain ",", ")" or spaces)'
        )
    return f"{kind}:{ident}"


class HasLog(Protocol):
    """A note with a log: a posting's or a company's."""

    path: Path
    lines: list[Line]


def link(
    note: HasLog, ref: str, source: str, *, replace: bool = False, apply: bool = True
) -> list[str]:
    """Sets the source of a line already written. It does not touch the fact: neither the
    reference (voids pointing at the line stay valid) nor what is projected. That is why it is
    allowed on any line, however old; changing a source already set needs `replace`.

    `source` arrives already validated by `source_of`. Returns the change; empty = it had it."""
    hits = [ln for ln in note.lines if ln.ref == ref]
    if not hits:
        there = "\n  ".join(ln.ref for ln in note.lines) or "(empty log)"
        raise ValueError(f'"{ref}" is not in the log; there is:\n  {there}')
    if len(hits) > 1:
        raise ValueError(f'"{ref}" appears {len(hits)} times: number the repetitions first')
    old = hits[0]
    if old.source == source:
        return []
    if old.source and not replace:
        raise ValueError(f'"{ref}" already has source {old.source}; to change it, --replace')
    attrs = {k: v for k, v in old.fields.items() if k != SOURCE}
    new = Line(old.date, old.event, {**attrs, SOURCE: source}, old.detail, old.rep)
    if apply:
        before, sep, updates = note.path.read_text().partition("\n## Updates\n")
        rows = updates.split("\n")
        for i, raw in enumerate(rows):
            ln = _line(raw)
            if ln is not None and ln.ref == ref:
                rows[i] = f"- {new.render()}"
                break
        note.path.write_text(before + sep + "\n".join(rows))
    return [f"{ref}: source {old.source or '(none)'} → {source}"]


def read(path: Path, catalog: Catalog) -> Note:
    text = path.read_text()
    f = _fields(text)
    lines, loose = _lines(text)
    return Note(
        path=path,
        title=f.get("title", ""),
        company=f.get("company", "").strip("[]"),
        lines=lines,
        written=Projection(f.get("status", ""), f.get("outcome", ""), f.get("submitted", "")),
        projection=project(lines, catalog),
        loose=loose,
        fm=f,
    )


def load(catalog: Catalog, d: Path | None = None) -> list[Note]:
    d = d or POSTINGS
    return [read(p, catalog) for p in sorted(d.glob("*.md"))] if d.is_dir() else []


def find(catalog: Catalog, pattern: str, d: Path | None = None) -> Note:
    """The note whose file name contains `pattern`. It must be exactly one."""
    hits = [n for n in load(catalog, d) if pattern.lower() in n.path.name.lower()]
    if not hits:
        raise LookupError(f'no note contains "{pattern}"')
    if len(hits) > 1:
        names = "\n  ".join(n.path.name for n in hits)
        raise LookupError(f'"{pattern}" matches {len(hits)} notes:\n  {names}')
    return hits[0]


def _put(text: str, key: str, value: str) -> str:
    """Writes `key: value` in the frontmatter, keeping the order of the rest."""
    m = _FM.match(text)
    if not m:
        raise ValueError("the note does not start with frontmatter")
    fm, line = m.group(1), f"{key}: {value}".rstrip()
    pat = re.compile(rf"^{re.escape(key)}:.*$", re.M)
    if pat.search(fm):
        fm = pat.sub(line, fm, count=1)
    elif re.search(r"^status:", fm, re.M):  # new key: after status, where it is read
        fm = re.sub(r"^(status:.*)$", rf"\1\n{line}", fm, count=1, flags=re.M)
    else:  # a note without status (a company's): at the end
        fm += f"{line}\n"
    return text[: m.start(1)] + fm + text[m.end(1) :]


def rebuild(note: Note, apply: bool = True) -> list[str]:
    """Rewrites the projected fields from the log. It is the only way they are touched, and it
    is idempotent: if they already match, there is nothing to do."""
    changes = [
        f"{c}: {getattr(note.written, c) or '(empty)'} → {getattr(note.projection, c) or '(empty)'}"
        for c in PROJECTED
        if getattr(note.written, c) != getattr(note.projection, c)
    ]
    if apply and changes:
        text = note.path.read_text()
        for c in PROJECTED:
            text = _put(text, c, getattr(note.projection, c))
        note.path.write_text(text)
    return changes


def record(
    note: Note,
    ev: Event,
    catalog: Catalog,
    *,
    detail: str = "",
    fields: dict[str, str] | None = None,
    when: date | None = None,
    apply: bool = True,
    repeat: int = 0,
    source: str = "",
) -> list[str]:
    """Records an event and projects again. Returns the changes; empty = nothing to do.

    `source` arrives already validated by `source_of` (a catalog type, a clean identifier).

    It is idempotent: an identical line is not written again, so that re-running a half-done
    pass does not duplicate what was already written. If the same fact happens twice on the
    same day, `repeat` is the repetition's **position** (2, 3…), which the CLI writes attached
    to the event (`contact#2`): numbered, the line is identifiable again and recording it twice
    still duplicates nothing."""
    line = prepare(
        note.lines, ev, detail=detail, fields=fields, when=when, repeat=repeat, source=source
    )
    if line is None:
        return []  # idempotence: that fact is already there (with or without source: `link`)
    after = project([*note.lines, line], catalog)
    changes = [
        f"{c}: {getattr(note.projection, c) or '(empty)'} → {getattr(after, c) or '(empty)'}"
        for c in PROJECTED
        if getattr(note.projection, c) != getattr(after, c)
    ]
    changes.insert(0, f"updates: + {line.render()}")
    if apply:
        append_update(note.path, line.render())
        rebuild(read(note.path, catalog))
    return changes


def prepare(
    lines: list[Line],
    ev: Event,
    *,
    detail: str = "",
    fields: dict[str, str] | None = None,
    when: date | None = None,
    repeat: int = 0,
    source: str = "",
) -> Line | None:
    """The line `ev` would write in a log, validated against the catalog and against what is
    already there. None if that fact is already recorded. Works for any note, posting or
    company."""
    fields = dict(fields or {})
    if SOURCE in fields:
        raise ValueError("the source is not an attribute of the event: it goes apart (--source)")
    if extra := [k for k in fields if k not in ev.fields]:
        accepts = ", ".join(ev.fields) or "none"
        raise ValueError(f'"{ev.name}" does not accept {", ".join(extra)}; it accepts: {accepts}')
    for k, v in fields.items():
        if v and k in ev.values and v not in ev.values[k]:
            where = (
                "[forms].categories of <config>/profile.toml"
                if k == "cv"
                else f"values.{k} of [events.{ev.name}], config.toml"
            )
            raise ValueError(
                f'{k} "{v}" is not in its vocabulary: {", ".join(ev.values[k])} '
                f"(extended in {where})"
            )
    attrs = {k: fields[k] for k in ev.fields if k in fields}
    if source:
        attrs[SOURCE] = source  # always last: the event's attributes go first
    if dirty := [k for k, v in attrs.items() if ")" in v or "," in v]:
        raise ValueError(
            f'{", ".join(dirty)}: an attribute cannot contain "," or ")" '
            "(they break the line when it is read back); that goes in the detail"
        )
    line = Line((when or date.today()).isoformat(), ev.name, attrs, detail, repeat)
    if any(ln.same_fact(line) for ln in lines):
        return None
    _check_ref(lines, line)
    if ev.name == VOID:
        _check_void(lines, line)
    return line


def _check_ref(lines: list[Line], line: Line) -> None:
    """Two lines cannot share a reference: if they did, a future void would not know which one
    it points at. Hence repeating a fact on the same day requires saying in which position."""
    earlier = [ln for ln in lines if ln.date == line.date and ln.event == line.event]
    if line.rep == 1:
        raise ValueError(f'repetitions are numbered from 2: the first time is "{line.event}"')
    expected = len(earlier) + 1 if earlier else 0
    if any(ln.ref == line.ref for ln in earlier):
        raise ValueError(
            f'"{line.ref}" already exists with other content; if it is a different fact '
            f'on the same day, number it: "{line.event}#{expected}"'
        )
    if line.rep and line.rep != expected:
        raise ValueError(
            f'there are {len(earlier)} "{line.date} {line.event}": the next one is '
            f'"{line.event}#{expected}", not "{line.event}#{line.rep}"'
        )


def _check_void(lines: list[Line], line: Line) -> None:
    """A void has to point at a line that exists and is unique; voiding another void is
    allowed, and undoes it. What is not allowed is pointing at something unidentifiable."""
    ref = line.fields.get("voids", "")
    if not ref:
        raise ValueError("a void needs --field voids='YYYY-MM-DD event'")
    hits = [ln for ln in lines if ln.ref == ref]
    if not hits:
        there = "\n  ".join(ln.ref for ln in lines) or "(empty log)"
        raise ValueError(f'"{ref}" is not in the log; there is:\n  {there}')
    if len(hits) > 1:
        raise ValueError(f'"{ref}" appears {len(hits)} times: there is no telling which to void')
