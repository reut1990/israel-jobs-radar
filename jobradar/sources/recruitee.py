"""Recruitee public offers API: {slug}.recruitee.com/api/offers/"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Recruitee(Source):
    ats = "recruitee"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://{board.slug}.recruitee.com/api/offers/")
        if not isinstance(data, dict) or "offers" not in data:
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data["offers"] if j.get("status", "published") == "published"]

    def parse(self, j: dict, board: Board) -> Job:
        extra = [join(loc.get("city"), loc.get("country")) for loc in j.get("locations") or []]
        return Job(
            title=j.get("title", ""),
            company=board.company,
            location=join(j.get("location"), j.get("city"), j.get("country"), *extra),
            url=j.get("careers_url", ""),
            source=self.ats,
            source_id=str(j.get("id", "")),
            posted_at=iso_date(j.get("published_at")),
            department=j.get("department") or "",
            description="\n".join(j.get(k) or "" for k in ("description", "requirements")),
        )
