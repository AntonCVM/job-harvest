import json
from datetime import date
from pathlib import Path

import pytest

from harvest import board as brd
from harvest import tracking as trk
from harvest.cli import main
from harvest.config import Tracking, load

CAT = load().events
TODAY = date(2026, 10, 1)


def _note(
    tmp_path: Path,
    name: str,
    log: str = "",
    detected: str = "2026-09-01",
    origin: str = "linkedin",
) -> trk.Note:
    """A note with its log and the frontmatter already projected, as `status log` would leave it."""
    d = tmp_path / "postings"
    d.mkdir(exist_ok=True)
    p = d / f"{detected}-{name}.md"
    p.write_text(
        f'---\ntitle: Backend {name}\ncompany: "[[{name}]]"\n'
        f'origin: "[[{origin}]]"\ndetected: {detected}\n'
        "submitted: \nstatus: detected\noutcome: \n---\n\n# Backend\n"
        + (f"\n## Updates\n{log}" if log else "")
    )
    trk.rebuild(trk.read(p, CAT))
    return trk.read(p, CAT)


def test_response_is_the_other_sides_first_after_submitting(tmp_path: Path) -> None:
    n = _note(
        tmp_path,
        "a",
        "- 2026-09-02 contact\n- 2026-09-05 submitted\n- 2026-09-06 ack\n- 2026-09-09 rejected\n",
    )
    assert brd.response(n, CAT) == "2026-09-09"  # neither the earlier contact nor the ack count
    assert brd.response(_note(tmp_path, "b", "- 2026-09-05 submitted\n"), CAT) == ""
    assert brd.response(_note(tmp_path, "c", "- 2026-09-05 discard\n"), CAT) == ""


def test_what_is_voided_does_not_count_in_the_figures(tmp_path: Path) -> None:
    n = _note(
        tmp_path,
        "a",
        "- 2026-09-05 submitted\n- 2026-09-06 contact\n"
        "- 2026-09-07 void (voids: 2026-09-06 contact)\n",
    )
    assert brd.response(n, CAT) == ""
    assert not brd.reached_active(n, CAT)
    m = brd.metrics([n], CAT, TODAY)
    assert m["funnel"]["responded"] == 0
    assert "contact" not in m["notes_with_event"]


def test_past_appointment_without_follow_up_asks_for_attention(tmp_path: Path) -> None:
    past = _note(
        tmp_path, "a", "- 2026-09-05 submitted\n- 2026-09-20 interview (when: 2026-09-28)\n"
    )
    assert brd.appointment(past, TODAY) == {
        "event": "interview",
        "date": "2026-09-28",
        "state": "past",
        "days": -3,
    }
    handled = _note(
        tmp_path,
        "b",
        "- 2026-09-05 submitted\n"
        "- 2026-09-20 interview (when: 2026-09-28)\n"
        "- 2026-09-29 contact: they liked it\n",
    )
    assert brd.appointment(handled, TODAY) is None
    upcoming = _note(
        tmp_path, "c", "- 2026-09-05 submitted\n- 2026-09-20 assessment (deadline: 2026-10-04)\n"
    )
    assert brd.appointment(upcoming, TODAY)["state"] == "upcoming"  # type: ignore[index]
    undated = _note(tmp_path, "d", "- 2026-09-05 submitted\n- 2026-09-20 interview (when: ?)\n")
    assert brd.appointment(undated, TODAY)["state"] == "no-date"  # type: ignore[index]


def test_decisions_by_threshold_and_with_catalog_events(tmp_path: Path) -> None:
    silent = _note(tmp_path, "silent", "- 2026-09-05 submitted\n")  # 26 days without moving
    recent = _note(tmp_path, "recent", "- 2026-09-25 submitted\n")
    stalled = _note(tmp_path, "stalled")  # detected on 1/9
    new = _note(tmp_path, "new", detected="2026-09-29")
    active = _note(tmp_path, "active", "- 2026-09-05 submitted\n- 2026-09-20 contact\n")
    blocks = {
        b["key"]: b
        for b in brd.decisions([silent, recent, stalled, new, active], CAT, Tracking(21, 7), TODAY)
    }
    assert [d["company"] for d in blocks["silence"]["notes"]] == ["silent"]
    assert [d["company"] for d in blocks["detected"]["notes"]] == ["stalled"]
    assert [d["company"] for d in blocks["active"]["notes"]] == ["active"]
    assert blocks["silence"]["events"] == ["silence"]  # they come from the catalog, not the code
    assert set(blocks["detected"]["events"]) == {"submitted", "discard"}


def test_filters(tmp_path: Path) -> None:
    a = _note(tmp_path, "acme", "- 2026-09-05 submitted\n")
    b = _note(tmp_path, "globex", origin="tecnoempleo", detected="2026-09-20")
    c = _note(tmp_path, "initech", "- 2026-09-05 discard\n")
    every = [a, b, c]

    def f(**kw: object) -> list[str]:
        return [n.company for n in brd.NoteFilter(**kw).apply(every, TODAY)]  # type: ignore[arg-type]

    assert f() == ["acme", "globex", "initech"]
    assert f(statuses=["applied", "detected"]) == ["acme", "globex"]
    assert f(outcomes=["discarded"]) == ["initech"]
    assert f(origin="tecnoempleo") == ["globex"]
    assert f(since="2026-09-10") == ["globex"]
    assert f(until="2026-09-10") == ["acme", "initech"]
    assert f(idle=20) == ["acme", "initech"]
    assert f(search="GLOB") == ["globex"]
    assert f(statuses=["applied"], origin="tecnoempleo") == []


