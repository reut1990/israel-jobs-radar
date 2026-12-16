"""Greenhouse public job board API: boards-api.greenhouse.io/v1/boards/{slug}/jobs"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Greenhouse(Source):
    ats = "greenhouse"
    api = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(self.api.format(slug=board.slug))
        if not isinstance(data, dict) or "jobs" not in data:
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data["jobs"]]

    def parse(self, j: dict, board: Board) -> Job:
        offices = [o.get("location") or o.get("name") or "" for o in j.get("offices") or []]
        return Job(
            title=j.get("title", ""),
            company=j.get("company_name") or board.company,
            location=join((j.get("location") or {}).get("name"), *offices),
            url=j.get("absolute_url", ""),
            source=self.ats,
            source_id=str(j.get("id", "")),
            posted_at=iso_date(j.get("first_published")),
            description=j.get("content") or "",
            department=", ".join(d.get("name", "") for d in j.get("departments") or [] if d.get("name")),
        )
