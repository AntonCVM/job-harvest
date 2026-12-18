"""The board readers. The HTML and XML are cut-downs of each platform's real markup
(2026-09-26), with two postings or fewer: just enough for what the parser reads."""

from typing import Any

from harvest.model import Company
from harvest.sources.ats import READERS, listing_from_slug

C = Company("Acme")


class FakeClient:
    def __init__(self, payload: Any) -> None:
        self.payload = payload
        self.urls: list[str] = []

    def get_json(self, url: str) -> Any:
        self.urls.append(url)
        return self.payload

    def post_json(self, url: str, body: Any) -> Any:
        self.urls.append(url)
        return self.payload

    def get_text(self, url: str, *, use_cache: bool = True) -> str:
        self.urls.append(url)
        return str(self.payload)


def _read(plat: str, payload: Any, listing: str) -> list[Any]:
    cl = FakeClient(payload)
    postings = READERS[plat].read(cl, C, listing)  # type: ignore[arg-type]
    assert cl.urls[0] == listing
    return postings


def test_greenhouse() -> None:
    (o,) = _read(
        "greenhouse",
        {
            "jobs": [
                {
                    "title": "Data Engineer",
                    "absolute_url": "https://g/1",
                    "location": {"name": "Remote - Spain"},
                    "updated_at": "2026-09-10T10:00:00Z",
                    "content": "<p>Python &amp; SQL</p>",
                }
            ]
        },
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
    )
    assert (o.title, o.url, o.location, o.published) == (
        "Data Engineer",
        "https://g/1",
        "Remote - Spain",
        "2026-09-10",
    )
    assert "Python" in o.description and "<p>" not in o.description


def test_ashby_gives_the_literal_form() -> None:
    (o,) = _read(
        "ashby",
        {
            "jobs": [
                {
                    "title": "Senior Mobile Engineer",
                    "jobUrl": "https://jobs.ashbyhq.com/yazio/e904",
                    "applyUrl": "https://jobs.ashbyhq.com/yazio/e904/application",
                    "location": "Erfurt",
                    "publishedAt": "2026-09-01T00:00:00Z",
                    "descriptionHtml": "<p>Flutter</p>",
                }
            ]
        },
        "https://api.ashbyhq.com/posting-api/job-board/yazio",
    )
    assert o.form_url == "https://jobs.ashbyhq.com/yazio/e904/application"


def test_teamtailor_with_custom_domain() -> None:
    rss = (
        "<rss><channel><item><title>Software Development Engineer</title>"
        "<description>&lt;p&gt;Somos &lt;strong&gt;LETMINO&lt;/strong&gt;&lt;/p&gt;"
        "</description><pubDate>Mon, 21 Sep 2026 10:00:00 +0200</pubDate>"
        "<link>https://careers.letmino.ai/jobs/8202448-software-development-engineer</link>"
        "</item></channel></rss>"
    )
    (o,) = _read("teamtailor", rss, "https://careers.letmino.ai/jobs.rss")
    assert (o.title, o.published, o.description) == (
        "Software Development Engineer",
        "2026-09-21",
        "Somos LETMINO",
    )
    assert o.form_url == ""  # Teamtailor does not give the literal form


def test_bizneo() -> None:
    html = (
        '<a class="job-card" href="https://unete-al-equipo.redegal.com/jobs/geo-seo-consultant">'
        '<div class="content"><div class="info"><div class="title">GEO &amp; SEO Consultant'
        '</div><div class="details"><span>Marketing</span> <span>Madrid</span> '
        "<span>Híbrido</span></div></div></div></a>"
    )
    (o,) = _read("bizneo", html, "https://unete-al-equipo.redegal.com/jobs")
    assert (o.title, o.url, o.location) == (
        "GEO & SEO Consultant",
        "https://unete-al-equipo.redegal.com/jobs/geo-seo-consultant",
        "Marketing Madrid Híbrido",
    )


def test_viterbit() -> None:
    html = (
        '<div class="kt-widget4__info"><a class="kt-widget4__username vb-job-title" '
        'href="/ingeniero-de-procesos-proyectos-0t0DbTrAjROJ/"> Ingeniero de Procesos/proyectos'
        ' </a><div style="display: flex"><p class="kt-widget4__text"><i class="la la-tag"></i>'
        ' No IT </p><p class="kt-widget4__text ml-3"><i class="la la-map-marker"></i> Barcelona'
        " </p></div></div>"
        '<a class="btn btn-label-linkedin" href="https://www.linkedin.com/company/x/"></a>'
    )
    (o,) = _read("viterbit", html, "https://it-partner-espana.viterbit.site/")
    assert (o.title, o.url) == (
        "Ingeniero de Procesos/proyectos",
        "https://it-partner-espana.viterbit.site/ingeniero-de-procesos-proyectos-0t0DbTrAjROJ/",
    )


def test_hiringroom_ignores_buttons_without_data() -> None:
    html = (
        '<a href="https://hiringroom.com/jobs/get_vacancy/67ae/candidates/new">Subir CV</a>'
        '<a class="text-decoration-none" href="/jobs/get_vacancy/6aa3f018"><div class="card">'
        '<h4 class="name__vacancy"> Customer Success </h4><p class="card-text"><span>'
        "Buenos Aires, Argentina</span></p></div></a>"
        '<a href="/jobs/get_vacancy/6aa3f018">Postularse</a>'
    )
    (o,) = _read("hiringroom", html, "https://managementenred.hiringroom.com/jobs")
    assert (o.title, o.url, o.location) == (
        "Customer Success",
        "https://managementenred.hiringroom.com/jobs/get_vacancy/6aa3f018",
        "Buenos Aires, Argentina",
    )


