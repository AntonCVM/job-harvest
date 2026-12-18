import os
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from harvest import board as brd
from harvest import platforms as plat
from harvest import tracking as trk
from harvest.cli import main
from harvest.config import Captures, load

CFG = load()
CAT = CFG.events
TODAY = date(2026, 9, 26)

# Real snippets of application pages (2026-09-26): the ATS under the company's domain.
TEAMTAILOR = '<img src="https://images.teamtailor-cdn.com/images/s3/teamtailor-production/x.png">'
BIZNEO = '<script src="https://assets.bizneo.com/vite/assets/custom-companies-Bt9-vqwk.js">'


def test_every_signature_is_in_the_catalog_vocabulary() -> None:
    assert {n for n, _ in plat.SIGNATURES} <= set(CAT[plat.EVENT].values[plat.ATTRIBUTE])


def test_identifies_by_loaded_resources_not_by_the_company_domain() -> None:
    assert set(plat.identify("https://careers.letmino.ai/jobs/1", TEAMTAILOR)) == {"teamtailor"}
    assert set(plat.identify("https://unete-al-equipo.redegal.com/x", BIZNEO)) == {"bizneo"}
    # the final URL counts: if the application is served from the ATS itself, that is the proof
    assert set(plat.identify("https://it-partner-espana.viterbit.site/x", "<p>hola</p>")) == {
        "viterbit"
    }


def test_a_mention_in_the_text_proves_nothing() -> None:
    html = "<p>Usamos Workday y greenhouse.io para contratar; escribe a jobs@lever.co</p>"
    assert plat.identify("https://acme.com/empleo", html) == {}


def test_two_platforms_both_show() -> None:
    assert set(plat.identify("https://acme.com", TEAMTAILOR + BIZNEO)) == {
        "teamtailor",
        "bizneo",
    }


def _note(d: Path, name: str, ats_url: str = "", log: str = "") -> trk.Note:
    d.mkdir(exist_ok=True)
    p = d / f"2026-09-21-{name}.md"
    p.write_text(
        f'---\ntitle: Backend\ncompany: "[[{name}]]"\nats_url: "{ats_url}"\n'
        "detected: 2026-09-21\nsubmitted: \nstatus: detected\noutcome: \n---\n\n# B\n"
        + (f"\n## Updates\n{log}" if log else "")
    )
    trk.rebuild(trk.read(p, CAT))
    return trk.read(p, CAT)


