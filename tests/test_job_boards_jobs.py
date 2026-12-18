from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from harvest import company_notes as cn
from harvest import job_boards as jb
from harvest import jobs
from harvest import tracking as trk
from harvest.config import Filter, load
from harvest.model import Company
from harvest.seen import Seen

CFG = load()
CAT = CFG.events
TODAY = date(2026, 9, 27)
NO_FILTER = replace(CFG, filter=Filter())
CO = CFG.company_events


def _rss(*postings: tuple[int, str]) -> str:
    return (
        "<rss><channel>"
        + "".join(
            f"<item><title>{t}</title><link>https://careers.letmino.ai/jobs/{i}-x</link>"
            "<description>desc</description></item>"
            for i, t in postings
        )
        + "</channel></rss>"
    )


class Web:
    """A fake Client: URL → text (or an exception). get_page returns the same URL."""

    def __init__(self, pages: dict[str, Any]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def _get(self, url: str) -> Any:
        self.requested.append(url)
        r = self.pages.get(url, httpx.ConnectError("no network in the test"))
        if isinstance(r, Exception):
            raise r
        return r

    def get_text(self, url: str, *, use_cache: bool = True) -> str:
        return str(self._get(url))

    def get_page(self, url: str) -> tuple[str, str]:
        return url, str(self._get(url))

    def get_json(self, url: str) -> Any:
        return self._get(url)


def _note(d: Path, name: str, fm: str = "", log: str = "", title: str = "") -> trk.Note:
    d.mkdir(exist_ok=True)
    p = d / f"2026-09-21-{name}.md"
    p.write_text(
        f'---\ntitle: Backend\ncompany: "[[{name}]]"\n{fm}detected: 2026-09-21\n'
        f"submitted: \nstatus: detected\noutcome: \n---\n\n# Backend — {title or name}"
        "\n" + (f"\n## Updates\n{log}" if log else "")
    )
    trk.rebuild(trk.read(p, CAT))
    return trk.read(p, CAT)


# --- boards -----------------------------------------------------------------------------------


def test_board_of_a_company_that_came_through_linkedin(tmp_path: Path) -> None:
    n = _note(
        tmp_path,
        "letmino-ai",
        'ats_url: "https://careers.letmino.ai/jobs/1-x?utm=L"\n',
        "- 2026-09-26 platform (name: teamtailor, source: page:x): "
        "https://assets-aws.teamtailor-cdn.com/a.js (25 times) on https://careers.letmino."
        "ai/jobs/1-x\n",
        title="Letmino AI",
    )
    web = Web({"https://careers.letmino.ai/jobs.rss": _rss((1, "SDE"), (2, "Head of BI"))})
    res = jb.build(web, [], [n], TODAY)  # type: ignore[arg-type]
    (t,) = res.boards
    assert (t.company, t.name, t.platform, t.listing, t.postings, t.channel) == (
        "letmino-ai",
        "Letmino AI",
        "teamtailor",
        "https://careers.letmino.ai/jobs.rss",
        2,
        "ats",
    )
    assert t.proof == "2 postings read from https://careers.letmino.ai/jobs.rss"
    assert t.origin.startswith("note:")


def test_own_page_with_its_literal_channel() -> None:
    html = (
        '<form><input type="file" name="cv"></form>'
        '<a href="mailto:info@acme.es">info</a><a href="mailto:RRHH@acme.es?subject=CV">cv</a>'
    )
    web = Web({"https://acme.es/empleo": html})
    (t,) = jb.build(
        web,
        [Company("Acme", careers_url="https://acme.es/empleo")],  # type: ignore[arg-type]
        [],
        TODAY,
    ).boards
    assert (t.platform, t.postings, t.channel, t.contact) == ("", -1, "form", "rrhh@acme.es")
    assert "form with attachment (cv)" in t.proof and "mailto:rrhh@acme.es" in t.proof
    web = Web({"https://l.es/": '<a href="mailto:correo@l.es,people@l.es">escríbenos</a>'})
    (t,) = jb.build(
        web,
        [Company("L", careers_url="https://l.es/")],
        [],  # type: ignore[arg-type]
        TODAY,
    ).boards
    assert t.contact == "people@l.es"  # a mailto: with two addresses: the HR one
    web = Web({"https://b.es/empleo": "<p>Envíanos tu CV</p>"})
    (t,) = jb.build(
        web,
        [Company("B", careers_url="https://b.es/empleo")],
        [],  # type: ignore[arg-type]
        TODAY,
    ).boards
    assert (t.channel, t.contact, t.proof) == ("", "", "")  # no visible way: nothing invented


def test_what_is_not_proven_stays_pending() -> None:
    empty = Web({"https://acme.teamtailor.com/jobs.rss": _rss()})
    res = jb.build(
        empty,
        [Company("Acme", ats="teamtailor", ats_slug="acme")],
        [],  # type: ignore[arg-type]
        TODAY,
    )
    assert res.boards == [] and "lists 0 postings" in res.pending[0]["reason"]
    request = httpx.Request("GET", "https://x.factorialhr.es/")
    forbidden = httpx.HTTPStatusError(
        "403", request=request, response=httpx.Response(403, request=request)
    )
    res = jb.build(
        Web({"https://x.factorial.es/": forbidden}),  # type: ignore[arg-type]
        [Company("X", ats="factorial", ats_slug="x")],
        [],
        TODAY,
    )
    reason = res.pending[0]["reason"]
    assert "HTTP 403" in reason and "dev-browser" in reason


def test_csv_round_trip(tmp_path: Path) -> None:
    t = jb.Board(
        "acme",
        "Acme",
        "",
        "https://acme.es/empleo",
        -1,
        "email",
        "rrhh@acme.es",
        "mailto:rrhh@acme.es on https://acme.es/empleo",
        "list:mapatic",
        "2026-09-27",
    )
    jb.write_csv([t], tmp_path / "t.csv")
    assert jb.read_csv(tmp_path / "t.csv") == [t]


# --- jobs -------------------------------------------------------------------------------------

BOARD = jb.Board(
    "letmino-ai",
    "Letmino AI",
    "teamtailor",
    "https://careers.letmino.ai/jobs.rss",
    2,
    "ats",
    "",
    "",
    "note:x",
    "2026-09-26",
)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Seen]:
    postings = tmp_path / "postings"
    monkeypatch.setattr("harvest.emit.POSTINGS", postings)
    monkeypatch.setattr("harvest.company_notes.COMPANIES", tmp_path / "companies")
    return postings, Seen(tmp_path / "seen.sqlite")


