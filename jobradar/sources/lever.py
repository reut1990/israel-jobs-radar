"""Lever public postings API: api.lever.co/v0/postings/{slug}?mode=json (EU boards on api.eu.lever.co)"""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Lever(Source):
    ats = "lever"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        hosts = ["api.eu.lever.co", "api.lever.co"] if ".eu." in board.board_url else ["api.lever.co", "api.eu.lever.co"]
        for host in hosts:
            try:
                data = await http.get_json(f"https://{host}/v0/postings/{board.slug}?mode=json")
            except FetchError:
                continue
            if isinstance(data, list):
                return [self.parse(j, board) for j in data]
        raise FetchError("no Lever board")

    def parse(self, j: dict, board: Board) -> Job:
        c = j.get("categories") or {}
        return Job(
            title=j.get("text", ""),
            company=board.company,
            location=join(c.get("location"), *(c.get("allLocations") or []),
                          "Israel" if j.get("country") == "IL" else ""),
            url=j.get("hostedUrl", ""),
            source=self.ats,
            source_id=j.get("id", ""),
            posted_at=iso_date(j.get("createdAt")),
            department=c.get("team") or c.get("department") or "",
            description="\n".join([j.get("descriptionPlain") or ""]
                                  + [f"{lst.get('text', '')}\n{lst.get('content', '')}" for lst in j.get("lists") or []]
                                  + [j.get("additionalPlain") or ""]),
        )
