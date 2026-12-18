"""An index of what the project has already done: which postings it emitted (with which
description hash and in which note) and which hash each careers page had. The truth about the
postings lives in the notes under <data>/notes/postings/, not here: this can be deleted and is
rebuilt by ingesting again.

Each posting's note is stored relative to this database's directory (<data>), so that moving
<data> as a whole breaks nothing; a path from outside is stored as it is. On opening, absolute
rows that fall inside <data> (from before this change) are turned relative."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from .config import DATA


class Seen:
    def __init__(self, path: Path | None = None) -> None:
        path = path or DATA / "seen.sqlite"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.base = path.parent.resolve()
        self.db = sqlite3.connect(path)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS offers (url TEXT PRIMARY KEY, first_seen TEXT);
            CREATE TABLE IF NOT EXISTS pages (company TEXT PRIMARY KEY, hash TEXT, checked TEXT);
            -- Which postings each board listed at the last read. It only serves to notice a
            -- change (it was there and is gone; it was not and comes back): what reaches the note
            -- is the transition, never "I have seen it again".
            -- Inbox captures already ingested, by base name. The inbox may not allow deleting
            -- them (a paddock's shared folder: the host owns it), and <data>/captures/ has
            -- retention: without this, a capture that retention already deleted would be
            -- ingested again while it stays in the inbox.
            CREATE TABLE IF NOT EXISTS captures (base TEXT PRIMARY KEY, ingested_at TEXT);
            CREATE TABLE IF NOT EXISTS presence (
                board TEXT, key TEXT, present INTEGER, changed TEXT,
                PRIMARY KEY (board, key)
            );
            """
        )
        # Columns added after the MVP; the key is still called url for compatibility.
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(offers)")}
        for col in ("hash", "note"):
            if col not in cols:
                self.db.execute(f"ALTER TABLE offers ADD COLUMN {col} TEXT")
        for url, note in self.db.execute("SELECT url, note FROM offers WHERE note LIKE '/%'"):
            rel = self._to_stored(note)
            if rel != note:
                self.db.execute("UPDATE offers SET note=? WHERE url=?", (rel, url))
        self.db.commit()

    def _to_stored(self, note: str) -> str:
        """The path as it is stored: relative to <data> if it falls inside, otherwise as is."""
        if not note or not Path(note).is_absolute():
            return note
        try:
            return Path(note).resolve().relative_to(self.base).as_posix()
        except ValueError:
            return note

    def _from_stored(self, note: str) -> str:
        """The absolute path of a stored note (relative to <data>, or absolute from before)."""
        if not note or Path(note).is_absolute():
            return note
        return str(self.base / note)

    def offer_is_new(self, key: str) -> bool:
        return self.db.execute("SELECT 1 FROM offers WHERE url=?", (key,)).fetchone() is None

    def offer_status(self, key: str, h: str) -> str:
        """ "new" if not emitted; "same" if emitted with this hash; "changed" if with another."""
        row = self.db.execute("SELECT hash FROM offers WHERE url=?", (key,)).fetchone()
        if row is None:
            return "new"
        return "same" if row[0] == h else "changed"

    def note_for(self, key: str) -> str:
        row = self.db.execute("SELECT note FROM offers WHERE url=?", (key,)).fetchone()
        return self._from_stored(row[0] or "") if row else ""

    def mark_offer(self, key: str, h: str = "", note: str = "") -> None:
        row = self.db.execute("SELECT first_seen, note FROM offers WHERE url=?", (key,)).fetchone()
        first = row[0] if row else date.today().isoformat()
        note = self._to_stored(note) if note else ((row[1] or "") if row else "")
        self.db.execute(
            "INSERT OR REPLACE INTO offers (url, first_seen, hash, note) VALUES (?, ?, ?, ?)",
            (key, first, h, note),
        )
        self.db.commit()

    def capture_done(self, base: str) -> bool:
        return (
            self.db.execute("SELECT 1 FROM captures WHERE base=?", (base,)).fetchone() is not None
        )

    def mark_capture(self, base: str, at: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO captures VALUES (?, ?)", (base, at))
        self.db.commit()

    def page_changed(self, company: str, h: str, *, record: bool = True) -> bool | None:
        """True if it changed, False if the same, None if it is the first time it is checked.

        With record=False it only queries: a dry run must not move the baseline."""
        row = self.db.execute("SELECT hash FROM pages WHERE company=?", (company,)).fetchone()
        if record:
            self.db.execute(
                "INSERT OR REPLACE INTO pages VALUES (?, ?, ?)",
                (company, h, date.today().isoformat()),
            )
            self.db.commit()
        if row is None:
            return None
        return bool(row[0] != h)

    def presence(self, board: str) -> dict[str, bool]:
        """{posting key: whether it was there at the last read} for a board."""
        rows = self.db.execute("SELECT key, present FROM presence WHERE board=?", (board,))
        return {k: bool(v) for k, v in rows}

    def mark_presence(
        self, board: str, keys: set[str], *, record: bool = True
    ) -> tuple[list[str], list[str]]:
        """Records which postings a board lists today. Returns (gone, back) relative to the
        previous read; a key never seen before is neither of the two. With record=False it
        only computes."""
        before = self.presence(board)
        gone = sorted(k for k, v in before.items() if v and k not in keys)
        back = sorted(k for k in keys if before.get(k) is False)
        if record:
            today = date.today().isoformat()
            for k in keys:
                changed = today if k not in before or k in back else None
                self.db.execute(
                    "INSERT INTO presence VALUES (?, ?, 1, ?) ON CONFLICT(board, key) "
                    "DO UPDATE SET present=1, changed=COALESCE(excluded.changed, changed)",
                    (board, k, changed),
                )
            for k in gone:
                self.db.execute(
                    "UPDATE presence SET present=0, changed=? WHERE board=? AND key=?",
                    (today, board, k),
                )
            self.db.commit()
        return gone, back
