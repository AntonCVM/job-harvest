"""Where each of the user's CVs is, so nobody has to guess.

CVs live outside the project, in two directories set in `.env.local`:

- `CV_MD`: the source, `<category>.md`. It is what gets read to answer a form.
- `CV_PDF`: the compiled ones, `<category>/{with-photo,without-photo}/<name>.<format>`. It is
  what gets attached: `pdf`, and also `docx`, `html` or `txt` if they exist.

Each CV exists in the languages of `[forms].languages` in <config>/profile.toml (default: just
`en`). The first is the primary language and has no suffix; every other one is the same name
with `-<code>` after the category (`data.md`, `data-es.md`, `data-es/without-photo/…`). A
language is not another category: it is the same CV told in another language, and the
cheatsheet's answers are still those of its category.

Only the categories of `[forms].categories` in <config>/profile.toml count, one per CV.
Anything else in those directories (someone else's CV, drafts) does not exist for this command,
and so not for an agent that uses it either. With or without photo: the rule is in
docs/applying.md, "With or without a photo".
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

VARIANTS = {"no": "without-photo", "yes": "with-photo"}
LANGUAGES = ["en"]  # default of `[forms].languages`: the first is the primary, unsuffixed
FORMATS = ("md", "pdf", "docx", "html", "txt")


def directories() -> dict[str, str]:
    """{variable: directory} for the two variables, "" if it is not set."""
    return {v: str(d) if (d := _dir(v)) else "" for v in ("CV_MD", "CV_PDF")}


def _dir(var: str) -> Path | None:
    v = os.environ.get(var, "").strip()
    return Path(v).expanduser() if v else None


def _suffix(languages: list[str], lang: str) -> str:
    """A language's name suffix in both directories: none for the primary one."""
    return "" if lang == languages[0] else f"-{lang}"


@dataclass
class Cv:
    category: str
    language: str = LANGUAGES[0]
    md: str = ""  # the path, or "" if missing
    # {"without-photo": {"pdf": path, …}, "with-photo": {…}}
    compiled: dict[str, dict[str, str]] = field(default_factory=dict)


def _compiled(d: Path, fmt: str) -> list[Path]:
    """The `<name>.<format>` files of a directory. A single extension: `X.docx.txt` is the text
    extracted from the docx, not the CV in txt."""
    return sorted(p for p in d.glob(f"*.{fmt}") if p.is_file() and len(p.suffixes) == 1)


def inventory(categories: list[str], languages: list[str] = LANGUAGES) -> list[Cv]:
    """What there is of each category in each language. One that has nothing is listed anyway,
    empty: that is information."""
    md_dir, pdf_dir = _dir("CV_MD"), _dir("CV_PDF")
    out = []
    for cat in categories:
        for lang in languages:
            cv, name = Cv(cat, lang), cat + _suffix(languages, lang)
            if md_dir and (p := md_dir / f"{name}.md").is_file():
                cv.md = str(p)
            for sub in VARIANTS.values():
                d = pdf_dir / name / sub if pdf_dir else None
                if d and d.is_dir():
                    cv.compiled[sub] = {
                        f: str(hit[0]) for f in FORMATS[1:] if len(hit := _compiled(d, f)) == 1
                    }
            out.append(cv)
    return out


def path(
    categories: list[str],
    category: str,
    fmt: str = "pdf",
    photo: str = "no",
    lang: str = "",
    languages: list[str] = LANGUAGES,
) -> Path:
    """The path of one CV; `lang` "" is the primary language. Anything that does not fit is an
    error that says what to do."""
    if category not in categories:
        raise LookupError(
            f'"{category}" is not a CV category; there are: '
            f"{', '.join(categories)} ([forms] in <config>/profile.toml)"
        )
    if fmt not in FORMATS:
        raise ValueError(f'format "{fmt}"; there are: {", ".join(FORMATS)}')
    lang = lang or languages[0]
    if lang not in languages:
        raise ValueError(
            f'language "{lang}"; there are: {", ".join(languages)} '
            "([forms] languages in <config>/profile.toml)"
        )
    name = category + _suffix(languages, lang)
    var = "CV_MD" if fmt == "md" else "CV_PDF"
    base = _dir(var)
    if base is None:
        raise LookupError(f"{var} is not set in .env.local (see .env.local.example)")
    if fmt == "md":
        p = base / f"{name}.md"
    else:
        sub = VARIANTS[photo]
        hits = _compiled(base / name / sub, fmt)
        if len(hits) > 1:
            raise LookupError(
                f"{len(hits)} .{fmt} files in {base / name / sub}: cannot tell which one it is"
            )
        other = _compiled(base / name / VARIANTS["yes" if photo == "no" else "no"], fmt)
        if not hits:
            hint = ""
            if other:
                hint = f"; there is one {'with' if photo == 'no' else 'without'} photo"
            raise LookupError(f"no .{fmt} {sub.replace('-', ' ')} for {name}{hint}")
        p = hits[0]
    if not p.is_file():
        raise LookupError(f"{p} does not exist")
    return p
