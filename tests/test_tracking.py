from datetime import date
from pathlib import Path

import pytest

from harvest import tracking as trk
from harvest.cli import main
from harvest.config import load
from harvest.emit import write
from harvest.model import Company, Posting

CAT = load().events  # the real config.toml catalog: the tests validate it too
AFTER = date(2027, 1, 1)  # "today" for the tests: their dates are not in the future


def _note(tmp_path: Path, log: str = "", **fm_extra: str) -> trk.Note:
    d = tmp_path / "postings"
    d.mkdir(exist_ok=True)
    p = d / f"2026-09-01-acme-{len(list(d.glob('*.md')))}.md"
    fm = {
        "title": "Backend",
        "company": '"[[acme]]"',
        "detected": "2026-09-01",
        "submitted": "",
        "status": "detected",
        "outcome": "",
        **fm_extra,
    }
    p.write_text(
        "---\n"
        + "".join(f"{k}: {v}\n" for k, v in fm.items())
        + "---\n\n# Backend — Acme\n\n## First impression\n"
        + (f"\n## Updates\n{log}" if log else "")
    )
    return trk.read(p, CAT)


def _log(n: trk.Note, event: str, day: str, **fields: str) -> trk.Note:
    trk.record(n, CAT[event], CAT, fields=fields, when=date.fromisoformat(day))
    return trk.read(n.path, CAT)


def test_catalog_is_consistent_with_the_vocabulary() -> None:
    for ev in CAT.values():
        assert ev.status in ("", *trk.STATUSES), ev.name
        assert ev.outcome in ("", *trk.OUTCOMES), ev.name
        assert (ev.outcome != "") == (ev.status == "closed"), ev.name


def test_emit_writes_a_note_that_projects_the_same(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("harvest.emit.POSTINGS", tmp_path / "postings")
    n = trk.read(
        write(Posting(Company("Acme S.L."), "Backend", "https://x/1"), date(2026, 9, 1)), CAT
    )
    assert (n.status, n.outcome, n.submitted) == ("detected", "", "")
    assert n.problems(CAT, AFTER) == []  # freshly emitted, it already matches its empty log


def test_the_event_decides_the_transition(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "submitted", "2026-09-10", via="ats")
    txt = n.path.read_text()
    assert "status: applied" in txt  # the catalog says so, not the caller
    assert "submitted: 2026-09-10" in txt  # derived: the first event that implies having sent
    assert "- 2026-09-10 submitted (via: ats)\n" in txt
    assert n.problems(CAT, AFTER) == []


def test_ack_does_not_move_the_note(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "ack", "2026-09-06")
    assert (n.status, n.submitted, n.last) == ("applied", "2026-09-05", "2026-09-06")


def test_closing_keeps_the_submission_date(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "rejected", "2026-09-30")
    assert (n.submitted, n.status, n.outcome) == ("2026-09-05", "closed", "rejected")


def test_discarding_without_applying_invents_no_submission(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "discard", "2026-09-10")
    assert (n.submitted, n.status, n.outcome) == ("", "closed", "discarded")
    assert n.problems(CAT, AFTER) == []


def test_closed_is_not_a_lock(tmp_path: Path) -> None:
    """They take it back: nothing is corrected, the new fact is recorded and the last that
    moves rules."""
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "rejected", "2026-09-30")
    n = _log(n, "contact", "2026-10-02")
    assert (n.status, n.outcome) == ("active", "")
    assert "- 2026-09-30 rejected\n" in n.path.read_text()  # the rejection stays in the history


def test_void_leaves_the_trace_but_does_not_count(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "rejected", "2026-09-30")
    trk.record(
        n,
        CAT["void"],
        CAT,
        fields={"voids": "2026-09-30 rejected"},
        detail="it was another posting",
        when=date(2026, 10, 2),
    )
    n2 = trk.read(n.path, CAT)
    assert (n2.status, n2.outcome) == ("applied", "")  # back to what it was before
    txt = n2.path.read_text()
    assert "- 2026-09-30 rejected\n" in txt  # the mistake is not deleted: it is measured
    assert "- 2026-10-02 void (voids: 2026-09-30 rejected): it was another posting\n" in txt
    assert n2.problems(CAT, AFTER) == []


