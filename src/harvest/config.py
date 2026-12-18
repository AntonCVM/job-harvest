from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]  # the repo: code, engine (config.toml), templates


def _dir(var: str, xdg: str, default: str) -> Path:
    """Where something of the user's lives: the variable `var` if set, else `$<xdg>/job-harvest`,
    and failing that `~/<default>/job-harvest`. Never inside the repo: it keeps nobody's data."""
    if v := os.environ.get(var, "").strip():
        return Path(v).expanduser()
    base = os.environ.get(xdg, "").strip()
    return (Path(base).expanduser() if base else Path.home() / default) / "job-harvest"


def config_dir() -> Path:
    return _dir("HARVEST_CONFIG", "XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _dir("HARVEST_DATA", "XDG_DATA_HOME", ".local/share")


# Resolved once, at import: the tests set the variables before that (tests/conftest.py).
# Your search (profile.toml, companies.toml): what you filter, where, with which CV, which criteria.
PROFILE_DIR = config_dir()
# What the program stores and what you write down: notes, captures, evidence, caches, lists.
DATA = data_dir()
# The notes, in Markdown, Obsidian format: this folder alone opens as a vault of its own.
NOTES = DATA / "notes"
POSTINGS = NOTES / "postings"  # posting notes
CAPTURES = DATA / "captures"  # captures already processed, with retention
EVIDENCE = DATA / "evidence"  # pages downloaded by `harvest platforms`; with retention
BROWSER = EVIDENCE / "browser"  # those an agent saves with dev-browser; same retention
ENTITIES = ("posting", "company")  # which note an event can apply to


@dataclass
class Filter:
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)


@dataclass
class Http:
    timeout: float = 20
    delay: float = 0.7
    user_agent: str = "job-harvest/0.1"


@dataclass
class Mapatic:
    provinces: list[str] = field(default_factory=list)
    sizes: list[str] = field(default_factory=list)


@dataclass
class Captures:
    """Retention of a directory of debugging files (captures, evidence). Nothing deleted is
    data: whatever proves a fact is quoted in the log."""

    keep: int = 10  # the N most recent are always kept
    max_age_days: int = 30  # the rest are deleted once they reach this age


@dataclass
class Tracking:
    """Thresholds of the `harvest status` dashboard: from when on something asks for a decision."""

    silence_days: int = 21  # an applied posting silent this long is a candidate to give up on
    detected_days: int = 7  # a detected posting undecided this long: apply or discard?


@dataclass
class Forms:
    """Vocabularies of the forms captured when applying (forms.py)."""

    categories: list[str] = field(default_factory=list)  # one per CV
    types: list[str] = field(default_factory=list)  # kind of field
    # CV languages; the first is the primary one (unsuffixed files), the rest are `-<code>`.
    languages: list[str] = field(default_factory=lambda: ["en"])


@dataclass
class Profile:
    """The personal side of the search that is neither a filter nor a vocabulary: [search] and
    [criteria] of profile.toml. Shown by `harvest profile`, which is what an agent reads."""

    mailbox: str = ""  # the mailbox where replies to applications arrive
    contact: str = ""  # how to reach you; goes in parentheses in the User-Agent
    # `signal` criterion → {"for": "…", "against": "…"}: what counts for you
    criteria: dict[str, dict[str, str]] = field(default_factory=dict)
    # How to reach the mailbox mirror: open, status, and the prefix that runs notmuch on its
    # index. Everyone has their own tool (mailkit, or another); the procedures use this.
    mail: dict[str, str] = field(default_factory=dict)


@dataclass
class Event:
    """An entry of the [events] catalog. It states what happened to the application (or to the
    company) and, where it applies, which status that leads to: the fact rules and the
    transition is derived."""

    name: str = ""
    desc: str = ""
    status: str = ""  # empty = the event is recorded but does not move the note
    outcome: str = ""
    fields: list[str] = field(default_factory=list)  # accepted attributes, all optional
    # Closed vocabulary of an attribute: {"via": ["ats", "email", …]}. No entry, free.
    values: dict[str, list[str]] = field(default_factory=dict)
    applies_to: list[str] = field(default_factory=lambda: ["posting"])  # from ENTITIES
    # Company events only: the attribute whose last value in force goes to the frontmatter, with
    # the event's name as the key (`priority (value: a)` → `priority: a`).
    projects: str = ""


def _catalog(cat: dict[str, Event], name: str, entity: str, every: dict[str, Event]) -> Event:
    if name in cat:
        return cat[name]
    if name in every:
        raise LookupError(
            f'"{name}" is an event of {", ".join(every[name].applies_to)}, not of {entity}'
        )
    raise LookupError(  # not KeyError: printed as is, without repr quotes
        f'event "{name}" is not in the config.toml catalog; there are {", ".join(sorted(cat))}'
    )


