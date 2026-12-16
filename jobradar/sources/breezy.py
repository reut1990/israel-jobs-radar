"""Breezy HR public JSON feed: {slug}.breezy.hr/json"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Breezy(Source):
    ats = "breezy"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://{board.slug}.breezy.hr/json")
        if not isinstance(data, list):
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data]

    def parse(self, j: dict, board: Board) -> Job:
        loc = j.get("location") or {}
        country = loc.get("country") or {}
        return Job(
            title=j.get("name", ""),
            company=board.company,
            location=join(loc.get("name"), loc.get("city"), country.get("name") if isinstance(country, dict) else ""),
            url=j.get("url", ""),
            source=self.ats,
            source_id=j.get("id", ""),
            posted_at=iso_date(j.get("published_date")),
            department=j.get("department") or "",
            description=j.get("description") or "",
        )