def test_void_has_to_point_at_something_real(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "submitted", "2026-09-05")
    with pytest.raises(ValueError, match="needs --field voids"):
        trk.record(n, CAT["void"], CAT)
    with pytest.raises(ValueError, match="is not in the log"):
        trk.record(n, CAT["void"], CAT, fields={"voids": "2026-01-01 rejected"})
    # two voids on the same day share a ref: pointing at them is ambiguous, and it is rejected
    ambiguous = _note(
        tmp_path,
        log="- 2026-09-05 submitted\n- 2026-09-05 ack\n"
        "- 2026-09-06 void (voids: 2026-09-05 submitted)\n"
        "- 2026-09-06 void (voids: 2026-09-05 ack)\n",
    )
    with pytest.raises(ValueError, match="appears 2 times"):
        trk.record(
            ambiguous,
            CAT["void"],
            CAT,
            fields={"voids": "2026-09-06 void"},
            when=date(2026, 9, 7),
        )


def test_an_attribute_without_value_is_recorded_and_searchable(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "interview", "2026-10-01", when="")
    assert "- 2026-10-01 interview (when: ?)\n" in n.path.read_text()
    assert n.lines[-1].fields == {"when": ""}  # round trip: ? turns back into empty
    assert n.appointment == "interview: ?"


def test_appointment_is_the_last_event_that_brings_one(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "interview", "2026-10-01", when="")
    n = _log(n, "interview", "2026-10-02", when="2026-10-08")
    n = _log(n, "ack", "2026-10-03")
    assert n.appointment == "interview: 2026-10-08"


def test_invalid_attributes(tmp_path: Path) -> None:
    n = _note(tmp_path)
    with pytest.raises(ValueError, match="does not accept salary; it accepts: via"):
        trk.record(n, CAT["submitted"], CAT, fields={"salary": "40k"})
    with pytest.raises(ValueError, match="it accepts: none"):
        trk.record(n, CAT["ack"], CAT, fields={"when": "x"})
    with pytest.raises(ValueError, match="that goes in the detail"):
        trk.record(n, CAT["offer"], CAT, fields={"salary": "40.000, 14 pagas"})


def test_frontmatter_edited_by_hand_is_detected_and_rebuilt(tmp_path: Path) -> None:
    n = _note(tmp_path, log="- 2026-09-05 submitted\n", status="closed", outcome="rejected")
    probs = n.problems(CAT, AFTER)
    assert any("status" in p and "rebuild" in p for p in probs)
    assert any("outcome" in p for p in probs) and any("submitted" in p for p in probs)
    assert trk.rebuild(n) and trk.read(n.path, CAT).problems(CAT, AFTER) == []
    assert trk.rebuild(trk.read(n.path, CAT)) == []  # idempotent


def test_problems_sees_the_broken_log(tmp_path: Path) -> None:
    n = _note(tmp_path, log="- 2026-09-05 signing\n- 2026-09-06 void (voids: 2026-01-01 x)\n")
    probs = n.problems(CAT, AFTER)
    assert any("not in the catalog" in p for p in probs)
    assert any("which does not exist" in p for p in probs)


def test_closing_without_submission_is_flagged(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "rejected", "2026-09-30")
    assert any("with no submission recorded" in p for p in n.problems(CAT, AFTER))


def test_dry_run_does_not_write(tmp_path: Path) -> None:
    n = _note(tmp_path)
    changes = trk.record(n, CAT["submitted"], CAT, apply=False)
    assert len(changes) == 3  # the line, status and submitted
    txt = n.path.read_text()
    assert "status: detected" in txt and "## Updates" not in txt


def test_find_requires_exactly_one(tmp_path: Path) -> None:
    d = tmp_path / "postings"
    _note(tmp_path), _note(tmp_path)
    with pytest.raises(LookupError, match="matches 2 notes"):
        trk.find(CAT, "acme", d)
    with pytest.raises(LookupError, match="no note"):
        trk.find(CAT, "zzz", d)
    assert trk.find(CAT, "acme-0", d).path.name.endswith("acme-0.md")


