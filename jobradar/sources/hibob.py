"""HiBob careers sites: {slug}.careers.hibob.com/api/job-ad"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class HiBob(Source):
    ats = "hibob"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://{board.slug}.careers.hibob.com/api/job-ad",
                                   headers={"Companyidentifier": board.slug})
        ads = data.get("jobAdDetails") if isinstance(data, dict) else data
        if not isinstance(ads, list):
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in ads]

    def parse(self, j: dict, board: Board) -> Job:
        return Job(
            title=j.get("title", ""),
            company=board.company,
            location=join(j.get("site"), j.get("country"), j.get("city")),
            url=f"https://{board.slug}.careers.hibob.com/jobs/{j.get('id', '')}",
            source=self.ats,
            source_id=str(j.get("id", "")),
            posted_at=iso_date(j.get("publishedAt")),
            department=j.get("department") or "",
        )