def test_new_posting_becomes_a_note_and_the_linkedin_one_is_not_duplicated(
    env: tuple[Path, Seen],
) -> None:
    postings, seen = env
    linkedin = _note(
        postings,
        "letmino-ai",
        'ats_url: "https://careers.letmino.ai/jobs/1-x?utm_source=LinkedIn"\n',
    )
    web = Web({BOARD.listing: _rss((1, "Software Development Engineer"), (2, "Head of BI"))})
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [linkedin], today=TODAY)  # type: ignore[arg-type]
    assert [d["title"] for d in res.new] == ["Head of BI"]
    assert res.linked == [
        {
            "board": "letmino-ai:teamtailor",
            "url": "https://careers.letmino.ai/jobs/1-x",
            "file": linkedin.path.name,
        }
    ]
    assert len(list(postings.glob("*.md"))) == 2  # the LinkedIn one and the new one, no duplicate
    assert trk.read(linkedin.path, CAT).lines == []  # linking does not write into the note
    new = next(p for p in postings.glob("*.md") if p != linkedin.path)
    assert 'company: "[[letmino-ai]]"' in new.read_text()
    # without ats_url, `harvest platforms` would never look at it
    assert 'ats_url: "https://careers.letmino.ai/jobs/2-x"' in new.read_text()
    again = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=TODAY)  # type: ignore[arg-type]
    assert (again.new, again.linked) == ([], [])  # seeing them again does nothing


def test_only_transitions_are_recorded(env: tuple[Path, Seen]) -> None:
    postings, seen = env
    web = Web({BOARD.listing: _rss((1, "SDE"), (2, "Head of BI"))})
    jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=TODAY)  # type: ignore[arg-type]
    note = next(p for p in postings.glob("*.md") if "head-of-bi" in p.name)
    jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=TODAY)  # type: ignore[arg-type]
    # the first read: the posting was already there, its `detected` says nothing of publication
    assert [ln.event for ln in trk.read(note, CAT).lines] == ["baseline"]

    web.pages[BOARD.listing] = _rss((1, "SDE"))
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=date(2026, 9, 28))  # type: ignore[arg-type]
    assert [d["file"] for d in res.unlisted] == [note.name]
    n = trk.read(note, CAT)
    assert (n.lines[-1].event, n.status) == ("unlisted", "detected")  # moves nothing
    jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=date(2026, 9, 29))  # type: ignore[arg-type]
    assert len(trk.read(note, CAT).lines) == 2  # still gone: nothing new

    web.pages[BOARD.listing] = _rss((1, "SDE"), (2, "Head of BI"))
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=date(2026, 9, 30))  # type: ignore[arg-type]
    assert [ln.event for ln in trk.read(note, CAT).lines] == [
        "baseline",
        "unlisted",
        "reposted",
    ]
    assert res.new == []  # the same posting comes back, not a new one

    web.pages[BOARD.listing] = _rss((1, "SDE"), (2, "Head of BI"), (3, "Data Engineer"))
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=date(2026, 10, 1))  # type: ignore[arg-type]
    new = postings / res.new[0]["file"]
    assert trk.read(new, CAT).lines == []  # shows up for the first time: no baseline


