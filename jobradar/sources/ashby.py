"""Ashby public job board API: api.ashbyhq.com/posting-api/job-board/{slug}"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Ashby(Source):
    ats = "ashby"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{board.slug}")
        if not isinstance(data, dict) or "jobs" not in data:
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data["jobs"] if j.get("isListed", True)]

    def parse(self, j: dict, board: Board) -> Job:
        addr = (j.get("address") or {}).get("postalAddress") or {}
        return Job(
            title=j.get("title", ""),
            company=board.company,
            location=join(j.get("location"), *[s.get("location", "") for s in j.get("secondaryLocations") or []],
                          addr.get("addressLocality"), addr.get("addressCountry")),
            url=j.get("jobUrl", ""),
            source=self.ats,
            source_id=j.get("id", ""),
            posted_at=iso_date(j.get("publishedAt")),
            department=j.get("department") or "",
            description=j.get("descriptionHtml") or j.get("descriptionPlain") or "",
        )