class _Client:
    """A fake Client: each URL returns (final URL, HTML), or raises if the HTML is an exception."""

    def __init__(self, pages: dict[str, tuple[str, str] | Exception]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def get_page(self, url: str) -> tuple[str, str]:
        self.requested.append(url)
        r = self.pages[url]
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "evidence"
    monkeypatch.setattr("harvest.config.EVIDENCE", d)
    return d


def test_sweep_records_what_is_proven_and_leaves_the_doubtful_pending(
    tmp_path: Path, evidence: Path
) -> None:
    postings = tmp_path / "postings"
    notes = [
        _note(postings, "letmino", "https://careers.letmino.ai/jobs/1?utm_source=LinkedIn"),
        _note(postings, "dudosa", "https://dudosa.com/x"),
        _note(postings, "caida", "https://caida.com/x"),
        _note(postings, "easy"),
    ]
    cl = _Client(
        {
            "https://careers.letmino.ai/jobs/1?utm_source=LinkedIn": (
                "https://careers.letmino.ai/jobs/1?utm_source=LinkedIn",
                TEAMTAILOR,
            ),
            "https://dudosa.com/x": ("https://dudosa.com/x", TEAMTAILOR + BIZNEO),
            "https://caida.com/x": httpx.ConnectError("no"),
        }
    )
    res = plat.sweep(CFG, notes, cl, today=TODAY)  # type: ignore[arg-type]
    assert [d["platform"] for d in res.identified] == ["teamtailor"]
    assert {d["file"][11:-3]: d["reason"][:21] for d in res.pending} == {
        "dudosa": "resources from severa",
        "caida": "could not download it",
    }
    assert res.no_ats_url == 1

    letmino = trk.read(notes[0].path, CAT)
    ln = letmino.lines[-1]
    assert (ln.event, ln.fields["name"]) == ("platform", "teamtailor")
    assert ln.source == "page:2026-09-26_letmino"
    assert "teamtailor-cdn.com" in ln.detail and "utm_source" not in ln.detail  # the quote
    assert (evidence / "2026-09-26_letmino.html").exists()
    other = _note(tmp_path / "others", "letmino")  # same title, another day: not overwritten
    assert plat.evidence_id(other, TODAY) == "2026-09-26_letmino_2"
    assert letmino.problems(CAT, date(2027, 1, 1), sources=CFG.sources) == []
    assert plat.platform(letmino) == "teamtailor"
    assert trk.read(notes[1].path, CAT).lines == []  # the doubtful one is not written

    again = plat.sweep(
        CFG,
        [trk.read(n.path, CAT) for n in notes[:1]],
        cl,  # type: ignore[arg-type]
        today=TODAY,
    )
    assert (again.already_checked, len(cl.requested)) == (1, 3)  # not even downloaded again


def test_a_voided_platform_is_not_deduced_again(tmp_path: Path, evidence: Path) -> None:
    n = _note(
        tmp_path / "postings",
        "acme",
        "https://acme.com/x",
        "- 2026-09-22 platform (name: bizneo, source: page:x): quote\n"
        "- 2026-09-23 void (voids: 2026-09-22 platform): it was a logo\n",
    )
    assert plat.platform(n) == ""
    res = plat.sweep(CFG, [n], _Client({}), today=TODAY)  # type: ignore[arg-type]
    assert res.already_checked == 1


def test_dry_run_neither_writes_nor_saves(tmp_path: Path, evidence: Path) -> None:
    n = _note(tmp_path / "postings", "redegal", "https://r.com/x")
    before = n.path.read_text()
    res = plat.sweep(
        CFG,
        [n],
        _Client({"https://r.com/x": ("https://r.com/x", BIZNEO)}),  # type: ignore[arg-type]
        apply=False,
        today=TODAY,
    )
    assert [d["platform"] for d in res.identified] == ["bizneo"]
    assert n.path.read_text() == before and not evidence.exists()


def test_prune_evidence(tmp_path: Path) -> None:
    now = datetime(2026, 10, 1, tzinfo=UTC)
    for i, days in enumerate((1, 40, 50, 60)):
        p = tmp_path / f"e{i}.html"
        p.write_text("x")
        t = now.timestamp() - days * 86400
        os.utime(p, (t, t))
    old = plat.prune(Captures(keep=2, max_age_days=30), tmp_path, now)
    assert sorted(p.name for p in old) == ["e2.html", "e3.html"]  # the 2 newest stay
    assert sorted(p.name for p in tmp_path.iterdir()) == ["e0.html", "e1.html"]


# --- closed vocabulary and quoting what expires ------------------------------------------------


def test_closed_values_when_writing_and_when_auditing(tmp_path: Path) -> None:
    n = _note(tmp_path / "postings", "acme")
    with pytest.raises(ValueError, match='via "telegrama" is not in its vocabulary'):
        trk.record(n, CAT["submitted"], CAT, fields={"via": "telegrama"})
    trk.record(n, CAT["submitted"], CAT, fields={"via": ""}, when=TODAY)  # "?" still counts
    written = _note(tmp_path / "postings", "globex", log="- 2026-09-22 submitted (via: paloma)\n")
    assert any(
        'via "paloma" outside its vocabulary' in p for p in written.problems(CAT, date(2027, 1, 1))
    )


def test_data_from_an_expiring_source_must_quote_the_evidence(tmp_path: Path) -> None:
    bare = _note(
        tmp_path / "postings",
        "a",
        log="- 2026-09-22 platform (name: bizneo, source: page:x)\n",
    )
    assert any("without quoting the evidence" in p for p in bare.problems(CAT, date(2027, 1, 1)))
    quoted = _note(
        tmp_path / "postings",
        "b",
        log="- 2026-09-22 platform (name: bizneo, source: page:x): assets.bizneo\n",
    )
    assert quoted.problems(CAT, date(2027, 1, 1)) == []
    # an email does not expire here, and an event with no data (description) extracts nothing
    ok = _note(
        tmp_path / "postings",
        "c",
        log="- 2026-09-22 submitted (via: ats, source: email:x)\n"
        "- 2026-09-23 description (source: capture:y)\n",
    )
    assert ok.problems(CAT, date(2027, 1, 1)) == []


def test_the_card_tells_available_from_expired_sources(tmp_path: Path, evidence: Path) -> None:
    monkey = pytest.MonkeyPatch()
    monkey.setitem(trk._SOURCE_FILE, "page", evidence)
    try:
        evidence.mkdir()
        (evidence / "alive.html").write_text("x")
        n = _note(
            tmp_path / "postings",
            "a",
            log=(
                "- 2026-09-22 platform (name: bizneo, source: page:alive): quote\n"
                "- 2026-09-23 submitted (via: ats, source: email:x)\n"
                "- 2026-09-24 contact (source: page:deleted)\n"
            ),
        )
        f = brd.card(n, CAT, TODAY, [])
        assert [ln["source_available"] for ln in f["log"]] == [True, None, False]
        assert "(source expired)" in "\n".join(brd.card_text(f, TODAY))
        assert f["platform"] == "bizneo"
    finally:
        monkey.undo()


def test_summary_by_platform(tmp_path: Path) -> None:
    d = tmp_path / "postings"
    notes = [
        _note(
            d,
            "a",
            log="- 2026-09-21 submitted (via: ats)\n"
            "- 2026-09-21 platform (name: bizneo, source: page:x): c\n"
            "- 2026-09-22 rejected\n",
        ),
        _note(d, "b", log="- 2026-09-21 submitted (via: linkedin)\n"),
    ]
    m = brd.metrics(notes, CAT, TODAY)
    assert {g["key"]: g["responded"] for g in m["by_platform"]} == {
        "bizneo": 1,
        "(unidentified)": 0,
    }


def test_events_tsv_carries_the_closed_values(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["status", "events", "--tsv"]) == 0
    sub = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("submitted\t"))
    assert sub.split("\t")[1] == "via=ats|email|linkedin|form|tecnoempleo"
