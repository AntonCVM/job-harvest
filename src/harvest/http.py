"""An HTTP client with an optional on-disk cache and a pause between requests.

The cache exists so as not to download 286 company pages again every time the parser changes.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import httpx

from .config import DATA, Http


class Client:
    def __init__(self, cfg: Http, cache: Path | None = None) -> None:
        self.cfg = cfg
        self.cache = cache
        self._last = 0.0
        self._http = httpx.Client(
            headers={"User-Agent": cfg.user_agent, "Accept-Language": "es,gl,en"},
            timeout=cfg.timeout,
            follow_redirects=True,
        )

    def _pause(self) -> None:
        wait = self.cfg.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def get_text(self, url: str, *, use_cache: bool = True) -> str:
        key = None
        if self.cache and use_cache:
            key = self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".html")
            if key.exists():
                return key.read_text(errors="replace")
        self._pause()
        r = self._http.get(url)
        r.raise_for_status()
        if key:
            key.parent.mkdir(parents=True, exist_ok=True)
            key.write_text(r.text)
        return r.text

    def get_page(self, url: str) -> tuple[str, str]:
        """(final URL after redirects, HTML). No cache: today's page is what is wanted."""
        self._pause()
        r = self._http.get(url)
        r.raise_for_status()
        return str(r.url), r.text

    def get_json(self, url: str) -> object:
        self._pause()
        r = self._http.get(url, headers={"Accept": "application/json"})
        r.raise_for_status()
        return r.json()

    def post_json(self, url: str, body: object) -> object:
        self._pause()
        r = self._http.post(url, json=body, headers={"Accept": "application/json"})
        r.raise_for_status()
        return r.json()


def cache_dir(name: str) -> Path:
    return DATA / "cache" / name
