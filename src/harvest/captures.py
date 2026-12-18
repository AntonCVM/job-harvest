"""Capture inbox (web-capture's Super+Alt+A) → <data>/captures/, with retention.

Each capture is three pieces with the same base name: `T.json` (url, title, browser, date),
`T.html` (live DOM) and `T_files/` (resources; not used). The inbox lives outside the project
($CAPTURES_DIR); once processed, the `.html` and the `.json` are copied here, with `ingested_at`
recorded, and the capture is removed from the inbox if possible. If the inbox does not allow it
(a paddock's shared folder: the owner is the host, which sweeps it by age), it stays there, and
`seen.sqlite` (table `captures`) remembers it was already ingested.

Retention: the `keep` most recent (by `ingested_at`) are always kept; the rest are deleted
once they reach `max_age_days`. That way there are always a few for reference when debugging
the parser after LinkedIn changes the DOM, without piling up megabytes forever.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import config
from .config import Captures


@dataclass
class Capture:
    json_path: Path
    meta: dict[str, str]

    @property
    def base(self) -> str:
        return self.json_path.stem

    @property
    def html_path(self) -> Path:
        return self.json_path.with_name(self.meta.get("file") or f"{self.base}.html")

    @property
    def files_dir(self) -> Path:
        return self.json_path.with_name(f"{self.base}_files")

    @property
    def url(self) -> str:
        return self.meta.get("url", "")

    @property
    def saved_at(self) -> date | None:
        v = self.meta.get("saved_at", "")
        try:
            return datetime.fromisoformat(v).date() if v else None
        except ValueError:
            return None

    @property
    def ingested_at(self) -> datetime | None:
        v = self.meta.get("ingested_at", "")
        try:
            return datetime.fromisoformat(v) if v else None
        except ValueError:
            return None


def discover(src: Path) -> list[Capture]:
    out = []
    for j in sorted(src.glob("*.json")):
        try:
            meta = json.loads(j.read_text())
        except ValueError:
            continue
        if isinstance(meta, dict) and "url" in meta:
            out.append(Capture(j, {k: str(v) for k, v in meta.items()}))
    return out


def archive(cap: Capture, dest: Path | None = None, now: datetime | None = None) -> Capture:
    """Copies the `.html` and the `.json` (with `ingested_at`) to <data>/captures/. Returns the
    capture in its new place; the original is not touched (that is `remove`)."""
    dest = dest or config.CAPTURES
    dest.mkdir(parents=True, exist_ok=True)
    meta = dict(cap.meta, ingested_at=(now or datetime.now(UTC)).isoformat(timespec="seconds"))
    if cap.html_path.exists():
        shutil.copyfile(cap.html_path, dest / cap.html_path.name)
    (dest / cap.json_path.name).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return Capture(dest / cap.json_path.name, meta)


def remove(cap: Capture) -> bool:
    """Removes the capture from the inbox. False if the inbox does not allow it (not ours): it
    stays there."""
    try:
        cap.json_path.unlink(missing_ok=True)
        cap.html_path.unlink(missing_ok=True)
        if cap.files_dir.exists():
            shutil.rmtree(cap.files_dir)
    except PermissionError:
        return False
    return True


def prune(
    cfg: Captures, dest: Path | None = None, now: datetime | None = None, *, apply: bool = True
) -> list[Capture]:
    """Returns the captures that are surplus (and deletes them if apply)."""
    dest = dest or config.CAPTURES
    if not dest.exists():
        return []
    now = now or datetime.now(UTC)
    caps = sorted(
        discover(dest),
        key=lambda c: c.ingested_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    old = []
    for c in caps[cfg.keep :]:
        at = c.ingested_at
        if at is None or now - at >= timedelta(days=cfg.max_age_days):
            old.append(c)
    if apply:
        for c in old:
            shutil.rmtree(c.files_dir, ignore_errors=True)
            c.html_path.unlink(missing_ok=True)
            c.json_path.unlink(missing_ok=True)
    return old