def test_log_is_idempotent(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "submitted", "2026-09-05", via="ats")
    assert (
        trk.record(n, CAT["submitted"], CAT, fields={"via": "ats"}, when=date(2026, 9, 5)) == []
    )  # already there: neither line nor changes
    n2 = trk.read(n.path, CAT)
    assert len(n2.lines) == 1 and n2.submitted == "2026-09-05"
    # the same fact twice on the same day can be forced
    trk.record(n2, CAT["contact"], CAT, when=date(2026, 9, 6))
    trk.record(
        trk.read(n.path, CAT),
        CAT["contact"],
        CAT,
        when=date(2026, 9, 6),
        detail="second call",
        repeat=2,
    )
    assert len(trk.read(n.path, CAT).lines) == 3


def test_voiding_a_void_undoes_it(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "rejected", "2026-09-30")
    trk.record(n, CAT["void"], CAT, fields={"voids": "2026-09-30 rejected"}, when=date(2026, 10, 1))
    assert trk.read(n.path, CAT).status == "applied"
    trk.record(
        trk.read(n.path, CAT),
        CAT["void"],
        CAT,
        fields={"voids": "2026-10-01 void"},
        detail="the rejection was right",
        when=date(2026, 10, 2),
    )
    n2 = trk.read(n.path, CAT)
    assert (n2.status, n2.outcome) == ("closed", "rejected")  # double negation: it counts again
    assert len(n2.lines) == 4  # and the four lines are still there
    assert n2.problems(CAT, AFTER) == []


def test_voids_chained_at_any_depth(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "rejected", "2026-09-30")
    refs = ["2026-09-30 rejected", "2026-10-01 void", "2026-10-02 void"]
    for i, ref in enumerate(refs):
        trk.record(
            trk.read(n.path, CAT),
            CAT["void"],
            CAT,
            fields={"voids": ref},
            when=date(2026, 10, i + 1),
        )
    assert trk.read(n.path, CAT).status == "applied"  # voided, undone, redone


def test_repeat_is_positional_and_still_idempotent(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "contact", "2026-09-06")
    # the same day, another different fact: not without a number, because the ref would clash
    with pytest.raises(ValueError, match='number it: "contact#2"'):
        trk.record(n, CAT["contact"], CAT, detail="second call", when=date(2026, 9, 6))
    with pytest.raises(ValueError, match='the next one is "contact#2", not "contact#3"'):
        trk.record(n, CAT["contact"], CAT, when=date(2026, 9, 6), repeat=3)
    for _ in range(2):  # the same command twice: a single line
        trk.record(
            trk.read(n.path, CAT),
            CAT["contact"],
            CAT,
            detail="second call",
            when=date(2026, 9, 6),
            repeat=2,
        )
    n2 = trk.read(n.path, CAT)
    assert [ln.ref for ln in n2.lines][1:] == ["2026-09-06 contact", "2026-09-06 contact#2"]
    assert n2.problems(CAT, AFTER) == []


def test_a_numbered_repetition_can_be_voided(tmp_path: Path) -> None:
    """The reason for numbering: if both lines were identical, this would be ambiguous."""
    n = _log(_note(tmp_path), "submitted", "2026-09-06")
    trk.record(n, CAT["submitted"], CAT, detail="twice", when=date(2026, 9, 6), repeat=2)
    trk.record(
        trk.read(n.path, CAT),
        CAT["void"],
        CAT,
        fields={"voids": "2026-09-06 submitted#2"},
        when=date(2026, 9, 7),
    )
    n2 = trk.read(n.path, CAT)
    assert [ln.ref for ln in trk.in_force(n2.lines)] == ["2026-09-06 submitted"]
    assert n2.problems(CAT, AFTER) == []


