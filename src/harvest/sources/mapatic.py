"""Mapa TIC Galicia (Clúster TIC): 286 Galician ICT companies with a website and basic data.

Checked on 2026-09-11: the list is in the static HTML (links /es/empresa/<slug>/) and each
company page carries the corporate website, offices, size and number of employees.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from bs4 import BeautifulSoup

from ..http import Client
from ..model import Company

LIST_URL = "https://mapatic.clusterticgalicia.com/es/entidades/"
COMPANY_PAGE_RE = re.compile(r"https://mapatic\.clusterticgalicia\.com/es/empresa/[a-z0-9-]+/")
OWN_HOSTS = (
    "clusterticgalicia",
    "cookiedatabase",
    "google.",
    "facebook",
    "twitter",
    "linkedin",
    "instagram",
    "youtube",
    "wordpress",
    "yoast",
    "schema.org",
    "w3.org",
    "gmpg.org",
    "wp.me",
)


def list_company_pages(client: Client) -> list[str]:
    html = client.get_text(LIST_URL, use_cache=False)
    return sorted(set(COMPANY_PAGE_RE.findall(html)))


def _labelled(soup: BeautifulSoup, label: str) -> list[str]:
    """Values under a <strong>label</strong>: the following sibling <p class="mb-1">."""
    strong = soup.find("strong", string=re.compile(rf"^\s*{re.escape(label)}\s*$"))
    if not strong:
        return []
    block = strong.find_parent("div")
    if not block:
        return []
    return [p.get_text(strip=True) for p in block.find_all("p", class_="mb-1")]


def _pair(soup: BeautifulSoup, label: str) -> str:
    """Value of a label/value pair like "Número de empleados 1.000 - 5.000"."""
    strong = soup.find("strong", string=re.compile(rf"^\s*{re.escape(label)}\s*$"))
    if not strong:
        return ""
    p = strong.find_parent("p")
    nxt = p.find_next_sibling("p") if p else None
    return nxt.get_text(strip=True) if nxt else ""


def parse_company_page(html: str) -> Company:
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    name = re.sub(r"\s*-\s*Cluster TIC Galicia\s*$", "", title).strip()

    web = ""
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if href.startswith("http") and not any(h in href for h in OWN_HOSTS):
            web = href
            break

    activities = [b.get_text(strip=True) for b in soup.select("span.badge")]
    provinces = _labelled(soup, "Sedes en provincias galegas")
    return Company(
        name=name,
        web=web,
        province=", ".join(provinces),
        size=_pair(soup, "Dimensión"),
        employees=_pair(soup, "Número de empleados"),
        activities=activities,
        source="mapatic",
    )


def pull(client: Client) -> Iterator[Company]:
    for url in list_company_pages(client):
        try:
            yield parse_company_page(client.get_text(url))
        except Exception as e:  # noqa: BLE001 — one broken page does not stop the other 285
            print(f"  ! {url}: {e}")
