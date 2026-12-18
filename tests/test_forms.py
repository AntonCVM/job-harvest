import json
from pathlib import Path

import pytest

from harvest import forms as frm
from harvest.cli import main
from harvest.config import load

CFG = load()  # the real vocabularies of config.toml: the tests validate them too


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    postings = tmp_path / "postings"
    postings.mkdir()
    for name in ("2026-09-20-acme-backend.md", "2026-09-21-beta-datos.md"):
        (postings / name).write_text(
            '---\ntitle: X\ncompany: "[[acme]]"\nstatus: detected\n---\n\n# X\n'
        )
    monkeypatch.setattr("harvest.tracking.POSTINGS", postings)
    monkeypatch.setattr("harvest.forms.FORMS", tmp_path / "forms")
    monkeypatch.setattr("harvest.forms.CHEATSHEET", tmp_path / "cheatsheet.toml")
    return tmp_path


def _field(
    key: str, label: str, answer: str = "", origin: str = "", type_: str = "text"
) -> dict[str, object]:
    return {
        "key": key,
        "label": label,
        "type": type_,
        "required": True,
        "answer": answer,
        "origin": origin,
    }


def _copy(category: str, day: str, *fields: dict[str, object]) -> dict[str, object]:
    return {
        "url": "https://acme.teamtailor.com/jobs/1/applications/new",
        "platform": "teamtailor",
        "category": category,
        "date": day,
        "fields": list(fields),
    }


def _save(
    env: Path, note: str, data: dict[str, object], capsys: pytest.CaptureFixture[str]
) -> dict[str, object]:
    f = env / "cap.json"
    f.write_text(json.dumps(data))
    capsys.readouterr()
    code = main(["form", "save", note, "--file", str(f), "--json"])
    out: dict[str, object] = json.loads(capsys.readouterr().out)
    assert code == (1 if "error" in out else 0)
    return out


def _cheatsheet(capsys: pytest.CaptureFixture[str], *extra: str) -> dict[str, object]:
    capsys.readouterr()
    assert main(["cheatsheet", "--json", *extra]) == 0
    out: dict[str, object] = json.loads(capsys.readouterr().out)
    return out


def _question(sheet: dict[str, object], key: str) -> dict[str, object]:
    return next(q for q in sheet["questions"] if q["key"] == key)  # type: ignore[attr-defined]


