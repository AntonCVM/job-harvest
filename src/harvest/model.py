from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field


def slugify(text: str) -> str:
    """Lowercase, no accents, only [a-z0-9-]. Same rule as captura-oferta.sh."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:45]


@dataclass
class Company:
    name: str
    web: str = ""
    careers_url: str = ""
    ats: str = ""  # greenhouse | lever | ashby | ... | "" (generic page)
    ats_slug: str = ""  # the board's identifier inside the ATS
    ats_site: str = ""  # workday only: name of the "site"
    province: str = ""
    size: str = ""
    employees: str = ""
    activities: list[str] = field(default_factory=list)
    source: str = ""  # manual | mapatic
    note: str = ""

    @property
    def slug(self) -> str:
        return slugify(self.name)


@dataclass
class Posting:
    company: Company
    title: str
    url: str
    location: str = ""
    published: str = ""  # YYYY-MM-DD if known
    description: str = ""
    source: str = ""  # ATS name, "page" or "linkedin"
    # Only the sources that have the fields below fill them in (today: linkedin).
    id: str = ""  # stable identity, e.g. "linkedin:4462792015"; without it the url is used
    modality: str = ""  # En remoto | Híbrido | Presencial
    employment: str = ""  # Jornada completa, ...
    expires: str = ""  # YYYY-MM-DD
    applies: str = ""  # "Más de 100 solicitudes", as the site says it
    recruiter: str = ""  # "Name · role"
    recruiter_url: str = ""
    apply_url: str = ""  # external URL (the company's ATS) if it is not Easy Apply
    # URL of the application form, only if the source gives it literally (the API, a link on the
    # posting's page). A rule inferred from other postings does not count: it is left empty.
    form_url: str = ""
    ats_name: str = ""  # ATS name according to the site
    company_url: str = ""  # the company's page on the site
    reposted_from: str = ""  # id of the original posting if this is a repost

    @property
    def key(self) -> str:
        return self.id or self.url


def fingerprint(o: Posting) -> str:
    """Hash of the description text without any whitespace: the same posting captured from
    different layouts differs only in line breaks and spaces, and that is not a change."""
    return hashlib.sha256(re.sub(r"\s+", "", o.description).encode()).hexdigest()[:16]
