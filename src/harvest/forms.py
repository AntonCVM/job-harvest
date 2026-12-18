"""Application forms and the cheatsheet that comes out of them.

When applying, the agent that fills the form saves a copy of what it asked for: each field with
its literal label, what was answered and who decided it. Those copies are facts (what that form
asked that day and what was sent) and are never rewritten and never expire.

The cheatsheet is not stored: it is computed from the copies every time, plus
`<data>/cheatsheet.toml`, which belongs to the user and says what they decide (which answers are
common to every category, which labels were grouped wrongly). An answer belongs to a question
and to a category, because with another CV you answer something else; the current one is the
most recent the user gave or accepted. The procedure for filling a form: docs/applying.md."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from .config import DATA

FORMS = DATA / "forms"  # form copies; personal, no retention
CHEATSHEET = DATA / "cheatsheet.toml"  # the user's: common, exceptions, regroup

# Who decided an answer. The code reasons with them, so they live here and not in config: only
# the answers the user gave or saw before submitting count as a category's answer.
DICTATED = "dictated"  # the user gave it
ACCEPTED = "proposal-accepted"  # the agent proposed it and the user saw it before submitting
CV = "cv"  # comes from the CV submitted (the attachment, a fact that is in it)
COMMON = "common"  # comes from [common] or [exceptions] in cheatsheet.toml
ORIGINS = (DICTATED, ACCEPTED, CV, COMMON)
_CONFIRMED = (DICTATED, ACCEPTED, CV)

_KEY = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass
class Field:
    key: str  # the canonical question, as a slug; the agent sets it: it is interpretation
    label: str  # literal, as the page shows it
    type: str  # from the [forms].types vocabulary
    required: bool = False
    options: list[str] = field(default_factory=list)  # literal, if it is a choice
    answer: str = ""  # empty = left unanswered
    origin: str = ""  # one of ORIGINS; empty only if there is no answer


@dataclass
class FormCopy:
    id: str  # file name without .json; it is what `source: form:<id>` cites
    note: str  # file of the posting note
    url: str  # the form's page
    category: str  # the CV submitted
    date: str
    platform: str = ""
    fields: list[Field] = field(default_factory=list)


def validate(
    data: dict[str, object],
    *,
    categories: Iterable[str],
    types: Iterable[str],
    platforms: Iterable[str],
    common: Cheatsheet,
) -> list[str]:
    """What does not fit in a copy before saving it; empty if it is fine. Everything is checked
    at once, so the agent fixes the whole copy and not field by field."""
    cats, tps, plats = list(categories), list(types), list(platforms)
    err: list[str] = []
    if not str(data.get("url", "")).startswith(("http://", "https://")):
        err.append("url: missing, or not http(s)")
    cat = str(data.get("category", ""))
    if cat not in cats:
        err.append(f'category "{cat}": must be one of {", ".join(cats)}')
    plat = str(data.get("platform", "") or "")
    if plat and plat not in plats:
        err.append(f'platform "{plat}": not in the catalog; leave "" if it is not proven')
    if data.get("date"):
        try:
            date.fromisoformat(str(data["date"]))
        except ValueError:
            err.append(f'date "{data["date"]}": not YYYY-MM-DD')
    fields = data.get("fields")
    if not isinstance(fields, list) or not fields:
        return [*err, "fields: the list is missing, or empty"]
    for i, c in enumerate(fields):
        if not isinstance(c, dict):
            err.append(f"fields[{i}]: not an object")
            continue
        q = f"fields[{i}] ({c.get('label') or c.get('key') or '?'})"
        unknown = set(c) - {f.name for f in Field.__dataclass_fields__.values()}
        if unknown:
            err.append(f"{q}: unknown attributes {', '.join(sorted(unknown))}")
        key = str(c.get("key", ""))
        if not _KEY.fullmatch(key):
            err.append(f'{q}: key "{key}" is not a slug (lowercase, digits and hyphens)')
        if not str(c.get("label", "")).strip():
            err.append(f"{q}: the literal label is missing")
        if c.get("type") not in tps:
            err.append(f'{q}: type "{c.get("type")}" not in {", ".join(tps)}')
        if not isinstance(c.get("options", []), list):
            err.append(f"{q}: options must be a list")
        ans, origin = str(c.get("answer", "")), str(c.get("origin", ""))
        if ans and origin not in ORIGINS:
            err.append(f'{q}: origin "{origin}" not in {", ".join(ORIGINS)}')
        if not ans and origin:
            err.append(f"{q}: origin without an answer")
        if origin == COMMON and cat in cats and common.fixed(key, cat) is None:
            err.append(
                f'{q}: origin common, but "{key}" is not in [common] nor in '
                f"[exceptions.{cat}] of cheatsheet.toml"
            )
    return err


def build(data: dict[str, object], note: str) -> FormCopy:
    """The copy from an already validated JSON. The id comes from the date and the note."""
    day = str(data.get("date") or date.today().isoformat())
    fields = [
        Field(
            key=str(c["key"]),
            label=str(c["label"]).strip(),
            type=str(c["type"]),
            required=bool(c.get("required", False)),
            options=[str(o) for o in c.get("options", [])],
            answer=str(c.get("answer", "")),
            origin=str(c.get("origin", "")),
        )
        for c in data["fields"]  # type: ignore[attr-defined]
    ]
    return FormCopy(
        id=f"{day}_{Path(note).stem}",
        note=note,
        url=str(data["url"]),
        category=str(data["category"]),
        date=day,
        platform=str(data.get("platform", "") or ""),
        fields=fields,
    )


def save(c: FormCopy, d: Path | None = None, apply: bool = True) -> tuple[FormCopy, bool]:
    """Writes the copy. If that day there is already an identical one of the same note, it does
    not duplicate it (it can be retried); if there is a different one, this one gets a suffix
    `_2`, `_3`…: two visits to the same form are two facts. Returns the copy with its final id
    and whether it was written."""
    d = d or FORMS
    base, n = c.id, 1
    while (p := d / f"{c.id}.json").exists():
        if _body(read(p)) == _body(c):
            return read(p), False
        n += 1
        c.id = f"{base}_{n}"
    if apply:
        d.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(c), ensure_ascii=False, indent=2) + "\n")
    return c, True


def _body(c: FormCopy) -> dict[str, object]:
    return {k: v for k, v in asdict(c).items() if k != "id"}


def read(p: Path) -> FormCopy:
    raw = json.loads(p.read_text())
    raw["id"] = p.stem  # the file name rules, since it is what the log cites
    raw["fields"] = [Field(**c) for c in raw.get("fields", [])]
    return FormCopy(**raw)


def load(d: Path | None = None) -> list[FormCopy]:
    d = d or FORMS
    return (
        sorted((read(p) for p in d.glob("*.json")), key=lambda c: (c.date, c.id))
        if d.is_dir()
        else []
    )


# --- cheatsheet.toml: what the user decides --------------------------------------------------


@dataclass
class Cheatsheet:
    common: dict[str, str] = field(default_factory=dict)  # key → answer, for every category
    exceptions: dict[str, dict[str, str]] = field(default_factory=dict)  # cat → key → answer
    regroup: dict[str, str] = field(default_factory=dict)  # literal label → key

    def fixed(self, key: str, category: str) -> tuple[str, str] | None:
        """The answer decided in the file, with where it comes from; the exception wins."""
        if key in self.exceptions.get(category, {}):
            return self.exceptions[category][key], f"exceptions.{category}"
        if key in self.common:
            return self.common[key], "common"
        return None

    def key(self, f: Field) -> str:
        return self.regroup.get(f.label, f.key)


def load_cheatsheet(categories: Iterable[str], p: Path | None = None) -> Cheatsheet:
    """Reads cheatsheet.toml. The user writes it (or an agent in front of them), never a
    command; that is why an error here is reported in detail instead of being ignored."""
    p = p or CHEATSHEET
    if not p.exists():
        return Cheatsheet()
    try:
        raw = tomllib.loads(p.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{p.name}: {e}") from None
    cats = list(categories)
    outside = set(raw) - {"common", "exceptions", "regroup"}
    if outside:
        raise ValueError(
            f"{p.name}: unknown sections {', '.join(sorted(outside))}; "
            "there are [common], [exceptions.<category>] and [regroup]"
        )
    for cat in raw.get("exceptions", {}):
        if cat not in cats:
            raise ValueError(f"{p.name}: [exceptions.{cat}]: category not in {', '.join(cats)}")
    for section in (raw.get("common", {}), *raw.get("exceptions", {}).values()):
        for k in section:
            if not _KEY.fullmatch(k):
                raise ValueError(f'{p.name}: "{k}" is not a key (lowercase, digits, hyphens)')
    return Cheatsheet(
        common={k: str(v) for k, v in raw.get("common", {}).items()},
        exceptions={
            c: {k: str(v) for k, v in t.items()} for c, t in raw.get("exceptions", {}).items()
        },
        regroup={str(k): str(v) for k, v in raw.get("regroup", {}).items()},
    )


# --- the computed cheatsheet -----------------------------------------------------------------


@dataclass
class Answer:
    answer: str
    origin: str  # dictated, proposal-accepted, cv; or "common" / "exceptions.<cat>"
    form: str = ""  # id of the copy it comes from; empty if it comes from cheatsheet.toml
    date: str = ""


@dataclass
class Question:
    key: str
    variants: dict[str, list[str]] = field(default_factory=dict)  # label → copies
    types: list[str] = field(default_factory=list)
    platforms: list[str] = field(default_factory=list)
    seen: int = 0  # in how many forms
    current: dict[str, Answer] = field(default_factory=dict)  # category → answer
    history: dict[str, list[Answer]] = field(default_factory=dict)  # those no longer in force

    @property
    def conflict(self) -> str:
        """Whether the group looks wrong. Changing the answer is not; the same question being a
        number in one form and a text in another is."""
        return f"different types: {', '.join(self.types)}" if len(self.types) > 1 else ""


def compute(
    copies: list[FormCopy], sheet: Cheatsheet, categories: Iterable[str]
) -> dict[str, Question]:
    """Groups every copy by key and decides each category's current answer: the fixed one from
    cheatsheet.toml if there is one; otherwise the most recent given or accepted."""
    questions: dict[str, Question] = {}
    for cop in copies:  # already in date order: the last one seen is the most recent
        for f in cop.fields:
            q = questions.setdefault(sheet.key(f), Question(sheet.key(f)))
            ids = q.variants.setdefault(f.label, [])
            if cop.id not in ids:
                ids.append(cop.id)
            if f.type not in q.types:
                q.types.append(f.type)
            if cop.platform and cop.platform not in q.platforms:
                q.platforms.append(cop.platform)
            if f.answer and f.origin in _CONFIRMED:
                new = Answer(f.answer, f.origin, cop.id, cop.date)
                prev = q.current.get(cop.category)
                if prev and prev.answer != new.answer:
                    q.history.setdefault(cop.category, []).append(prev)
                q.current[cop.category] = new
    for q in questions.values():
        q.seen = len({i for ids in q.variants.values() for i in ids})
    # Common answers may be declared before they are seen in a form.
    for key in {*sheet.common, *(k for t in sheet.exceptions.values() for k in t)}:
        questions.setdefault(key, Question(key))
    for q in questions.values():
        for cat in categories:
            fixed = sheet.fixed(q.key, cat)
            if fixed:
                q.current[cat] = Answer(fixed[0], fixed[1])
    return dict(sorted(questions.items()))


@dataclass
class Coverage:
    category: str
    platform: str
    form: str  # the most recent copy of that pair
    fields: int
    answered: int  # how many of its fields have a current answer today in that category


def coverage(
    copies: list[FormCopy], questions: dict[str, Question], sheet: Cheatsheet
) -> list[Coverage]:
    """Per category and platform, how much of the last form could already be answered with
    today's cheatsheet alone. It is the figure that says when a category can go on its own."""
    last: dict[tuple[str, str], FormCopy] = {}
    for cop in copies:
        last[(cop.category, cop.platform)] = cop
    return [
        Coverage(
            cat,
            plat,
            cop.id,
            len(cop.fields),
            sum(cat in questions[sheet.key(c)].current for c in cop.fields),
        )
        for (cat, plat), cop in sorted(last.items())
    ]
