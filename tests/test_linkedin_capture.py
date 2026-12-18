from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from harvest.sources.linkedin_capture import ParseError, from_dom, from_json, parse

FIX = Path(__file__).parent / "fixtures" / "linkedin-job-easyapply.html"
SAVED = date(2026, 9, 18)


def test_parse_merges_dom_and_json() -> None:
    o = parse(FIX.read_text(), SAVED)
    assert o.id == "linkedin:4462792015"
    assert o.url == "https://www.linkedin.com/jobs/view/4462792015/"
    assert o.title == "Científico de datos"
    assert o.company.name == "Axpe Consulting"
    assert o.company_url == "https://www.linkedin.com/company/axpe-consulting/"
    assert o.location == "España"
    assert o.source == "linkedin"
    # from the JSON: exact dates, not "hace 2 semanas"
    assert (o.published, o.expires) == ("2026-09-03", "2026-10-03")
    # only the DOM knows this
    assert o.modality == "En remoto"
    assert o.employment == "Jornada completa"
    assert o.applies == "Más de 100 solicitudes"
    assert o.recruiter == "Nombre Apellido · IT Business Consultant en Axpe Consulting"
    assert o.recruiter_url == "https://www.linkedin.com/in/nombre-apellido-000000000"
    # Easy Apply: there is an ATS "LinkedIn" but no external URL
    assert o.ats_name == "LinkedIn"
    assert o.apply_url == ""
    assert o.description.startswith("🚀 Data Scientist – Data & AI\nEn AXPE Consulting")


def test_dom_alone_estimates_date_from_relative_text() -> None:
    soup = BeautifulSoup(FIX.read_text(), "lxml")
    for c in soup.select("code"):
        c.decompose()
    f = from_dom(soup, SAVED)
    assert f.id == "4462792015"
    assert f.published == "2026-09-04"  # "hace 2 semanas"
    assert f.description.startswith("🚀 Data Scientist")
    assert from_dom(soup, None).published == ""


def test_json_from_another_job_is_ignored() -> None:
    html = FIX.read_text().replace("urn:li:fsd_jobPosting:4462792015", "urn:li:fsd_jobPosting:1")
    o = parse(html, SAVED)
    assert o.id == "linkedin:4462792015"  # the DOM wins
    assert o.expires == "" and o.published == "2026-09-04"  # without JSON, the DOM's estimate


def test_json_partial_blocks_do_not_clobber() -> None:
    # The second block has the same JobPosting with expireAt: null; it must not clobber the first.
    f = from_json(BeautifulSoup(FIX.read_text(), "lxml"), "4462792015")
    assert f.expires == "2026-10-03"


def test_offsite_apply_url_comes_from_json() -> None:
    html = (
        FIX.read_text()
        .replace('"onsiteApply": true', '"onsiteApply": false')
        .replace(
            '"applicantTrackingSystemName": "LinkedIn"',
            '"applicantTrackingSystemName": "Greenhouse"',
        )
        .replace(
            '"companyApplyUrl": "https://www.linkedin.com/job-apply/4462792015"',
            '"companyApplyUrl": "https://boards.greenhouse.io/axpe/jobs/1"',
        )
    )
    o = parse(html, SAVED)
    assert (o.ats_name, o.apply_url) == ("Greenhouse", "https://boards.greenhouse.io/axpe/jobs/1")


def test_parse_error_without_job() -> None:
    try:
        parse("<html><body><p>nothing</p></body></html>")
    except ParseError:
        return
    raise AssertionError("should have failed")


# --- "sdui" layout: full page /jobs/view/<id>/, no classes or JSON ------------------------

SDUI = Path(__file__).parent / "fixtures" / "linkedin-job-sdui.html"


def test_sdui_full_page_parses_from_dom_only() -> None:
    o = parse(SDUI.read_text(), SAVED)
    assert o.id == "linkedin:4462792015"
    assert o.url == "https://www.linkedin.com/jobs/view/4462792015/"
    assert (o.title, o.company.name) == ("Científico de datos", "Axpe Consulting")
    assert o.company_url == "https://www.linkedin.com/company/axpe-consulting/"
    assert o.location == "España"
    assert o.published == "2026-09-04"  # no JSON: estimated from "hace 2 semanas"
    assert o.expires == ""
    assert o.modality == "En remoto"
    assert o.employment == "Jornada completa"
    assert o.applies == "Más de 100 solicitudes"
    assert o.recruiter == "Nombre Apellido · IT Business Consultant en Axpe Consulting"
    assert o.recruiter_url == "https://www.linkedin.com/in/nombre-apellido-000000000/"
    assert (o.ats_name, o.apply_url) == ("LinkedIn", "")  # Easy Apply
    assert o.description.startswith("🚀 Data Scientist – Data & AI\n\nEn AXPE Consulting")
    assert "Acerca del empleo" not in o.description and "… más" not in o.description


