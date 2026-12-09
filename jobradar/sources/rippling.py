"""Rippling ATS public board API: api.rippling.com/platform/api/ats/v1/board/{slug}/jobs"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, join, register


@register
class Rippling(Source):
    ats = "rippling"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://api.rippling.com/platform/api/ats/v1/board/{board.slug}/jobs")
        if not isinstance(data, list):
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data]

    def parse(self, j: dict, board: Board) -> Job:
        wl = j.get("workLocation") or {}
        locs = [loc.get("label") or loc.get("name") or "" for loc in j.get("workLocations") or []
                if isinstance(loc, dict)]
        return Job(
            title=j.get("name", ""),
            company=board.company,
            location=join(wl.get("label") if isinstance(wl, dict) else "", *locs),
            url=j.get("url", ""),
            source=self.ats,
            source_id=str(j.get("uuid", "")),
            department=(j.get("department") or {}).get("label", "") if isinstance(j.get("department"), dict) else "",
        )
