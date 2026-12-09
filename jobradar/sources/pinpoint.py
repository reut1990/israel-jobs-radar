"""Pinpoint public postings feed: {slug}.pinpointhq.com/postings.json"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Pinpoint(Source):
    ats = "pinpoint"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://{board.slug}.pinpointhq.com/postings.json")
        if not isinstance(data, dict) or "data" not in data:
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data["data"]]

    def parse(self, j: dict, board: Board) -> Job:
        loc = j.get("location") or {}
        return Job(
            title=j.get("title", ""),
            company=board.company,
            location=join(loc.get("name"), loc.get("city"), loc.get("province")),
            url=j.get("url", ""),
            source=self.ats,
            source_id=str(j.get("id", "")),
            posted_at=iso_date(j.get("published_at") or j.get("created_at")),
            department=(j.get("department") or {}).get("name", "") if isinstance(j.get("department"), dict) else "",
        )