def test_doctor_sees_a_line_that_cannot_be_understood(tmp_path: Path) -> None:
    """The dangerous part: a badly written line is not projected, so it would silently vanish."""
    n = _note(tmp_path, log="- 2026-09-05 submitted\n- pending: call the recruiter\n")
    assert len(n.lines) == 1
    assert any(
        "cannot be understood" in p and "call the recruiter" in p for p in n.problems(CAT, AFTER)
    )


def test_doctor_sees_future_dates_and_repeated_refs(tmp_path: Path) -> None:
    n = _note(tmp_path, log="- 2027-09-05 submitted\n- 2026-09-06 ack\n- 2026-09-06 ack\n")
    probs = n.problems(CAT, date(2026, 12, 31))
    assert any("dated in the future" in p for p in probs)
    assert any("repeated without a number" in p for p in probs)


def test_doctor_sees_an_attribute_the_event_does_not_accept(tmp_path: Path) -> None:
    n = _note(tmp_path, log="- 2026-09-05 ack (when: 2026-09-09)\n")
    assert any("attribute the event does not accept: when" in p for p in n.problems(CAT, AFTER))


def test_cli_writes_the_repetition_with_the_event(tmp_path: Path, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    """ "contact#2" is typed the same way it reads in the log and is referenced when voiding."""
    n = _note(tmp_path, log="- 2026-09-06 submitted\n- 2026-09-06 contact: first\n")
    monkeypatch.setattr("harvest.tracking.POSTINGS", n.path.parent)
    assert (
        main(["status", "log", "acme", "contact#2", "--detail", "second", "--date", "2026-09-06"])
        == 0
    )
    assert "- 2026-09-06 contact#2: second\n" in n.path.read_text()
    assert main(["status", "log", "acme", "contact#x"]) == 1
    assert "is not a repetition number" in capsys.readouterr().out


# --- source: where each fact comes from ----------------------------------------------------

SOURCES = load().sources
MSGID = "64481548.13174360.1790366279605@lva2-app63346.prod.linkedin.com"


def test_no_event_declares_source_as_its_own_attribute() -> None:
    assert all(trk.SOURCE not in ev.fields for ev in CAT.values())
    assert {"email", "capture"} <= set(SOURCES)


def test_source_of_cleans_what_is_usually_copied() -> None:
    pasted = (f"email:{MSGID}", f"email:<{MSGID}>", f"email:id:{MSGID}", f" email:{MSGID} ")
    for p in pasted:
        assert trk.source_of(p, SOURCES) == f"email:{MSGID}"
    with pytest.raises(ValueError, match='unknown type "mail"'):
        trk.source_of(f"mail:{MSGID}", SOURCES)  # the vocabulary is closed
    with pytest.raises(ValueError, match="type:identifier"):
        trk.source_of(MSGID, SOURCES)
    with pytest.raises(ValueError, match="invalid"):
        trk.source_of("email:a,b", SOURCES)


def test_the_source_is_valid_on_any_event_and_goes_last(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "submitted", "2026-09-05")
    trk.record(
        n,
        CAT["interview"],
        CAT,
        fields={"when": "2026-10-08"},
        source=f"email:{MSGID}",
        when=date(2026, 9, 20),
    )
    trk.record(
        trk.read(n.path, CAT),
        CAT["ack"],
        CAT,
        source="capture:2026-09-21T10-00-00",
        when=date(2026, 9, 21),
    )  # ack declares no attributes: the source is valid all the same
    txt = n.path.read_text()
    assert f"- 2026-09-20 interview (when: 2026-10-08, source: email:{MSGID})\n" in txt
    assert "- 2026-09-21 ack (source: capture:2026-09-21T10-00-00)\n" in txt
    n2 = trk.read(n.path, CAT)
    assert n2.lines[1].source == f"email:{MSGID}"
    assert n2.appointment == "interview: 2026-10-08"  # the source is not taken for a pending date
    assert n2.problems(CAT, AFTER, sources=SOURCES) == []


def test_recording_again_with_a_source_does_not_duplicate(tmp_path: Path) -> None:
    n = _log(_note(tmp_path), "submitted", "2026-09-05")
    assert (
        trk.record(n, CAT["submitted"], CAT, source=f"email:{MSGID}", when=date(2026, 9, 5)) == []
    )  # same fact, now with a source
    assert len(trk.read(n.path, CAT).lines) == 1


def test_doctor_sees_a_source_of_unknown_type(tmp_path: Path) -> None:
    n = _note(tmp_path, log="- 2026-09-05 submitted (source: fax:123)\n")
    assert any('unknown type "fax"' in p for p in n.problems(CAT, AFTER, sources=SOURCES))
    # without a sources catalog, the type is not judged
    assert not any("unknown type" in p for p in n.problems(CAT, AFTER))


def test_link_sets_the_source_without_touching_the_fact(tmp_path: Path) -> None:
    n = _log(_log(_note(tmp_path), "submitted", "2026-09-05"), "rejected", "2026-09-30")
    trk.record(n, CAT["void"], CAT, fields={"voids": "2026-09-30 rejected"}, when=date(2026, 10, 1))
    before = trk.read(n.path, CAT)
    change = trk.link(before, "2026-09-30 rejected", f"email:{MSGID}")
    assert change == [f"2026-09-30 rejected: source (none) → email:{MSGID}"]
    after = trk.read(n.path, CAT)
    assert f"- 2026-09-30 rejected (source: email:{MSGID})\n" in n.path.read_text()
    # the reference does not change: the void still points at it and the projection is the same
    assert after.projection == before.projection
    assert [ln.ref for ln in after.lines] == [ln.ref for ln in before.lines]
    assert after.problems(CAT, AFTER, sources=SOURCES) == []
    assert trk.link(after, "2026-09-30 rejected", f"email:{MSGID}") == []  # idempotent


def test_link_does_not_overwrite_another_source_unasked(tmp_path: Path) -> None:
    n = _note(tmp_path, log=f"- 2026-09-05 submitted (source: email:{MSGID})\n")
    with pytest.raises(ValueError, match="--replace"):
        trk.link(n, "2026-09-05 submitted", "email:other@x")
    trk.link(n, "2026-09-05 submitted", "email:other@x", replace=True)
    assert trk.read(n.path, CAT).lines[0].source == "email:other@x"
    with pytest.raises(ValueError, match="is not in the log"):
        trk.link(n, "2026-09-06 submitted", "email:other@x")


def test_link_respects_attributes_and_repetitions(tmp_path: Path) -> None:
    n = _note(
        tmp_path,
        log="- 2026-09-06 contact: first\n"
        "- 2026-09-06 contact#2 (source: capture:x): second\n"
        "- 2026-09-08 interview (when: ?): time to be set\n",
    )
    trk.link(n, "2026-09-08 interview", f"email:{MSGID}")
    trk.link(trk.read(n.path, CAT), "2026-09-06 contact", "email:a@b")
    txt = n.path.read_text()
    assert f"- 2026-09-08 interview (when: ?, source: email:{MSGID}): time to be set\n" in txt
    assert "- 2026-09-06 contact (source: email:a@b): first\n" in txt
    assert "- 2026-09-06 contact#2 (source: capture:x): second\n" in txt  # untouched


def test_cli_source_and_link(tmp_path: Path, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    n = _note(tmp_path)
    monkeypatch.setattr("harvest.tracking.POSTINGS", n.path.parent)
    assert main(["status", "log", "acme", "submitted", "--date", "2026-09-05"]) == 0
    # again, now with the email: it does not duplicate, and says how to link it
    capsys.readouterr()
    assert (
        main(
            [
                "status",
                "log",
                "acme",
                "submitted",
                "--date",
                "2026-09-05",
                "--source",
                f"email:<{MSGID}>",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "already recorded" in out and "harvest status link acme '2026-09-05 submitted'" in out
    assert main(["status", "link", "acme", "2026-09-05 submitted", f"email:id:{MSGID}"]) == 0
    assert f"- 2026-09-05 submitted (source: email:{MSGID})\n" in n.path.read_text()
    assert main(["status", "log", "acme", "ack", "--source", "mail:x"]) == 1  # unknown type
    assert main(["status", "--check"]) == 0
