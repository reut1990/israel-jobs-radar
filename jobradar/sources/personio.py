"""Personio public XML feed: {slug}.jobs.personio.de/xml"""
from __future__ import annotations

import xml.etree.ElementTree as ET

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class Personio(Source):
    ats = "personio"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        for tld in ("de", "com"):
            r = await http.request("GET", f"https://{board.slug}.jobs.personio.{tld}/xml")
            if r.status_code == 200 and "<workzag-jobs" in r.text:
                return self.parse_xml(r.text, board, tld)
        raise FetchError("no Personio feed")

    def parse_xml(self, text: str, board: Board, tld: str = "de") -> list[Job]:
        root = ET.fromstring(text)
        jobs = []
        for p in root.iter("position"):
            pid = p.findtext("id", "")
            offices = [o.text or "" for o in p.iter("office")]
            jobs.append(Job(
                title=p.findtext("name", ""),
                company=board.company,
                location=join(*offices),
                url=f"https://{board.slug}.jobs.personio.{tld}/job/{pid}",
                source=self.ats,
                source_id=pid,
                posted_at=iso_date(p.findtext("createdAt", "")),
                department=p.findtext("department", ""),
                description="\n".join(f"<h3>{d.findtext('name', '')}</h3>{d.findtext('value', '')}"
                                      for d in p.iter("jobDescription")),
            ))
        return jobs
