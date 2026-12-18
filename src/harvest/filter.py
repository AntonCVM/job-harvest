"""The `[filter]` filter: a posting's title and location."""

from __future__ import annotations

import re
from functools import cache

from .config import Filter
from .model import Posting

# What says how the work is done, not where. A location that only says this has no place.
_NO_PLACE = re.compile(r"h[íi]brid[oa]|hybrid|presencial|on-?site|[\s·,;:|()/-]+", re.I)


def place(location: str) -> str:
    """The location without the work mode: "Madrid (Híbrido)" → "Madrid"; "Híbrido" → ""."""
    return _NO_PLACE.sub(" ", location).strip()


def _location_ok(locations: list[str], location: str) -> bool:
    """Each entry in `locations` is a fragment of the location, except "": that one accepts the
    ones that do not say where (empty, or just "Híbrido"). Not knowing where does not count
    against."""
    loc = location.lower()
    return any(k.lower() in loc if k else not place(location) for k in locations)


@cache
def words(entries: tuple[str, ...]) -> re.Pattern[str]:
    """A `[filter]` list as a pattern: each entry matches as a whole word, or with any ending
    if it ends in `*`. Case-insensitive."""
    parts = [
        re.escape(p.removesuffix("*")) + ("" if p.endswith("*") else r"(?!\w)") for p in entries
    ]
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + ")", re.I)


def passes(f: Filter, o: Posting) -> bool:
    if f.include and not words(tuple(f.include)).search(o.title):
        return False
    if f.exclude and words(tuple(f.exclude)).search(o.title):
        return False
    return not f.locations or _location_ok(f.locations, o.location)
