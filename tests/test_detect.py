from harvest.detect import careers_candidates, find_ats


def test_find_ats_greenhouse() -> None:
    assert find_ats('<a href="https://boards.greenhouse.io/acme/jobs/1">x</a>') == (
        "greenhouse",
        "acme",
        "",
    )


def test_find_ats_lever_and_workday() -> None:
    assert find_ats("https://jobs.lever.co/acme?x=1")[:2] == ("lever", "acme")
    ats, slug, site = find_ats("https://acme.wd3.myworkdayjobs.com/es-ES/Careers/job/1")
    assert (ats, slug, site) == ("workday", "acme", "Careers")


def test_find_ats_none() -> None:
    assert find_ats("<html>nothing</html>") == ("", "", "")


def test_careers_candidates_relative_links() -> None:
    html = '<a href="/es/trabaja-con-nosotros">Únete</a><a href="/about">About</a>'
    assert careers_candidates("https://x.com", html) == ["https://x.com/es/trabaja-con-nosotros"]