def _events(raw: dict[str, dict[str, object]]) -> dict[str, Event]:
    out = {k: Event(name=k, **v) for k, v in raw.items()}  # type: ignore[arg-type]
    for ev in out.values():
        if bad := [a for a in ev.applies_to if a not in ENTITIES]:
            raise ValueError(
                f"[events.{ev.name}] applies to {', '.join(bad)}; "
                f"there are only {', '.join(ENTITIES)}"
            )
        if ev.projects and ev.projects not in ev.fields:
            raise ValueError(
                f'[events.{ev.name}] projects "{ev.projects}", which is not among its fields'
            )
    return out


@dataclass
class Config:
    filter: Filter
    http: Http
    mapatic: Mapatic
    captures: Captures
    evidence: Captures = field(default_factory=Captures)
    tracking: Tracking = field(default_factory=Tracking)
    events: dict[str, Event] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)  # type → what it names, how it opens
    forms: Forms = field(default_factory=Forms)
    # The events that apply to a company note; `events` are the posting ones.
    company_events: dict[str, Event] = field(default_factory=dict)
    profile: Profile = field(default_factory=Profile)

    def event(self, name: str) -> Event:
        return _catalog(self.events, name, "posting", {**self.events, **self.company_events})

    def company_event(self, name: str) -> Event:
        return _catalog(
            self.company_events, name, "company", {**self.events, **self.company_events}
        )

    @property
    def captures_dir(self) -> Path:
        """web-capture's capture inbox (Super+Alt+A), from the environment. Required by ingest."""
        v = os.environ.get("CAPTURES_DIR", "").strip()
        if not v:
            raise SystemExit("CAPTURES_DIR is not set (see .env.local.example)")
        return Path(v).expanduser()


def _profile(d: Path) -> dict[str, Any]:
    f = d / "profile.toml"
    if not f.exists():
        raise SystemExit(
            f"your profile is missing: {f}\n"
            "It is the personal side of the search (filter, area, CV categories, criteria, "
            "mailbox) and lives outside the repo. Start from the template:\n"
            f"  mkdir -p {d} && cp profile.example/* {d}/   # and edit profile.toml (README)"
        )
    return tomllib.loads(f.read_text())


def load(path: Path = ROOT / "config.toml", profile: Path | None = None) -> Config:
    """config.toml is the engine (events, sources, retentions, field types), the same for
    everyone; profile.toml (in the config directory), each person's search. They are separate
    so the repo can be shared without sharing the search."""
    raw = tomllib.loads(path.read_text()) if path.exists() else {}
    prof = _profile(profile or PROFILE_DIR)
    search = prof.get("search", {})
    prof_forms = prof.get("forms", {})
    categories = [str(c) for c in prof_forms.get("categories", [])]
    languages = [str(c) for c in prof_forms.get("languages", ["en"])]
    events = _events(raw.get("events", {}))
    # An event's `cv` (signal) is a CV category, and those are yours.
    for ev in events.values():
        if "cv" in ev.fields:
            ev.values["cv"] = categories
    criteria = {
        str(k): {str(a): str(b) for a, b in v.items()} for k, v in prof.get("criteria", {}).items()
    }
    valid = events["signal"].values.get("criterion", []) if "signal" in events else []
    if bad := sorted(set(criteria) - set(valid)):
        raise ValueError(
            f"profile.toml: [criteria] {', '.join(bad)} is not in the "
            f"signal catalog ({', '.join(valid)})"
        )
    http = Http(**raw.get("http", {}))
    contact = str(search.get("contact", "")).strip()
    if contact:
        http.user_agent = f"{http.user_agent} ({contact})"
    return Config(
        filter=Filter(**prof.get("filter", {})),
        http=http,
        mapatic=Mapatic(**prof.get("mapatic", {})),
        captures=Captures(**raw.get("captures", {})),
        evidence=Captures(**raw.get("evidence", {})),
        tracking=Tracking(**raw.get("tracking", {})),
        events={k: ev for k, ev in events.items() if "posting" in ev.applies_to},
        sources=dict(raw.get("sources", {})),
        forms=Forms(categories=categories, languages=languages, **raw.get("forms", {})),
        company_events={k: ev for k, ev in events.items() if "company" in ev.applies_to},
        profile=Profile(
            mailbox=str(search.get("mailbox", "")).strip(),
            contact=contact,
            criteria=criteria,
            mail={str(k): str(v) for k, v in prof.get("mail", {}).items()},
        ),
    )
