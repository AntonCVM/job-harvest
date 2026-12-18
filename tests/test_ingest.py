import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from harvest import captures as cap
from harvest.cli import main
from harvest.config import Captures
from harvest.seen import Seen

FIX = Path(__file__).parent / "fixtures" / "linkedin-job-easyapply.html"


def _capture(inbox: Path, base: str, url: str, html: str | None = None) -> None:
    (inbox / f"{base}.html").write_text(html if html is not None else FIX.read_text())
    (inbox / f"{base}_files").mkdir()
    (inbox / f"{base}_files" / "x.css").write_text("")
    (inbox / f"{base}.json").write_text(
        json.dumps(
            {
                "title": "t",
                "url": url,
                "browser": "google-chrome",
                "saved_at": "2026-09-18T05:05:09+02:00",
                "file": f"{base}.html",
            }
        )
    )


@pytest.fixture
def env(tmp_path, monkeypatch):  # type: ignore[no-untyped-def]
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    monkeypatch.setenv("CAPTURES_DIR", str(inbox))
    monkeypatch.setattr("harvest.config.CAPTURES", tmp_path / "captures")
    monkeypatch.setattr("harvest.emit.POSTINGS", tmp_path / "postings")
    monkeypatch.setattr("harvest.seen.DATA", tmp_path)
    monkeypatch.setattr("harvest.companies.MAPATIC_CSV", tmp_path / "no.csv")
    monkeypatch.setattr("harvest.companies.DETECTED_CSV", tmp_path / "no.csv")
    monkeypatch.setattr("harvest.companies.MANUAL_TOML", tmp_path / "no.toml")
    return tmp_path


