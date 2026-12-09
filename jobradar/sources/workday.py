"""Workday career sites (used by most large multinationals with Israeli offices).

Workday has no public API key, but every career site has a JSON endpoint. The
collector asks it for jobs located in Israel using the site's own location
filters, and falls back to a text search for "Israel". Jobs listed as "N
Locations" are opened one by one to read all their locations.
"""
from __future__ import annotations

import asyncio

from ..http import FetchError, Http
from ..locations import is_israel
from ..models import Board, Job
from .base import Source, join, register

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
            if facets and not is_israel(loc):
                loc = join(loc, "Israel")   # filtered by an Israeli location facet
            elif not facets and not is_israel(loc) and "location" in loc.lower():
                try:
                    info = (await http.request("GET", f"{api}{p['externalPath']}")).json().get("jobPostingInfo", {})
                    loc = join(info.get("location"), *(info.get("additionalLocations") or []), info.get("country", {}).get("descriptor") if isinstance(info.get("country"), dict) else "")
                except Exception:  # noqa: BLE001 - keep the job without details
                    pass
            return Job(
                title=p.get("title", ""),
                company=board.company,
                location=loc,
                url=f"{base}/{site}{p.get('externalPath', '')}",
                source=self.ats,
                source_id=(p.get("bulletFields") or [""])[0] or p.get("externalPath", ""),
            )

        return list(await asyncio.gather(*(one(p) for p in postings)))