def test_factorial_leaves_the_team_out_of_the_location() -> None:
    row = (
        "<li class='job-offer-item' data-job-postings-url='https://g.factorial.es/job_posting/"
        "{u}'><span><div class='factorial__headingFontFamily'> {t} </div></span>"
        "<div class='flex-grow'><div> {e} </div></div>"
        "<div class='flex-grow'><div> Híbrido </div></div><a>Inscríbete ahora</a></li>"
    )
    html = row.format(
        u="uxv-314407", t="UxV and Robotics Engineer", e="AREA COMUNICACIONES"
    ) + row.format(u="quantum-304776", t="Quantum Sensing Engineer", e="")
    a, b = _read("factorial", html, "https://g.factorial.es/")
    assert (a.title, a.url, a.location) == (
        "UxV and Robotics Engineer",
        "https://g.factorial.es/job_posting/uxv-314407",
        "Híbrido",
    )
    assert (b.title, b.location) == ("Quantum Sensing Engineer", "Híbrido")


def test_factorial_description_from_the_marked_block() -> None:
    from harvest.sources.ats import page_text

    html = (
        "<html><body><nav>Ofertas de trabajo</nav><h1>Big Data Engineer</h1>"
        "<div class='styledText'><p>Qué harás</p><ul><li> PySpark, <b>Kafka</b> </li></ul>"
        "</div><footer>Aviso legal</footer></body></html>"
    )
    assert READERS["factorial"].description_on_page
    assert page_text(html, READERS["factorial"].description_selector) == (
        "Qué harás\nPySpark, Kafka"
    )
    assert page_text(html, ".no-existe") == "Big Data Engineer Qué harás PySpark, Kafka"


def test_personio() -> None:
    xml = (
        "<workzag-jobs><position><id>2709570</id><name>Machine Learning Engineer</name>"
        "<office>España (Remote)</office><createdAt>2026-09-10T08:00:00+00:00</createdAt>"
        "<jobDescriptions><jobDescription><name>Tareas</name><value>&lt;p&gt;Modelos"
        "&lt;/p&gt;</value></jobDescription></jobDescriptions></position></workzag-jobs>"
    )
    (o,) = _read("personio", xml, "https://improving.jobs.personio.com/xml")
    assert (o.url, o.published, o.description) == (
        "https://improving.jobs.personio.com/job/2709570",
        "2026-09-10",
        "Modelos",
    )


def test_from_any_url_to_the_listing() -> None:
    u = {p: READERS[p].from_url for p in READERS}
    assert (
        u["teamtailor"]("https://careers.letmino.ai/jobs/8202448-x?utm_source=LinkedIn")
        == "https://careers.letmino.ai/jobs.rss"
    )
    assert u["teamtailor"]("https://images.teamtailor-cdn.com/x.png") is None  # a CDN is not
    assert u["bizneo"]("https://assets.bizneo.com/vite/x.js") is None  # the board
    assert (
        u["bizneo"]("https://unete-al-equipo.redegal.com/jobs/x?displayed_form=true")
        == "https://unete-al-equipo.redegal.com/jobs"
    )
    assert (
        u["ashby"]("https://jobs.ashbyhq.com/yazio/embed")
        == "https://api.ashbyhq.com/posting-api/job-board/yazio"
    )
    assert u["hiringroom"]("https://hiringroom.com/jobs/get_vacancy/1/candidates/new") is None
    assert (
        u["hiringroom"]("https://managementenred.hiringroom.com/jobs/get_vacancy/1")
        == "https://managementenred.hiringroom.com/jobs"
    )
    assert (
        u["workday"]("https://acme.wd5.myworkdayjobs.com/es-ES/Careers/job/1")
        == "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"
    )
    assert listing_from_slug("lever", "acme") == "https://api.lever.co/v0/postings/acme?mode=json"
    assert listing_from_slug("inventado", "acme") is None


def test_form_only_if_the_link_is_literal() -> None:
    posting = "https://it-partner-espana.viterbit.site/desarrollador-o2Pfnho19pUi/"
    with_link = '<a href="/desarrollador-o2Pfnho19pUi/apply/">Inscribirme</a>'
    form = READERS["viterbit"].form
    assert form is not None
    assert form(posting, with_link) == posting + "apply/"
    assert form(posting, '<a href="/otra-oferta/apply/">x</a>') == ""
    personio = READERS["personio"].form
    assert personio is not None
    assert (
        personio(
            "https://improving.jobs.personio.com/job/2709570",
            '<a href="/job/2709570/apply">Solicitar</a>',
        )
        == "https://improving.jobs.personio.com/job/2709570/apply"
    )
    assert READERS["bizneo"].form is None  # no literal link: not inferred


def test_ago_only_what_is_a_date() -> None:
    from datetime import datetime

    from harvest.sources.ats import ago

    read_at = datetime(2026, 9, 28, 4, 30)
    assert ago("Inscribirme hace 12 días 3 Años", read_at) == "2026-09-16"
    assert ago("hace 17 horas", read_at) == "2026-09-27"  # at 4:30, 17 hours ago is yesterday
    assert ago("hace 2 semanas", read_at) == "2026-09-14"
    assert ago("hace 1 día", read_at) == "2026-09-27"
    assert ago("hace 1 mes", read_at) == ""  # between 30 and 59 days: not a date
    assert ago("Remoto Descripción: fundada hace 5 días", read_at, until="Descripción") == ""