def test_seen_status_and_migration(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import sqlite3

    db = tmp_path / "seen.sqlite"
    con = sqlite3.connect(db)  # the MVP's schema, with no hash or note
    con.execute("CREATE TABLE offers (url TEXT PRIMARY KEY, first_seen TEXT)")
    con.execute("INSERT INTO offers VALUES ('https://old/1', '2026-09-01')")
    con.commit()
    con.close()
    s = Seen(db)
    assert s.offer_status("https://old/1", "abc") == "changed"  # no previous hash
    assert s.offer_status("x", "abc") == "new"
    s.mark_offer("x", "abc", "/n.md")
    assert s.offer_status("x", "abc") == "same"
    assert s.offer_status("x", "def") == "changed"
    s.mark_offer("x", "def")  # keeps note and first_seen
    assert s.note_for("x") == "/n.md"
    assert s.db.execute("SELECT first_seen FROM offers WHERE url='x'").fetchone()[0]
    assert not s.offer_is_new("x")


def test_prune_keeps_newest_and_ages_the_rest(tmp_path) -> None:  # type: ignore[no-untyped-def]
    dest = tmp_path / "captures"
    dest.mkdir()
    now = datetime(2026, 10, 1, tzinfo=UTC)
    for i in range(14):  # 0 = the most recent
        base = f"c{i:02}"
        (dest / f"{base}.html").write_text("x")
        (dest / f"{base}.json").write_text(
            json.dumps({"url": "u", "ingested_at": (now - timedelta(days=3 * i)).isoformat()})
        )
    cfg = Captures(keep=10, max_age_days=30)
    old = cap.prune(cfg, dest, now, apply=False)
    # outside the top 10: c10..c13 (30, 33, 36, 39 days) → all ≥ 30 days
    assert sorted(c.base for c in old) == ["c10", "c11", "c12", "c13"]
    assert (dest / "c13.html").exists()  # apply=False does not delete
    cap.prune(Captures(keep=10, max_age_days=35), dest, now)
    assert sorted(p.stem for p in dest.glob("*.json")) == [f"c{i:02}" for i in range(12)]
    # with a large keep nothing is deleted, however old
    assert cap.prune(Captures(keep=100, max_age_days=0), dest, now) == []


def test_ingest_end_to_end(env, capsys) -> None:  # type: ignore[no-untyped-def]
    inbox = env / "inbox"
    _capture(inbox, "a", "https://www.linkedin.com/jobs/search/?currentJobId=4462792015")
    _capture(inbox, "other", "https://example.com/something")  # not LinkedIn: left alone

    assert main(["ingest", "--dry-run"]) == 0
    assert "1 new" in capsys.readouterr().out
    assert not (env / "postings").exists() and (inbox / "a.json").exists()

    assert main(["ingest"]) == 0
    out = capsys.readouterr().out
    notes = list((env / "postings").glob("*.md"))
    assert len(notes) == 1 and "axpe-consulting-cientifico-de-datos" in notes[0].name
    txt = notes[0].read_text()
    assert 'id: "linkedin:4462792015"' in txt
    assert 'origin: "[[linkedin]]"' in txt
    assert "work_mode: En remoto" in txt
    assert "published: 2026-09-03" in txt
    assert "recruiter: Nombre Apellido · IT Business Consultant en Axpe Consulting\n" in txt
    assert 'recruiter_url: "https://www.linkedin.com/in/nombre-apellido-000000000"' in txt
    assert "ats_url:\n" in txt  # Easy Apply: no external ATS, and no trailing space
    # archived: trio moved with ingested_at, the unrelated one stays
    assert not (inbox / "a.json").exists() and not (inbox / "a_files").exists()
    assert (inbox / "other.json").exists()
    moved = json.loads((env / "captures" / "a.json").read_text())
    assert moved["ingested_at"] and (env / "captures" / "a.html").exists()
    assert not (env / "captures" / "a_files").exists()  # the resources are not copied
    assert "1 captures copied" in out

    # same posting again: no changes, archived all the same
    _capture(inbox, "b", "https://www.linkedin.com/jobs/view/4462792015/")
    main(["ingest"])
    assert "1 unchanged" in capsys.readouterr().out
    assert len(list((env / "postings").glob("*.md"))) == 1

    # description changed: appended to the note, no new note is created
    html = FIX.read_text().replace("Data Scientist – Data & AI", "Data Scientist – Data & AI (v2)")
    _capture(inbox, "c", "https://www.linkedin.com/jobs/view/4462792015/", html)
    main(["ingest"])
    assert "1 updated" in capsys.readouterr().out
    assert len(list((env / "postings").glob("*.md"))) == 1
    assert "## Updates\n- " in notes[0].read_text()
    assert "- 2026-" in notes[0].read_text()
    assert " description (source: capture:c)\n" in notes[0].read_text()  # the shared source

    # broken capture: reported, and it stays in the inbox
    _capture(inbox, "broken", "https://www.linkedin.com/jobs/view/1/", "<html><p>x</p></html>")
    main(["ingest"])
    assert "1 error" in capsys.readouterr().out
    assert (inbox / "broken.json").exists()


def test_ingest_exclude_by_title(env, capsys) -> None:  # type: ignore[no-untyped-def]
    inbox = env / "inbox"
    html = FIX.read_text().replace("Científico de datos", "Becario de datos")
    _capture(inbox, "a", "https://www.linkedin.com/jobs/view/4462792015/", html)
    main(["ingest"])
    assert "1 discarded" in capsys.readouterr().out
    assert not (env / "postings").exists()
    assert (env / "captures" / "a.json").exists()  # processed all the same


def test_ingest_requires_captures_dir(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("CAPTURES_DIR", raising=False)
    with pytest.raises(SystemExit):
        main(["ingest", "--dry-run"])


def test_capture_helpers(tmp_path) -> None:  # type: ignore[no-untyped-def]
    _capture(tmp_path, "z", "u")
    (tmp_path / "junk.json").write_text("{not json")
    caps = cap.discover(tmp_path)
    assert [c.base for c in caps] == ["z"]
    c = caps[0]
    assert c.saved_at is not None and c.saved_at.isoformat() == "2026-09-18"
    assert c.ingested_at is None
    shutil.rmtree(c.files_dir)  # without _files it is archived too
    moved = cap.archive(c, tmp_path / "dest", datetime(2026, 9, 20, tzinfo=UTC))
    assert moved.ingested_at == datetime(2026, 9, 20, tzinfo=UTC)
    assert moved.html_path.exists() and c.json_path.exists()  # copying does not touch the inbox
    assert cap.remove(c) and not c.json_path.exists() and not c.html_path.exists()


def test_the_company_list_is_not_mixed_into_the_note(env) -> None:  # type: ignore[no-untyped-def]
    """A LinkedIn posting from a company that is on the list: the note only carries what LinkedIn
    said. It used to inherit name, website and careers page from the list, with no trace of it."""
    (env / "no.toml").write_text(
        '[[company]]\nname = "Axpe Consulting"\nweb = "https://axpe.example"\n'
        'careers_url = "https://axpe.example/empleo"\nats = "greenhouse"\nats_slug = "axpe"\n'
    )
    _capture(env / "inbox", "a", "https://www.linkedin.com/jobs/view/4462792015/")
    assert main(["ingest"]) == 0
    txt = next((env / "postings").glob("*.md")).read_text()
    assert "ats_url:\n" in txt  # Easy Apply: no external link, and not the list's page
    assert 'company_url: "https://www.linkedin.com/company/axpe-consulting/"' in txt
    assert "axpe.example" not in txt
    assert 'company: "[[axpe-consulting]]"' in txt  # the tie to the list is this link


def test_inbox_that_forbids_deletion_does_not_reingest(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A paddock's shared folder: it can be read, but what the host left there cannot be deleted.
    The capture is copied, stays in the inbox, and the next pass does not ingest it again
    even if retention already deleted it from <data>/captures/."""
    inbox = env / "inbox"
    _capture(inbox, "a", "https://www.linkedin.com/jobs/view/4462792015/")

    def forbid(self, *a, **k):  # type: ignore[no-untyped-def]
        raise PermissionError("not yours")

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", forbid)
        assert main(["ingest"]) == 0
    assert (inbox / "a.json").exists()  # still in the inbox
    notes = list((env / "postings").glob("*.md"))
    assert len(notes) == 1
    for f in (env / "captures").glob("a.*"):  # retention deleted it from <data>/captures/
        f.unlink()
    assert main(["ingest"]) == 0
    assert list((env / "postings").glob("*.md")) == notes
    assert not list((env / "captures").glob("a.*"))  # not ingested again


def test_watch_ingests_what_is_there_and_what_arrives(env, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    """`ingest --watch`: on start it ingests what is pending; when a capture arrives, another
    pass; stopping exits cleanly. `watchfiles.watch` is replaced by a simulated arrival."""
    import watchfiles

    _capture(env / "inbox", "a", "https://www.linkedin.com/jobs/view/4462792015/")
    calls = []

    def one_arrives(path, **kw):  # type: ignore[no-untyped-def]
        calls.append(kw)
        _capture(env / "inbox", "b", "https://www.linkedin.com/jobs/view/4462792015/")
        yield {(watchfiles.Change.added, str(env / "inbox" / "b.json"))}
        kw["stop_event"].set()

    monkeypatch.setattr(watchfiles, "watch", one_arrives)
    assert main(["ingest", "--watch"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("watching ") and "watch stopped" in out
    assert "1 new" in out and "1 unchanged" in out  # a on start; b, the same posting, on arrival
    assert len(calls) == 1 and calls[0]["recursive"] is False
    watch_filter = calls[0]["watch_filter"]
    assert watch_filter(watchfiles.Change.added, "x.json") and not watch_filter(
        watchfiles.Change.added, "x.html"
    )
    assert not watch_filter(watchfiles.Change.deleted, "x.json")
