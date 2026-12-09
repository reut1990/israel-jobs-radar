"""Gem job boards (Greenhouse-compatible API): api.gem.com/job_board/v0/{slug}/job_posts/"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import iso_date, join, register
from .greenhouse import Greenhouse


@register
class Gem(Greenhouse):
    ats = "gem"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        data = await http.get_json(f"https://api.gem.com/job_board/v0/{board.slug}/job_posts/")
        if not isinstance(data, list):
            raise FetchError("unexpected response")
        jobs = []
        for j in data:
            job = self.parse(j, board)
            job.company = board.company
            job.location = join(job.location, *[o.get("name", "") for o in j.get("offices") or []])
            job.posted_at = iso_date(j.get("first_published_at")) or job.posted_at
            jobs.append(job)
        return jobs