def test_saves_the_copy_and_gives_the_source(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = _copy(
        "backend",
        "2026-09-27",
        _field("sobre-mi", "Cuéntanos sobre ti", "Backend con Python", "dictated"),
    )
    out = _save(env, "acme", data, capsys)
    assert out["id"] == "2026-09-27_2026-09-20-acme-backend"
    assert out["source"] == "form:2026-09-27_2026-09-20-acme-backend"
    saved = json.loads((env / "forms" / f"{out['id']}.json").read_text())
    assert saved["note"] == "2026-09-20-acme-backend.md"
    assert saved["fields"][0]["label"] == "Cuéntanos sobre ti"
    # the source goes into the log: its type is in the catalog
    assert (
        main(
            [
                "status",
                "log",
                "acme",
                "submitted",
                "--field",
                "via=ats",
                "--source",
                str(out["source"]),
                "--date",
                "2026-09-27",
            ]
        )
        == 0
    )


def test_retrying_does_not_duplicate_and_another_visit_does(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = _copy("backend", "2026-09-27", _field("sobre-mi", "Sobre ti", "A", "dictated"))
    assert _save(env, "acme", data, capsys)["existed"] is False
    assert _save(env, "acme", data, capsys)["existed"] is True
    other = _copy("backend", "2026-09-27", _field("sobre-mi", "Sobre ti", "B", "dictated"))
    assert _save(env, "acme", other, capsys)["id"] == "2026-09-27_2026-09-20-acme-backend_2"
    assert len(list((env / "forms").glob("*.json"))) == 2


def test_validates_everything_at_once(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = {
        "url": "acme",
        "category": "cocina",
        "platform": "inventada",
        "fields": [
            {
                "key": "Sobre Mí",
                "label": "",
                "type": "raro",
                "answer": "x",
                "origin": "me-lo-invento",
            }
        ],
    }
    err = str(_save(env, "acme", data, capsys)["error"])
    for piece in (
        "url",
        'category "cocina"',
        'platform "inventada"',
        "is not a slug",
        "literal label",
        'type "raro"',
        'origin "me-lo-invento"',
    ):
        assert piece in err
    assert not (env / "forms").exists()


def test_origin_common_requires_it_in_the_cheatsheet(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = _copy(
        "backend", "2026-09-27", _field("telefono", "Teléfono", "+34 600", "common", "phone")
    )
    assert "is not in [common]" in str(_save(env, "acme", data, capsys)["error"])
    (env / "cheatsheet.toml").write_text('[common]\ntelefono = "+34 600"\n')
    assert "error" not in _save(env, "acme", data, capsys)


def test_the_answer_belongs_to_its_category_and_the_latest_wins(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _save(
        env,
        "acme",
        _copy("backend", "2026-09-20", _field("sobre-mi", "Sobre ti", "Hago APIs", "dictated")),
        capsys,
    )
    _save(
        env,
        "beta",
        _copy(
            "data",
            "2026-09-21",
            _field("sobre-mi", "Háblanos de ti", "Hago modelos", "proposal-accepted"),
        ),
        capsys,
    )
    _save(
        env,
        "acme",
        _copy(
            "backend",
            "2026-09-25",
            _field("sobre-mi", "Sobre ti", "Hago APIs y sistemas", "dictated"),
        ),
        capsys,
    )
    q = _question(_cheatsheet(capsys), "sobre-mi")
    cur = q["current"]
    assert cur["backend"]["answer"] == "Hago APIs y sistemas"  # type: ignore[index]
    assert cur["data"]["answer"] == "Hago modelos"  # type: ignore[index]
    assert q["history"]["backend"][0]["answer"] == "Hago APIs"  # type: ignore[index]
    assert q["conflict"] is None  # changing one's mind is not a conflict
    assert set(q["variants"]) == {"Sobre ti", "Háblanos de ti"}  # type: ignore[arg-type]


def test_an_answer_not_seen_does_not_count(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # without an answer or without a confirmed origin it does not enter the cheatsheet
    _save(
        env,
        "acme",
        _copy("backend", "2026-09-20", _field("salario", "Expectativa salarial")),
        capsys,
    )
    q = _question(_cheatsheet(capsys), "salario")
    assert q["current"] == {} and q["seen"] == 1


def test_common_only_once_and_the_exception_wins(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (env / "cheatsheet.toml").write_text(
        '[common]\ndisponibilidad = "inmediata"\n\n'
        '[exceptions.data]\ndisponibilidad = "dos semanas"\n'
    )
    q = _question(_cheatsheet(capsys), "disponibilidad")
    cur = q["current"]
    assert cur["backend"] == {
        "answer": "inmediata",
        "origin": "common",
        "form": "",
        "date": "",
    }
    assert cur["data"]["answer"] == "dos semanas"  # type: ignore[index]
    assert set(cur) == set(CFG.forms.categories)  # type: ignore[arg-type]


def test_conflict_and_regroup(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _save(
        env,
        "acme",
        _copy(
            "backend",
            "2026-09-20",
            _field("experiencia", "Años de experiencia", "8", "dictated", "number"),
            _field("experiencia", "Describe tu experiencia", "Largo…", "dictated", "paragraph"),
        ),
        capsys,
    )
    assert _question(_cheatsheet(capsys), "experiencia")["conflict"]
    (env / "cheatsheet.toml").write_text(
        '[regroup]\n"Describe tu experiencia" = "experiencia-texto"\n'
    )
    sheet = _cheatsheet(capsys)
    assert _question(sheet, "experiencia")["conflict"] is None
    assert _question(sheet, "experiencia-texto")["current"]["backend"]  # type: ignore[index]


def test_coverage_of_the_last_form(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (env / "cheatsheet.toml").write_text('[common]\ntelefono = "+34 600"\n')
    _save(
        env,
        "acme",
        _copy(
            "backend",
            "2026-09-20",
            _field("telefono", "Teléfono", "+34 600", "common", "phone"),
            _field("salario", "Salario deseado"),
        ),
        capsys,
    )
    cov = _cheatsheet(capsys, "--category", "backend")["coverage"]
    assert cov == [
        {
            "category": "backend",
            "platform": "teamtailor",
            "form": "2026-09-20_2026-09-20-acme-backend",
            "fields": 2,
            "answered": 1,
        }
    ]


def test_a_badly_written_cheatsheet_toml_is_reported(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (env / "cheatsheet.toml").write_text('[exceptions.cocina]\nx = "y"\n')
    capsys.readouterr()
    assert main(["cheatsheet", "--json"]) == 1
    assert "cocina" in json.loads(capsys.readouterr().out)["error"]
    assert main(["cheatsheet", "--category", "cocina"]) == 1


def test_text_empty_and_with_a_category(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["cheatsheet"]) == 0
    assert "no questions yet" in capsys.readouterr().out
    _save(
        env,
        "beta",
        _copy(
            "data", "2026-09-21", _field("sobre-mi", "Háblanos de ti", "Hago modelos", "dictated")
        ),
        capsys,
    )
    assert main(["cheatsheet", "--category", "backend"]) == 0
    assert "no answer; there is one for data" in capsys.readouterr().out


def test_config_categories_are_valid_keys() -> None:
    assert CFG.forms.categories and CFG.forms.types
    sheet = frm.Cheatsheet(exceptions={c: {} for c in CFG.forms.categories})
    assert sheet.fixed("x", "backend") is None
