"""Workable public widget API: apply.workable.com/api/v1/widget/accounts/{slug}"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Workable(Source):
    ats = "workable"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{board.slug}?details=true")
        if not isinstance(data, dict) or "jobs" not in data:
            raise FetchError("unexpected response")
        return [self.parse(j, board) for j in data["jobs"]]

    def parse(self, j: dict, board: Board) -> Job:
        extra = [join(loc.get("city"), loc.get("country")) for loc in j.get("locations") or []]
        return Job(
            title=j.get("title", ""),
            company=board.company,
            location=join(j.get("city"), j.get("state"), j.get("country"), *extra),
            url=j.get("url") or j.get("shortlink") or "",
            source=self.ats,
            source_id=j.get("shortcode", ""),
            posted_at=iso_date(j.get("published_on") or j.get("created_at")),
            department=j.get("department") or "",
            description="\n".join(j.get(k) or "" for k in ("description", "requirements", "benefits")),
        )
