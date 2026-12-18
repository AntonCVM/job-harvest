import json
from pathlib import Path

import pytest

from harvest import company_notes as cn
from harvest import tracking as trk
from harvest.cli import main
from harvest.config import EVIDENCE, load

CFG = load()
COMP = CFG.company_events


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    postings = tmp_path / "postings"
    postings.mkdir()
    (postings / "2026-09-20-acme-backend.md").write_text(
        '---\ntitle: Backend\ncompany: "[[acme]]"\nstatus: detected\n---\n\n# Backend — Acme\n'
    )
    monkeypatch.setattr("harvest.tracking.POSTINGS", postings)
    monkeypatch.setattr("harvest.company_notes.COMPANIES", tmp_path / "companies")
    monkeypatch.setattr("harvest.job_boards.CSV", tmp_path / "boards.csv")
    monkeypatch.setattr("harvest.companies.load_all", lambda: [])
    return tmp_path


def _json(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, object]]:
    capsys.readouterr()
    code = main([*argv, "--json"])
    out: dict[str, object] = json.loads(capsys.readouterr().out)
    return code, out


def test_the_first_event_creates_the_note_and_priority_is_projected(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _json(
        capsys, "company", "log", "acme", "priority", "--field", "value=b", "--date", "2026-09-25"
    )
    assert code == 0 and out["changes"] == [
        "new note: acme.md",
        "updates: + 2026-09-25 priority (value: b)",
        "priority: (empty) → b",
    ]
    text = (env / "companies" / "acme.md").read_text()
    assert text.startswith('---\nname: "acme"\npriority: b\n---\n')
    main(["company", "log", "acme", "priority", "--field", "value=a", "--date", "2026-09-26"])
    main(["company", "log", "acme", "void", "--field", "voids=2026-09-26 priority"])
    e = cn.get(COMP, "acme")
    assert e.fm["priority"] == e.projection["priority"] == "b"  # the voided one does not count
    assert e.problems(COMP) == []


def test_a_typo_does_not_create_a_company(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _json(capsys, "company", "log", "acmee", "analysis", "--detail", "x")
    assert code == 1 and "--name" in str(out["error"])
    assert not (env / "companies").exists()
    code, out = _json(
        capsys, "company", "log", "new-sl", "analysis", "--detail", "x", "--name", "New S.L."
    )
    assert code == 0 and cn.get(COMP, "new-sl").name == "New S.L."
    code, out = _json(capsys, "company", "log", "Bad Slug", "analysis", "--name", "M")
    assert code == 1 and "bad-slug" in str(out["error"])


def test_each_event_in_its_own_note(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _json(capsys, "company", "log", "acme", "submitted")
    assert code == 1 and "is an event of posting, not of company" in str(out["error"])
    code, out = _json(capsys, "status", "log", "acme", "priority", "--field", "value=a")
    assert code == 1 and "is an event of company, not of posting" in str(out["error"])
    code, out = _json(capsys, "company", "log", "acme", "priority", "--field", "value=z")
    assert code == 1 and "vocabulary" in str(out["error"])


def test_show_brings_together_boards_postings_and_log(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, f = _json(capsys, "company", "show", "acme")
    assert code == 0 and f["exists"] is False and f["boards"] == []
    assert [o["file"] for o in f["postings"]] == ["2026-09-20-acme-backend.md"]  # type: ignore[attr-defined]
    main(
        [
            "company",
            "log",
            "acme",
            "board",
            "--field",
            "platform=page",
            "--field",
            "listing=https://acme.es/empleo",
            "--field",
            "channel=email",
            "--field",
            "contact=rrhh@acme.es",
            "--detail",
            "mailto:rrhh@acme.es on the page",
            "--date",
            "2026-09-27",
        ]
    )
    code, f = _json(capsys, "company", "show", "acm")
    (t,) = f["boards"]  # type: ignore[misc]
    assert (t["platform"], t["listing"], t["channel"], t["checked"]) == (
        "",
        "https://acme.es/empleo",
        "email",
        "2026-09-27",
    )
    assert f["log"][0]["event"] == "board"  # type: ignore[index]
    assert main(["company", "show", "acme"]) == 0
    assert "page         https://acme.es/empleo [email: rrhh@acme.es]" in capsys.readouterr().out


def test_list_check_and_rebuild(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["company", "list"]) == 0
    assert "No company notes" in capsys.readouterr().out
    main(["company", "log", "acme", "priority", "--field", "value=a", "--date", "2026-09-25"])
    code, out = _json(capsys, "company", "list")
    assert out["companies"] == [
        {
            "slug": "acme",
            "name": "acme",
            "priority": "a",
            "signals": {},
            "balance": 0,
            "boards": 0,
            "postings": 1,
            "last": "2026-09-25 priority",
            "review": None,
        }
    ]
    p = env / "companies" / "acme.md"
    p.write_text(p.read_text().replace("priority: a", "priority: c"))  # edited by hand
    code, out = _json(capsys, "company", "list", "--check")
    assert code == 1 and "priority" in str(out["problems"])
    code, out = _json(capsys, "company", "rebuild")
    assert out["touched"] == [{"file": "acme.md", "changes": ["priority: c → a"]}]
    assert main(["company", "list", "--check"]) == 0


def test_company_events(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["company", "events", "--tsv"]) == 0
    names = {ln.split("\t")[0] for ln in capsys.readouterr().out.splitlines()}
    assert {"board", "board-removed", "priority", "void", "other"} <= names
    assert "submitted" not in names
    assert main(["status", "events", "--tsv"]) == 0
    assert "board" not in {ln.split("\t")[0] for ln in capsys.readouterr().out.splitlines()}


def test_the_board_platform_vocabulary_is_the_platform_one() -> None:
    platforms = CFG.events["platform"].values["name"]
    for ev in ("board", "board-removed"):
        assert COMP[ev].values["platform"] == [*platforms, "page"]


def test_a_changed_page_stays_to_review_until_someone_looks_at_it(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(
        [
            "company",
            "log",
            "acme",
            "board-changed",
            "--date",
            "2026-09-25",
            "--detail",
            "the visible text of https://acme.es/empleo changed",
        ]
    )
    main(["company", "log", "acme", "priority", "--field", "value=a", "--date", "2026-09-26"])
    code, out = _json(capsys, "company", "list", "--review")
    assert [(f["slug"], f["review"]) for f in out["companies"]] == [("acme", "2026-09-25")]  # type: ignore[attr-defined]
    main(
        [
            "company",
            "log",
            "acme",
            "board-reviewed",
            "--date",
            "2026-09-27",
            "--detail",
            "no new postings: the page footer changed",
        ]
    )
    code, out = _json(capsys, "company", "list", "--review")
    assert out["companies"] == []
    main(
        [
            "company",
            "log",
            "acme",
            "board-changed",
            "--date",
            "2026-09-28",
            "--detail",
            "changed again",
        ]
    )
    code, out = _json(capsys, "company", "list", "--review")
    assert [f["review"] for f in out["companies"]] == ["2026-09-28"]  # type: ignore[attr-defined]


def test_board_seen_with_a_browser_and_link(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    base = [
        "company",
        "log",
        "acme",
        "board",
        "--field",
        "platform=factorial",
        "--field",
        "listing=https://acme.factorial.es/",
        "--field",
        "channel=ats",
        "--date",
        "2026-09-27",
        "--source",
        "browser:2026-09-27_acme",
    ]
    code, out = _json(capsys, *base)
    assert code == 0
    e = cn.get(COMP, "acme")
    assert "without quoting the evidence" in " ".join(e.problems(COMP, sources=CFG.sources))
    main(["company", "log", "acme", "void", "--field", "voids=2026-09-27 board"])
    main(
        [
            "company",
            "log",
            "acme",
            "board#2",
            *base[4:],
            "--detail",
            '"3 ofertas" at https://acme.factorial.es/ (dev-browser; 403 without it)',
        ]
    )
    assert cn.get(COMP, "acme").problems(COMP, sources=CFG.sources) == []
    main(["company", "log", "acme", "analysis", "--date", "2026-09-27", "--detail", "x"])
    code, out = _json(
        capsys, "company", "link", "acme", "2026-09-27 analysis", "browser:2026-09-27_acme"
    )
    assert code == 0 and out["changes"] == [
        "2026-09-27 analysis: source (none) → browser:2026-09-27_acme"
    ]


def test_signals_to_decide_in_aggregate(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def signal(slug: str, criterion: str, direction: str, rep: str = "", *extra: str) -> None:
        assert (
            main(
                [
                    "company",
                    "log",
                    slug,
                    f"signal{rep}",
                    "--field",
                    f"criterion={criterion}",
                    "--field",
                    f"direction={direction}",
                    "--date",
                    "2026-09-27",
                    "--detail",
                    '"…" at https://…',
                    "--name",
                    slug,
                    *extra,
                ]
            )
            == 0
        )

    signal("acme", "stack", "for", "", "--field", "cv=data")
    signal("acme", "work-mode", "against", "#2")
    signal("acme", "stack", "for", "#3")
    signal("beta", "work-mode", "for")
    main(["company", "log", "acme", "void", "--field", "voids=2026-09-27 signal#3"])
    code, out = _json(capsys, "company", "list", "--balance")
    rows = {f["slug"]: f for f in out["companies"]}  # type: ignore[attr-defined]
    assert rows["acme"]["signals"] == {"stack": {"for": 1}, "work-mode": {"against": 1}}
    assert (rows["acme"]["balance"], rows["beta"]["balance"]) == (0, 1)
    assert [f["slug"] for f in out["companies"]] == ["beta", "acme"]  # type: ignore[attr-defined]
    code, out = _json(capsys, "company", "list", "--criterion", "stack")
    assert [f["slug"] for f in out["companies"]] == ["acme"]  # type: ignore[attr-defined]
    code, out = _json(capsys, "company", "log", "acme", "signal#4", "--field", "criterion=model")
    assert code == 1 and "vocabulary" in str(out["error"])
    assert main(["company", "show", "acme"]) == 0
    assert "Signals (balance +0)" in capsys.readouterr().out


def test_the_signal_cvs_are_the_forms_categories() -> None:
    assert COMP["signal"].values["cv"] == CFG.forms.categories


def test_what_is_seen_with_a_browser_has_its_folder() -> None:
    assert trk.source_path("browser:2026-09-27_acme") == (
        EVIDENCE / "browser" / "2026-09-27_acme.html"
    )
    assert trk.source_path("page:x") == EVIDENCE / "x.html"
