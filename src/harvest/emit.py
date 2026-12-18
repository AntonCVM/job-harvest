"""Writes a posting as a Markdown note with frontmatter, in <data>/notes/postings/.

Obsidian format (YAML frontmatter + wikilinks) to mix the structured part with what is written
by hand. The project knows nothing else about Obsidian: <data>/notes/ is opened as a vault of
its own (never inside another trusted one: the notes carry text from the web), and nothing
here depends on it.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .config import POSTINGS
from .model import Posting, slugify

ORIGIN = {"linkedin": "[[linkedin]]"}  # default: [[company-site]]


def _yaml(v: str) -> str:
    if not v:
        return ""
    if any(ch in v for ch in ":#") or v[:1] in "[]{}&*!|>'\"%@`,-":
        return '"' + v.replace('"', '\\"') + '"'
    return v


# What a note that came out without a description carries; `describe` only writes over this.
NO_DESCRIPTION = "(no description in the API; open the URL)"


def _fence(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def target_dir() -> Path:
    return POSTINGS


def write(
    o: Posting,
    when: date | None = None,
    *,
    origin: str = "",
    notice: str = "",
    provenance: tuple[str, ...] = ("job-harvest authored",),
) -> Path:
    """Writes the note. `origin`, `notice` and `provenance` are passed only by callers that are
    not an automatic source (`harvest note`): where the posting came from and who put in the
    data."""
    today = (when or date.today()).isoformat()
    d = target_dir()
    d.mkdir(parents=True, exist_ok=True)
    base = f"{today}-{slugify(o.company.name)}-{slugify(o.title)}"
    path, n = d / f"{base}.md", 2
    while path.exists():
        path, n = d / f"{base}-{n}.md", n + 1

    fence = _fence(o.description)
    origin = f"[[{origin}]]" if origin else ORIGIN.get(o.source, "[[company-site]]")
    where = "LinkedIn" if o.source == "linkedin" else f"the company's {o.source or 'site'}"
    notice = notice or f"Detected automatically by `job-harvest` on {where}."
    prov = "\n".join(f"  - {p}" for p in provenance)
    body = f"""---
tags: [job-search, posting]
title: {_yaml(o.title)}
company: "[[{o.company.slug}]]"
origin: "{origin}"
id: {_yaml(o.key)}
url: {_yaml(o.url)}
ats: {_yaml(o.ats_name)}
ats_url: {_yaml(o.apply_url or o.company.careers_url)}
form: {_yaml(o.form_url)}
company_url: {_yaml(o.company_url or o.company.web)}
recruiter: {_yaml(o.recruiter)}
recruiter_url: {_yaml(o.recruiter_url)}
work_mode: {_yaml(o.modality)}
employment: {_yaml(o.employment)}
location: {_yaml(o.location)}
salary:
published: {_yaml(o.published)}
expires: {_yaml(o.expires)}
applicants: {_yaml(o.applies)}
detected: {today}
submitted:
status: detected
outcome:
requirements: []
cv:
provenance:
{prov}
---

# {o.title} — {o.company.name}

> [!warning] Captured, not expanded
> {notice}
> Once you decide to apply, bring in the template's sections.

## Original description

{fence}
{o.description or NO_DESCRIPTION}
{fence}

## First impression


"""
    path.write_text("\n".join(ln.rstrip() for ln in body.split("\n")))
    return path


def append_update(path: Path, line: str) -> None:
    """Appends a line to the "Updates" section of an existing note, leaving the rest alone."""
    text = path.read_text().rstrip("\n")
    if "\n## Updates\n" not in text + "\n":
        text += "\n\n## Updates\n"
    path.write_text(text.rstrip("\n") + f"\n- {line}\n")


def describe(path: Path, text: str, provenance: str, *, apply: bool = True) -> None:
    """Puts the description into a note that came out without one (the reader does not bring
    it, or the page does not serve job-harvest). Only over the placeholder text: a description
    already there is not rewritten. `provenance` (where the text comes from and who copied it)
    is appended to the frontmatter's `provenance` list."""
    text = text.strip()
    if not text:
        raise ValueError("the description is empty")
    s = path.read_text()
    m = re.search(
        r"(## Original description\n\n)(`{3,})\n" + re.escape(NO_DESCRIPTION) + r"\n\2\n", s
    )
    if not m:
        raise ValueError(f"{path.name} already has a description: not rewritten")
    fence = _fence(text)
    s = f"{s[: m.start()]}{m.group(1)}{fence}\n{text}\n{fence}\n{s[m.end() :]}"
    s, n = re.subn(
        r"^(provenance:\n(?:  - .*\n)*)",
        lambda p: f"{p.group(1)}  - {provenance}\n",
        s,
        count=1,
        flags=re.M,
    )
    if not n:
        raise ValueError(f"{path.name} has no `provenance:` in its frontmatter")
    if apply:
        path.write_text(s)