def test_sdui_title_falls_back_to_dom_when_no_title_tag() -> None:
    html = SDUI.read_text().replace(
        "<title>Científico de datos | Axpe Consulting | LinkedIn</title>", ""
    )
    o = parse(html, SAVED)
    assert (o.title, o.company.name) == ("Científico de datos", "Axpe Consulting")


def test_sdui_offsite_apply() -> None:
    ext = "https://www.linkedin.com/jobs/view/externalApply/4462792015?url=https%3A%2F%2Fjobs.lever.co%2Faxpe%2F1&urlHash=x"
    html = (
        SDUI.read_text()
        .replace("https://www.linkedin.com/jobs/view/4462792015/apply/?openSDUIApplyFlow=true", ext)
        .replace(
            'aria-label="Solicitar este empleo en LinkedIn"',
            'aria-label="Solicitar en el sitio web de la empresa"',
        )
    )
    o = parse(html, SAVED)
    assert (o.ats_name, o.apply_url) == ("", "https://jobs.lever.co/axpe/1")


def test_both_layouts_agree_on_the_posting() -> None:
    from harvest.model import fingerprint

    a = parse(FIX.read_text(), SAVED)
    b = parse(SDUI.read_text(), SAVED)
    assert a.key == b.key
    # the ember fixture has a truncated description; compare the start without whitespace
    import re

    n = 400
    assert re.sub(r"\s", "", a.description)[:n] == re.sub(r"\s", "", b.description)[:n]
    assert fingerprint(a) != ""  # and the fingerprint ignores whitespace (see test_ingest)


def test_external_link_wrapped_in_safety_go() -> None:
    """LinkedIn wraps the company's website in /safety/go/: it is not Easy Apply."""
    from harvest.sources.linkedin_capture import _apply_link

    href = (
        "https://www.linkedin.com/safety/go/?url=https%3A%2F%2Fcareers%2Eletmino%2Eai%2Fjobs"
        "%2F8202448-software-developer&urlhash=AbCd&isSdui=true"
    )
    assert _apply_link(href) == ("https://careers.letmino.ai/jobs/8202448-software-developer", "")
    # Easy Apply is still Easy Apply
    assert _apply_link("https://www.linkedin.com/jobs/view/123/apply/?openSDUIApplyFlow=true") == (
        "",
        "LinkedIn",
    )


# --- results view (/jobs/search-results/?currentJobId=…) ------------------------------------
# The same sdui layout with the listing beside it. Captures from 2026-09-25, cut down to what
# the parser reads and with the people anonymised.

RESULTS_EASY = Path(__file__).parent / "fixtures" / "linkedin-job-results-easyapply.html"
RESULTS_EXT = Path(__file__).parent / "fixtures" / "linkedin-job-results-external.html"
SAVED_25 = date(2026, 9, 25)


def test_results_easy_apply() -> None:
    html = RESULTS_EASY.read_text()
    o = parse(html, SAVED_25)
    assert o.id == "linkedin:4384780942"
    assert o.title == "Ingeniero/a Analista de Datos/Power BI"
    assert o.company.name == "Indra Group"
    assert o.location == "Torrejón de Ardoz, Comunidad de Madrid, España"
    assert o.published == "2026-09-11"  # "Compartido hace 2 semanas"
    # the pills are links with currentJobId, not with /jobs/view/<id>
    assert (o.modality, o.employment) == ("Presencial", "Jornada completa")
    assert "En remoto" in html  # the cards of other postings: not taken
    assert o.applies == "Más de 100 solicitudes"
    # Easy Apply here is a <button> without a link
    assert (o.ats_name, o.apply_url) == ("LinkedIn", "")
    assert o.recruiter.startswith("Nombre Apellido · ")


def test_results_external_application_counts_clicks() -> None:
    o = parse(RESULTS_EXT.read_text(), SAVED_25)
    assert o.id == "linkedin:4470036080"
    assert (o.modality, o.employment) == ("Híbrido", "Jornada completa")
    # outside LinkedIn there are no applications to count: LinkedIn counts clicks
    assert o.applies == "5 personas han hecho clic"
    assert o.apply_url.startswith("https://empleo.sabor-espana.com/jobs/8448461-")
    assert o.ats_name == ""
    assert o.published == "2026-09-25"  # "hace 9 horas"


def test_a_link_belongs_to_the_posting_by_its_id() -> None:
    from harvest.sources.linkedin_capture import _of_this_posting

    base = "https://www.linkedin.com/jobs/search-results/?currentJobId="
    assert _of_this_posting(base + "111&keywords=x", "111")
    assert not _of_this_posting(base + "222&keywords=x", "111")  # another card in the listing
    assert not _of_this_posting(base + "1110", "111")  # not by prefix
    assert _of_this_posting("https://www.linkedin.com/jobs/view/111/?trk=x", "111")
    assert not _of_this_posting("https://www.linkedin.com/jobs/search-results/?keywords=x", "111")
