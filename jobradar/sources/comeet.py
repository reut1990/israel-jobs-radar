"""Comeet careers API (the most common job system in Israel).

The API needs the company uid and a public token; both were found by the company
list builder (ats_api_url). If only the board page is known, the token is read
from it, or failing that the positions embedded in the page are used.
"""
from __future__ import annotations

import json
import re

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register

TOKEN_RE = re.compile(r"[\"']?token[\"']?\s*[:=]\s*[\"']([0-9A-Fa-f]{12,})[\"']")
EMBEDDED_RE = re.compile(r"COMPANY_POSITIONS_DATA\s*=\s*(\[.*?\])\s*;", re.S)


@register
class Comeet(Source):
    ats = "comeet"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        if "careers-api" in board.api_url and "token=" in board.api_url:
            return self.parse_all(await http.get_json(board.api_url + "&details=true"), board)
        if not board.board_url:
            raise FetchError("no Comeet board")
        html, _ = await http.get_text(board.board_url)
        uid = board.slug.split("/")[-1]
        tok = TOKEN_RE.search(html)
        if tok:
            url = f"https://www.comeet.co/careers-api/2.0/company/{uid}/positions?token={tok.group(1)}"
            return self.parse_all(await http.get_json(url + "&details=true"), board)
        m = EMBEDDED_RE.search(html)
        if m:
            return self.parse_all(json.loads(m.group(1)), board)
        raise FetchError("no Comeet token or positions on board page")

    def parse_all(self, data, board: Board) -> list[Job]:
        if not isinstance(data, list):
            raise FetchError("unexpected response")
        return [self.parse(p, board) for p in data]

    def parse(self, p: dict, board: Board) -> Job:
        loc = p.get("location") or {}
        return Job(
            title=p.get("name", ""),
            company=board.company,
            location=join(loc.get("name"), loc.get("city"), "Israel" if loc.get("country") == "IL" else loc.get("country")),
            url=p.get("url_comeet_hosted_page") or p.get("url_active_page") or p.get("position_url") or "",
            source=self.ats,
            source_id=p.get("uid", ""),
            posted_at=iso_date(p.get("time_updated")),
            department=p.get("department") or "",
            description="\n".join(f"<h3>{d.get('name', '')}</h3>{d.get('value') or ''}"
                                  for d in p.get("details") or [] if isinstance(d, dict)),
        )
