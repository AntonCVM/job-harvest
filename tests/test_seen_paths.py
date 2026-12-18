"""seen.sqlite stores each posting's note relative to <data>: moving <data> does not break it."""

import shutil
import sqlite3
from pathlib import Path

from harvest.seen import Seen


def test_stores_relative_and_returns_absolute(tmp_path: Path) -> None:
    data = tmp_path / "data"
    note = data / "notes" / "postings" / "a.md"
    s = Seen(data / "seen.sqlite")
    s.mark_offer("k", "h", str(note))
    stored = s.db.execute("SELECT note FROM offers WHERE url='k'").fetchone()[0]
    assert stored == "notes/postings/a.md"
    assert s.note_for("k") == str(note.resolve())


def test_moving_data_does_not_break_the_path(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    Seen(old / "seen.sqlite").mark_offer("k", "h", str(old / "notes/postings/a.md"))
    shutil.move(old, new)
    assert Seen(new / "seen.sqlite").note_for("k") == str((new / "notes/postings/a.md").resolve())


def test_path_from_outside_stays_as_is(tmp_path: Path) -> None:
    s = Seen(tmp_path / "data" / "seen.sqlite")
    s.mark_offer("k", "h", "/some/other/place/n.md")
    assert s.note_for("k") == "/some/other/place/n.md"


def test_old_absolute_rows_turn_relative_on_open(tmp_path: Path) -> None:
    data = tmp_path / "data"
    Seen(data / "seen.sqlite")  # creates the schema
    db = sqlite3.connect(data / "seen.sqlite")
    inside = str((data / "notes/postings/a.md").resolve())
    db.execute(
        "INSERT INTO offers (url, first_seen, hash, note) VALUES ('d', '2026-01-01', '', ?)",
        (inside,),
    )
    db.execute(
        "INSERT INTO offers (url, first_seen, hash, note) "
        "VALUES ('f', '2026-01-01', '', '/outside/b.md')"
    )
    db.commit()
    db.close()
    s = Seen(data / "seen.sqlite")
    rows = dict(s.db.execute("SELECT url, note FROM offers"))
    assert rows == {"d": "notes/postings/a.md", "f": "/outside/b.md"}
    assert s.note_for("d") == inside


def test_mark_offer_without_note_keeps_the_stored_one(tmp_path: Path) -> None:
    data = tmp_path / "data"
    s = Seen(data / "seen.sqlite")
    s.mark_offer("k", "h1", str(data / "notes/postings/a.md"))
    s.mark_offer("k", "h2")
    assert (
        s.db.execute("SELECT note FROM offers WHERE url='k'").fetchone()[0] == "notes/postings/a.md"
    )
