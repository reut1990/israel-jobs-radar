"""Eightfold career sites: {slug}.eightfold.ai/api/apply/v2/jobs, filtered to Israel."""
from __future__ import annotations

from urllib.parse import urlparse

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Eightfold(Source):
    ats = "eightfold"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        host = urlparse(board.website if "://" in board.website else "https://" + board.website).netloc
        domain = host.removeprefix("www.") or f"{board.slug}.com"
        url = f"https://{board.slug}.eightfold.ai/api/apply/v2/jobs"
        jobs: list[Job] = []
        start = 0
        while True:
            data = await http.get_json(url, params={"domain": domain, "location": "Israel", "start": start, "num": 50})
            if not isinstance(data, dict) or "positions" not in data:
                raise FetchError("unexpected response")
            for p in data["positions"]:
                jobs.append(Job(
                    title=p.get("name", ""),
                    company=board.company,
                    location=join(p.get("location"), *(p.get("locations") or [])),
                    url=p.get("canonicalPositionUrl") or f"https://{board.slug}.eightfold.ai/careers/job/{p.get('id')}",
                    source=self.ats,
                    source_id=str(p.get("id", "")),
                    posted_at=iso_date(p.get("t_create")),
                    department=p.get("department") or "",
                ))
            start += 50
            if not data["positions"] or start >= min(data.get("count") or 0, 1000):
                return jobs
