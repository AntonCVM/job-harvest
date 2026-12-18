import json
from pathlib import Path

import pytest

from harvest import cvs
from harvest.cli import main

CATS = ["backend", "data"]  # those of profile.example/, which is the tests' profile
LANGS = ["en", "es"]  # a profile with a second language; profile.example has only the default


@pytest.fixture
def cv_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A typical CV repo: the source in applications/, the compiled ones in build/, and
    someone else's CV (cv.md, build/cv/) next to them."""
    app, build = tmp_path / "applications", tmp_path / "build"
    app.mkdir()
    (app / "data.md").write_text("# data")
    (tmp_path / "cv.md").write_text("# someone else's")
    for sub, exts in (
        ("without-photo", ("pdf", "docx", "txt", "docx.txt")),
        ("with-photo", ("pdf", "txt")),
    ):
        d = build / "data" / sub
        d.mkdir(parents=True)
        for e in exts:
            (d / f"Data_Engineer.{e}").write_text("x")
    (app / "data-es.md").write_text("# data")
    (build / "data-es" / "without-photo").mkdir(parents=True)
    (build / "data-es" / "without-photo" / "Data_Engineer.pdf").write_text("x")
    (build / "cv" / "without-photo").mkdir(parents=True)
    (build / "cv" / "without-photo" / "Other.pdf").write_text("x")
    monkeypatch.setenv("CV_MD", str(app))
    monkeypatch.setenv("CV_PDF", str(build))
    return tmp_path


def _json(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, object]]:
    capsys.readouterr()
    code = main(["cv", *argv, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_the_path_of_each_format(cv_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    built = cv_repo / "build/data"
    assert _json(capsys, "data")[1]["path"] == str(built / "without-photo/Data_Engineer.pdf")
    assert _json(capsys, "data", "--photo", "yes")[1]["path"] == str(
        built / "with-photo/Data_Engineer.pdf"
    )
    md = _json(capsys, "data", "--format", "md")[1]["path"]
    assert md == str(cv_repo / "applications/data.md")
    # X.docx.txt is the docx's text, not the CV in txt
    assert _json(capsys, "data", "--format", "txt")[1]["path"] == str(
        built / "without-photo/Data_Engineer.txt"
    )


def test_another_language_is_the_same_cv_with_a_suffix(cv_repo: Path) -> None:
    def path(**kw: str) -> Path:
        return cvs.path(CATS, "data", languages=LANGS, **kw)

    assert path() == cv_repo / "build/data/without-photo/Data_Engineer.pdf"  # "" = primary
    assert path(lang="en") == path()
    assert path(lang="es") == cv_repo / "build/data-es/without-photo/Data_Engineer.pdf"
    assert path(lang="es", fmt="md") == cv_repo / "applications/data-es.md"
    with pytest.raises(LookupError, match="no .pdf with photo for data-es"):
        path(lang="es", photo="yes")
    with pytest.raises(ValueError, match='language "fr"'):
        path(lang="fr")
    # with the default languages, only the primary exists
    with pytest.raises(ValueError, match='language "es"'):
        cvs.path(CATS, "data", lang="es")


def test_what_does_not_fit_is_explained(cv_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _json(capsys, "cv")  # someone else's is not a category
    assert code == 1 and "is not a CV category" in str(out["error"])
    code, out = _json(capsys, "data", "--format", "docx", "--photo", "yes")
    assert code == 1 and "there is one without photo" in str(out["error"])
    code, out = _json(capsys, "backend")
    assert code == 1 and "no .pdf without photo for backend" in str(out["error"])


def test_inventory_only_of_the_categories(
    cv_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _json(capsys)
    cats = {(c["category"], c["language"]): c for c in out["categories"]}  # type: ignore[attr-defined]
    assert set(cats) == {(c, "en") for c in CATS}  # "cv" is not listed
    assert cats["data", "en"]["md"].endswith("applications/data.md")
    assert set(cats["data", "en"]["compiled"]["without-photo"]) == {"pdf", "docx", "txt"}
    assert cats["backend", "en"] == {
        "category": "backend",
        "language": "en",
        "md": "",
        "compiled": {},
    }
    inv = {(c.category, c.language): c for c in cvs.inventory(CATS, LANGS)}
    assert set(inv) == {(c, i) for c in CATS for i in LANGS}
    assert inv["data", "es"].md.endswith("applications/data-es.md")
    assert set(inv["data", "es"].compiled) == {"without-photo"}


def test_without_variables_it_says_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("CV_MD", raising=False)
    monkeypatch.delenv("CV_PDF", raising=False)
    code, out = _json(capsys, "data")
    assert code == 1 and "CV_PDF is not set" in str(out["error"])
    assert _json(capsys)[1]["CV_MD"] == ""
