import json
from pathlib import Path

import pytest

from harvest import tracking as trk
from harvest.cli import main
from harvest.config import load

BASE = [
    "note",
    "--company",
    "Acme S.L.",
    "--title",
    "Backend Python",
    "--url",
    "https://www.tecnoempleo.com/oferta/123",
    "--origin",
    "Tecnoempleo",
]


@pytest.fixture
def postings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("harvest.emit.POSTINGS", tmp_path / "postings")
    monkeypatch.setattr("harvest.seen.DATA", tmp_path)
    return tmp_path / "postings"


def test_writes_the_note_with_origin_and_provenance(postings: Path, tmp_path: Path) -> None:
    desc = tmp_path / "d.txt"
    desc.write_text("Buscamos backend con Python.\n")
    assert (
        main(
            [
                *BASE,
                "--data",
                "llm",
                "--description",
                str(desc),
                "--work-mode",
                "En remoto",
                "--published",
                "2026-09-20",
            ]
        )
        == 0
    )
    note = next(postings.glob("*.md"))
    txt = note.read_text()
    assert 'origin: "[[tecnoempleo]]"' in txt  # normalised to a slug: it is a vault link
    assert "provenance:\n  - job-harvest authored\n  - data: llm\n" in txt
    assert "Recorded with `harvest note`; data extracted by an LLM." in txt
    assert "Buscamos backend con Python." in txt
    assert "work_mode: En remoto" in txt and "published: 2026-09-20" in txt
    # it enters tracking like any other
    cat = load().events
    n = trk.read(note, cat)
    assert (n.status, n.problems(cat)) == ("detected", [])


def test_repeating_it_does_not_duplicate(
    postings: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*BASE, "--data", "manual"]) == 0
    # the url is the identity: another title with the same url is the same posting
    assert main([*BASE, "--data", "manual", "--title", "Another title"]) == 0
    assert len(list(postings.glob("*.md"))) == 1
    assert "already exists:" in capsys.readouterr().out


def test_a_linkedin_posting_goes_through_ingest(postings: Path) -> None:
    args = [
        "note",
        "--company",
        "X",
        "--title",
        "Y",
        "--origin",
        "linkedin",
        "--data",
        "manual",
        "--url",
        "https://www.linkedin.com/jobs/view/4462792015/",
    ]
    assert main(args) == 1
    assert not postings.exists()


def test_badly_written_date_and_dry_run(postings: Path) -> None:
    assert main([*BASE, "--data", "manual", "--expires", "30/09/2026"]) == 1
    assert main([*BASE, "--data", "manual", "--dry-run"]) == 0
    assert not postings.exists()
    assert main([*BASE, "--data", "manual"]) == 0  # the dry run did not mark it as seen


def test_data_is_required(postings: Path) -> None:
    with pytest.raises(SystemExit):
        main(BASE)  # without --data nobody knows who put the data in


def test_says_whether_it_passes_the_jobs_filter(
    postings: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main([*BASE, "--data", "llm", "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["passes_filter"] is True
    intern = [
        "note",
        "--company",
        "Acme",
        "--title",
        "Backend Python (prácticas)",
        "--url",
        "https://acme.es/empleo#practicas",
        "--origin",
        "company-site",
        "--data",
        "llm",
    ]
    assert main([*intern, "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["passes_filter"] is False
