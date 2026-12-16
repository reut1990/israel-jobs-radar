"""BambooHR careers list: {slug}.bamboohr.com/careers/list"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class BambooHR(Source):
    ats = "bamboohr"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://{board.slug}.bamboohr.com/careers/list")
        if not isinstance(data, dict) or "result" not in data:
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data["result"]]

    def parse(self, j: dict, board: Board) -> Job:
        loc = j.get("location") or {}
        ats_loc = j.get("atsLocation") or {}
        return Job(
            title=j.get("jobOpeningName", ""),
            company=board.company,
            location=join(loc.get("city"), loc.get("state"), loc.get("country"),
                          ats_loc.get("city"), ats_loc.get("country")),
            url=f"https://{board.slug}.bamboohr.com/careers/{j.get('id', '')}",
            source=self.ats,
            source_id=str(j.get("id", "")),
            department=j.get("departmentLabel") or "",
        )

    async def details(self, job: Job, http: Http) -> tuple[str, str]:
        data = await http.get_json(job.url.rstrip("/") + "/detail")
        opening = ((data or {}).get("result") or {}).get("jobOpening") or {}
        return iso_date(opening.get("datePosted")), opening.get("description") or ""