def test_the_one_the_filter_left_out_gets_a_baseline(env: tuple[Path, Seen]) -> None:
    postings, seen = env
    web = Web({BOARD.listing: _rss((1, "SDE"), (2, "Head of BI"))})
    only_sde = replace(CFG, filter=Filter(include=["sde"]))
    jobs.sweep(only_sde, web, seen, [BOARD], [], today=TODAY)  # type: ignore[arg-type]
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=date(2026, 9, 28))  # type: ignore[arg-type]
    (head,) = res.new
    (ln,) = trk.read(postings / head["file"], CAT).lines
    assert (ln.event, ln.detail.endswith("outside the filter")) == ("baseline", True)


def test_an_empty_listing_does_not_unlist_everything(env: tuple[Path, Seen]) -> None:
    postings, seen = env
    web = Web({BOARD.listing: _rss((1, "SDE"))})
    jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=TODAY)  # type: ignore[arg-type]
    web.pages[BOARD.listing] = _rss()
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], today=TODAY)  # type: ignore[arg-type]
    assert res.unlisted == [] and "comes out empty" in res.notices[0]


def test_the_posting_page_gives_description_and_form(env: tuple[Path, Seen]) -> None:
    postings, seen = env
    t = jb.Board(
        "it-partner",
        "IT Partner",
        "viterbit",
        "https://itp.viterbit.site/",
        1,
        "ats",
        "",
        "",
        "note:x",
        "2026-09-26",
    )
    web = Web(
        {
            t.listing: '<div><a class="vb-job-title" href="/python-o2Pf/">Python</a></div>',
            "https://itp.viterbit.site/python-o2Pf/": (
                "<nav>menú</nav><h1>Python</h1><p>FastAPI y GCP</p>"
                '<a href="/python-o2Pf/apply/">Inscribirme</a>'
            ),
        }
    )
    res = jobs.sweep(NO_FILTER, web, seen, [t], [], today=TODAY)  # type: ignore[arg-type]
    assert res.new[0]["form"] == "https://itp.viterbit.site/python-o2Pf/apply/"
    txt = next(postings.glob("*.md")).read_text()
    assert 'form: "https://itp.viterbit.site/python-o2Pf/apply/"' in txt
    assert "FastAPI y GCP" in txt and "menú" not in txt


def test_dry_run_writes_nothing(env: tuple[Path, Seen]) -> None:
    postings, seen = env
    web = Web({BOARD.listing: _rss((1, "SDE"))})
    res = jobs.sweep(NO_FILTER, web, seen, [BOARD], [], apply=False, today=TODAY)  # type: ignore[arg-type]
    assert [d["title"] for d in res.new] == ["SDE"] and not postings.exists()
    assert seen.presence(BOARD.key) == {}


def test_own_page_warns_when_it_changes(env: tuple[Path, Seen]) -> None:
    postings, seen = env
    t = jb.Board(
        "acme",
        "Acme",
        "",
        "https://acme.es/empleo",
        -1,
        "email",
        "rrhh@acme.es",
        "",
        "list:mapatic",
        "2026-09-26",
    )
    web = Web({t.listing: "<p>No hay vacantes</p>"})
    assert jobs.sweep(NO_FILTER, web, seen, [t], []).first_seen_pages == 1  # type: ignore[arg-type]
    web.pages[t.listing] = "<p>Buscamos backend Python</p>"
    changed = jobs.sweep(NO_FILTER, web, seen, [t], []).changed_pages  # type: ignore[arg-type]
    assert changed == [
        {
            "company": "acme",
            "url": t.listing,
            "channel": "email",
            "contact": "rrhh@acme.es",
            "file": "acme.md",
        }
    ]
    e = cn.read(postings.parent / "companies" / "acme.md", CO)  # it stays in the company
    assert [(ln.event, ln.detail) for ln in e.lines] == [
        ("board-changed", "the visible text of https://acme.es/empleo changed")
    ]


# --- boards in the company note ---------------------------------------------------------------

GRADIANT = jb.Board(
    "gradiant",
    "Gradiant",
    "factorial",
    "https://g.factorial.es/",
    12,
    "ats",
    "",
    "12 postings read from https://g.factorial.es/",
    "list:manual",
    "2026-09-26",
)


