"""One shared HTTP client: connection pooling, per-host limits, retries."""
from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import httpx

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
API_UA = "israel-jobs-radar/0.2 (+https://github.com/reut1990/israel-jobs-radar)"


class FetchError(Exception):
    """A board could not be read (network error, blocked, gone)."""


class Http:
    def __init__(self, per_host: int = 8, total: int = 150, timeout: float = 20.0):
        self.per_host = per_host
        self._hosts: dict[str, asyncio.Semaphore] = {}
        self._total = asyncio.Semaphore(total)
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=8.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=total + 20, max_keepalive_connections=60),
            headers={"Accept-Language": "en-US,en;q=0.9,he;q=0.8"},
        )

    async def __aenter__(self) -> "Http":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.client.aclose()

    def _sem(self, url: str) -> asyncio.Semaphore:
        host = urlparse(url).netloc
        if host not in self._hosts:
            self._hosts[host] = asyncio.Semaphore(self.per_host)
        return self._hosts[host]

    async def request(self, method: str, url: str, *, browser: bool = False, tries: int = 3,
                      **kw) -> httpx.Response:
        headers = {"User-Agent": BROWSER_UA if browser else API_UA, **kw.pop("headers", {})}
        last: Exception | None = None
        for attempt in range(tries):
            async with self._total, self._sem(url):
                try:
                    r = await self.client.request(method, url, headers=headers, **kw)
                except httpx.HTTPError as e:
                    last = e
                    r = None
            if r is not None:
                if r.status_code == 429 or r.status_code >= 500:
                    last = FetchError(f"HTTP {r.status_code}")
                else:
                    return r
            await asyncio.sleep(1.5 * (attempt + 1))
        raise FetchError(f"{type(last).__name__}: {last}" if last else "failed")

    async def get_json(self, url: str, **kw):
        r = await self.request("GET", url, **kw)
        if r.status_code != 200:
            raise FetchError(f"HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as e:
            raise FetchError("not JSON") from e

    async def post_json(self, url: str, body: dict, **kw):
        r = await self.request("POST", url, json=body, **kw)
        if r.status_code != 200:
            raise FetchError(f"HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as e:
            raise FetchError("not JSON") from e

    async def get_text(self, url: str, **kw) -> tuple[str, str]:
        """(body, final url). Raises FetchError on 4xx/5xx."""
        r = await self.request("GET", url, browser=True, **kw)
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}")
        return r.text[:3_000_000], str(r.url)
