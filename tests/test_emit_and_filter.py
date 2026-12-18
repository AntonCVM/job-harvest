import pytest

from harvest.config import Filter
from harvest.emit import _yaml, append_update, write
from harvest.filter import passes
from harvest.model import Company, Posting


def _posting(title: str = "Backend Python", loc: str = "Remote, Spain") -> Posting:
    return Posting(
        Company("Acme S.L."), title, "https://x/1", loc, "2026-09-12", "desc ```x```", "greenhouse"
    )


def test_filter_include_exclude_location() -> None:
    f = Filter(include=["python"], exclude=["junior"], locations=["remot", "spain"])
    assert passes(f, _posting())
    assert not passes(f, _posting("Junior Python"))
    assert not passes(f, _posting("Backend Python", "Berlin"))
    assert passes(Filter(), _posting("Cualquiera", "Donde sea"))


def test_filter_whole_words_and_asterisk() -> None:
    f = Filter(include=["ia", "integraci*", "c#", ".net"], exclude=["ios", "intern"])
    assert passes(f, _posting("Consultor/a de IA"))
    assert not passes(f, _posting("Especialista en redes"))  # "ia" is not a piece of a word
    assert passes(f, _posting("Ingeniero de integraciones"))
    assert passes(f, _posting("Programador C# y .NET"))
    assert passes(f, _posting("IA para servicios"))  # "ios" inside "servicios" does not exclude
    assert not passes(f, _posting("IA en iOS"))
    assert passes(f, _posting("IA - proyecto internacional"))
    assert not passes(f, _posting("IA intern"))


def test_filter_empty_location_is_no_place_not_anything() -> None:
    f = Filter(locations=["remot", "coruña", ""])
    assert passes(f, _posting(loc="")) and passes(f, _posting(loc="Híbrido"))
    assert passes(f, _posting(loc="AREA X · Presencial")) is False  # the team is not "no place"
    assert passes(f, _posting(loc="A Coruña (Híbrido)")) and passes(f, _posting(loc="Remoto"))
    assert not passes(f, _posting(loc="Madrid (Híbrido)"))
    assert not passes(f, _posting(loc="Monterrey"))


def test_yaml_quoting() -> None:
    assert _yaml("Data: BI") == '"Data: BI"'
    assert _yaml("35.000") == "35.000"
    assert _yaml("") == ""


def test_write_goes_to_data_postings(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("harvest.emit.POSTINGS", tmp_path / "postings")
    p = write(_posting())
    assert p.parent == tmp_path / "postings"
    txt = p.read_text()
    assert 'company: "[[acme-s-l]]"' in txt
    assert 'origin: "[[company-site]]"' in txt
    assert 'id: "https://x/1"' in txt  # without an id of its own, the url is the identity
    assert "````\n" in txt  # the fence grows because of the description's ```
    p2 = write(_posting())
    assert p2.name.endswith("-2.md")  # does not overwrite the previous one


def test_append_update_creates_section_once(tmp_path) -> None:  # type: ignore[no-untyped-def]
    p = tmp_path / "n.md"
    p.write_text("---\nx: 1\n---\n\n# T\n\n## First impression\n\n\n")
    append_update(p, "2026-09-20: a")
    append_update(p, "2026-09-21: b")
    txt = p.read_text()
    assert txt.count("## Updates") == 1
    assert txt.endswith(
        "# T\n\n## First impression\n\n## Updates\n- 2026-09-20: a\n- 2026-09-21: b\n"
    )


def test_describe_only_over_the_placeholder(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from harvest.emit import NO_DESCRIPTION, describe

    monkeypatch.setattr("harvest.emit.POSTINGS", tmp_path)
    o = _posting()
    o.description = ""
    p = write(o)
    assert NO_DESCRIPTION in p.read_text()
    describe(
        p,
        "Qué harás\n```py\nx\n```",
        "description: browser:2026-09-28_x, data: llm",
        apply=False,
    )
    assert NO_DESCRIPTION in p.read_text()  # a dry run does not write
    describe(p, "  Qué harás\n```py\nx\n```\n", "description: browser:2026-09-28_x, data: llm")
    txt = p.read_text()
    assert "````\nQué harás\n```py\nx\n```\n````\n" in txt and NO_DESCRIPTION not in txt
    assert "  - job-harvest authored\n  - description: browser:2026-09-28_x, data: llm\n" in txt
    with pytest.raises(ValueError, match="already has a description"):
        describe(p, "otra", "description: browser:y, data: llm")
    with pytest.raises(ValueError, match="empty"):
        describe(p, "  \n", "x")