def test_metrics_funnel_and_breakdowns(tmp_path: Path) -> None:
    notes = [
        _note(tmp_path, "a", "- 2026-09-22 submitted (via: ats)\n- 2026-09-24 rejected\n"),
        _note(tmp_path, "b", "- 2026-09-23 submitted (via: email)\n- 2026-09-24 contact\n"),
        _note(tmp_path, "c", "- 2026-09-23 submitted (via: ats)\n"),
        _note(tmp_path, "d"),
    ]
    m = brd.metrics(notes, CAT, TODAY, weeks=2)
    assert m["funnel"] == {
        "detected": 4,
        "applied": 3,
        "responded": 2,
        "reached_active": 1,
        "accepted": 0,
    }
    assert m["days_to_response"] == {"n": 2, "median": 1.5, "min": 1, "max": 2}
    assert m["days_waiting"] == {"n": 1, "median": 8, "min": 8, "max": 8}
    assert m["weeks"][0] == {
        "monday": "2026-09-21",
        "detected": 0,
        "submitted": 3,
        "responses": 2,
    }
    by_sub = {g["key"]: g for g in m["by_submission"]}
    assert by_sub["via: ats"] == {
        "key": "via: ats",
        "notes": 2,
        "applied": 2,
        "responded": 1,
    }
    text = "\n".join(brd.summary_text(m))
    assert "67% of those applied" in text
    json.dumps(m)  # everything can be dumped as is


def test_card_marks_what_is_voided(tmp_path: Path) -> None:
    n = _note(
        tmp_path,
        "a",
        "- 2026-09-05 submitted\n- 2026-09-06 rejected\n"
        "- 2026-09-07 void (voids: 2026-09-06 rejected)\n",
    )
    f = brd.card(n, CAT, TODAY, [])
    assert [(ln["event"], ln["voided"]) for ln in f["log"]] == [
        ("submitted", False),
        ("rejected", True),
        ("void", False),
    ]
    assert f["log"][0]["leads_to"] == {"status": "applied", "outcome": None}
    assert "✗ voided" in "\n".join(brd.card_text(f, TODAY))


@pytest.fixture
def postings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _note(tmp_path, "acme", "- 2026-09-05 submitted (via: ats)\n")
    _note(tmp_path, "globex")
    monkeypatch.setattr("harvest.tracking.POSTINGS", tmp_path / "postings")
    return tmp_path / "postings"


def _json(capsys: pytest.CaptureFixture[str]) -> dict:  # type: ignore[type-arg]
    return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]


def test_cli_json(postings: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["status", "--json", "--status", "applied"]) == 0
    d = _json(capsys)
    assert (d["total"], d["matching"], d["filters"]) == (2, 1, {"statuses": ["applied"]})
    assert d["groups"][0]["notes"][0]["company"] == "acme"

    assert main(["status", "summary", "--json"]) == 0
    assert _json(capsys)["funnel"]["applied"] == 1

    assert main(["status", "show", "acme", "--json"]) == 0
    assert _json(capsys)["log"][0]["fields"] == {"via": "ats"}

    assert main(["status", "show", "nobody", "--json"]) == 1
    assert "error" in _json(capsys)  # the error is JSON too

    assert main(["status", "log", "globex", "discard", "--date", "2026-09-10", "--json"]) == 0
    d = _json(capsys)
    assert d["written"] and "status: detected → closed" in d["changes"]

    assert main(["status", "--check", "--json"]) == 0
    assert _json(capsys) == {"notes": 2, "problems": []}

    assert main(["status", "events", "--json"]) == 0
    assert any(e["name"] == "submitted" for e in _json(capsys))  # type: ignore[attr-defined]


def test_cli_text(postings: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "TO DECIDE" in out and "acme" in out and "2 notes" in out
    assert main(["status", "--company", "glob"]) == 0
    out = capsys.readouterr().out
    assert "TO DECIDE" not in out and "1 of 2 notes" in out


def test_cli_rejects_badly_written_dates(postings: Path) -> None:
    with pytest.raises(SystemExit):
        main(["status", "--since", "2026-13-01"])
    with pytest.raises(SystemExit):
        main(["status", "--json", "--tsv"])  # mutually exclusive


def test_title_looks_only_at_the_title(tmp_path: Path) -> None:
    d = tmp_path / "postings"
    d.mkdir()
    for file, title, company in (
        ("a.md", "Data Engineer Junior", "acme"),
        ("b.md", "Backend Python", "junior-labs"),
        ("c.md", "Jr. Analyst", "globex"),
    ):
        (d / file).write_text(
            f'---\ntitle: {title}\ncompany: "[[{company}]]"\nstatus: detected\n---\n\n# x\n'
        )
    notes = trk.load(CAT, d)

    def f(**kw: object) -> list[str]:
        return [n.company for n in brd.NoteFilter(**kw).apply(notes, TODAY)]  # type: ignore[arg-type]

    assert f(search="junior") == ["acme", "junior-labs"]  # the company counts too
    assert f(titles=["junior"]) == ["acme"]
    assert f(titles=["junior", "jr"]) == ["acme", "globex"]
