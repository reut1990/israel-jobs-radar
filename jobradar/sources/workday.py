"""Workday career sites (used by most large multinationals with Israeli offices).

Workday has no public API key, but every career site has a JSON endpoint. The
collector asks it for jobs located in Israel using the site's own location
filters, and falls back to a text search for "Israel". Jobs listed as "N
Locations" are opened one by one to read all their locations.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone

from ..http import FetchError, Http
from ..locations import is_israel
from ..models import Board, Job
from .base import Source, iso_date, join, register

PAGE = 20
MAX_JOBS = 1000


def _israel_facets(facets: list) -> dict[str, list[str]]:
    """Location filter values on this site that point at Israel."""
    found: dict[str, list[str]] = {}

    def walk(param: str, values: list) -> None:
        for v in values or []:
            p = v.get("facetParameter") or param
            if "values" in v:
                walk(p, v["values"])
            elif ("loc" in p.lower() or "country" in p.lower()) and is_israel(v.get("descriptor", "")):
                found.setdefault(p, []).append(v.get("id"))

    for f in facets or []:
        walk(f.get("facetParameter", ""), f.get("values", []))
    # A country filter is enough on its own; city filters only if there is none.
    countries = {p: ids for p, ids in found.items() if "country" in p.lower()}
    return countries or found


def posted_date(posted_on: str, today: datetime | None = None) -> str:
    """Workday says "Posted Today", "Posted Yesterday", "Posted 3 Days Ago" or "Posted 30+ Days Ago"."""
    today = today or datetime.now(timezone.utc)
    text = (posted_on or "").lower()
    if "today" in text:
        days = 0
    elif "yesterday" in text:
        days = 1
    else:
        m = re.search(r"(\d+)\s*\+?\s*days?", text)
        if not m or "+" in text:
            return ""
        days = int(m.group(1))
    return (today - timedelta(days=days)).strftime("%Y-%m-%d")


@register
class Workday(Source):
    ats = "workday"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        tenant, wd, site = board.slug.split("/")
        base = f"https://{tenant}.{wd}.myworkdayjobs.com"
        api = f"{base}/wday/cxs/{tenant}/{site}"
        first = await http.post_json(f"{api}/jobs", {"limit": 1, "offset": 0, "searchText": "", "appliedFacets": {}})
        if not isinstance(first, dict):
            raise FetchError("unexpected response")
        facets = _israel_facets(first.get("facets", []))
        body = {"appliedFacets": facets, "searchText": ""} if facets else {"appliedFacets": {}, "searchText": "Israel"}

        postings: list[dict] = []
        offset, total = 0, None
        while total is None or offset < min(total, MAX_JOBS):
            data = await http.post_json(f"{api}/jobs", {**body, "limit": PAGE, "offset": offset})
            batch = data.get("jobPostings") or []
            if total is None:
                total = data.get("total") or 0
            postings += batch
            offset += PAGE
            if not batch:
                break

        async def one(p: dict) -> Job:
            loc = p.get("locationsText", "")
            if "location" in loc.lower():   # "3 Locations": open the job to read them
                try:
                    r = await http.request("GET", f"{api}{p['externalPath']}")
                    info = r.json().get("jobPostingInfo", {})
                    loc = join(info.get("location"), *(info.get("additionalLocations") or []))
                except Exception:  # noqa: BLE001 - keep the job without details
                    pass
            if facets and not is_israel(loc):
                loc = join(loc, "Israel")   # the site's own filter said it is in Israel
            return Job(
                title=p.get("title", ""),
                company=board.company,
                location=loc,
                url=f"{base}/{site}{p.get('externalPath', '')}",
                source=self.ats,
                source_id=(p.get("bulletFields") or [""])[0] or p.get("externalPath", ""),
                posted_at=posted_date(p.get("postedOn", "")),
            )

        return list(await asyncio.gather(*(one(p) for p in postings)))

    async def details(self, job: Job, http: Http) -> tuple[str, str]:
        """The job's own page has its start (publish) date and its description."""
        m = re.match(r"https://([^.]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)(/job/.+)", job.url)
        if not m:
            return "", ""
        tenant, wd, site, path = m.groups()
        data = await http.get_json(f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{path}")
        info = data.get("jobPostingInfo") or {}
        return iso_date(info.get("startDate")), info.get("jobDescription") or ""