def test_only_what_is_new_or_changed_is_recorded(env: tuple[Path, Seen]) -> None:
    g = jb.save(CFG, jb.Result(boards=[GRADIANT]), [])
    assert g.recorded == ["gradiant:factorial"] and g.boards == [GRADIANT]
    e = cn.get(CO, "gradiant")
    (ln,) = e.lines
    assert ln.render() == (
        "2026-09-26 board (platform: factorial, listing: "
        "https://g.factorial.es/, channel: ats): 12 postings read from "
        "https://g.factorial.es/"
    )
    assert e.fm["name"] == "Gradiant"
    other_day = replace(GRADIANT, postings=9, checked="2026-09-28")
    g = jb.save(CFG, jb.Result(boards=[other_day]), [GRADIANT])
    assert g.recorded == [] and len(cn.get(CO, "gradiant").lines) == 1  # the same: nothing
    assert g.boards[0].postings == 9 and g.boards[0].checked == "2026-09-28"  # cache
    moved = replace(other_day, listing="https://g.factorialhr.es/")
    assert jb.save(CFG, jb.Result(boards=[moved]), []).recorded == ["gradiant:factorial"]


def test_a_one_off_failure_does_not_drop_a_proven_board(env: tuple[Path, Seen]) -> None:
    jb.save(CFG, jb.Result(boards=[GRADIANT]), [])
    pending = {
        "company": "gradiant",
        "platform": "factorial",
        "origin": "list:manual",
        "reason": "HTTP 404",
    }
    g = jb.save(CFG, jb.Result(pending=[pending]), [])
    assert g.boards == [replace(GRADIANT, postings=-1, origin="company:gradiant")]
    assert g.not_rechecked == g.boards and g.missing == []


def test_what_is_missing_is_warned_and_a_person_records_the_removal(
    env: tuple[Path, Seen],
) -> None:
    jb.save(CFG, jb.Result(boards=[GRADIANT]), [])
    page = jb.Board(
        "gradiant",
        "Gradiant",
        "",
        "https://gradiant.org/empleo",
        -1,
        "",
        "",
        "",
        "list:manual",
        "2026-09-28",
    )
    g = jb.save(CFG, jb.Result(boards=[page]), [])
    assert [t.key for t in g.missing] == ["gradiant:factorial"]  # still in force
    assert {t.key for t in g.boards} == {"gradiant:factorial", "gradiant:page"}
    e = cn.get(CO, "gradiant")
    cn.record(
        e,
        CFG.company_event("board-removed"),
        CO,
        fields={"platform": "factorial"},
        when=date(2026, 9, 28),
    )
    g = jb.save(CFG, jb.Result(boards=[page]), g.boards)
    assert [t.key for t in g.boards] == ["gradiant:page"]  # and the cache does not revive it


def test_the_old_csv_is_adopted_with_its_date_and_proof(env: tuple[Path, Seen]) -> None:
    odd = replace(GRADIANT, company="raro", name="Raro", listing="https://r.es/a,b(c)")
    g = jb.save(CFG, jb.Result(), [GRADIANT, odd])
    assert g.adopted == ["gradiant:factorial", "raro:factorial"]
    assert [t.checked for t in g.boards] == ["2026-09-26", "2026-09-26"]
    (ln,) = cn.get(CO, "raro").lines
    assert ln.fields["listing"] == "https://r.es/a%2Cb(c%29"  # the line still reads back
    assert cn.get(CO, "raro").problems(CO) == []
    assert jb.save(CFG, jb.Result(), g.boards).adopted == []


def test_what_cannot_be_recorded_is_reported_and_the_pass_goes_on(
    env: tuple[Path, Seen],
) -> None:
    bad = replace(GRADIANT, company="landra", contact="a@l.es,b@l.es", channel="email")
    g = jb.save(CFG, jb.Result(boards=[GRADIANT]), [bad])
    assert g.recorded == ["gradiant:factorial"] and g.errors[0]["board"] == "landra:factorial"
    assert [t.key for t in g.boards] == ["gradiant:factorial"]


def test_two_boards_on_the_same_day_are_numbered(env: tuple[Path, Seen]) -> None:
    page = replace(GRADIANT, platform="", listing="https://gradiant.org/empleo", postings=-1)
    g = jb.save(CFG, jb.Result(boards=[GRADIANT, page]), [])
    assert len(g.recorded) == 2 and g.errors == []
    e = cn.get(CO, "gradiant")
    assert [ln.ref for ln in e.lines] == ["2026-09-26 board", "2026-09-26 board#2"]
    assert e.problems(CO) == []
    assert jb.save(CFG, jb.Result(boards=[GRADIANT, page]), []).recorded == []


def test_dry_run_writes_no_notes(env: tuple[Path, Seen]) -> None:
    postings, _ = env
    g = jb.save(CFG, jb.Result(boards=[GRADIANT]), [], apply=False)
    assert g.recorded == ["gradiant:factorial"] and g.boards == [GRADIANT]
    assert not (postings.parent / "companies").exists()
