from pathlib import Path

from harvest.sources.mapatic import parse_company_page

FIX = Path(__file__).parent / "fixtures" / "mapatic-altia.html"


def test_parse_company_page_altia() -> None:
    c = parse_company_page(FIX.read_text())
    assert c.name == "Altia"
    assert c.web == "https://www.altia.es/"
    assert "A Coruña" in c.province
    assert c.size == "Gran Empresa"
    assert c.employees == "1.000 - 5.000"
    assert "Desenvolvemento de software" in c.activities
    assert c.source == "mapatic"
