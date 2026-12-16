"""SmartRecruiters public postings API, asked for Israeli jobs only (country=il)."""
from __future__ import annotations

from ..http import FetchError, Http
from ..models import Board, Job
from .base import Source, iso_date, join, register


@register
class SmartRecruiters(Source):
    ats = "smartrecruiters"
    page = 100

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        url = f"https://api.smartrecruiters.com/v1/companies/{board.slug}/postings"
        jobs: list[Job] = []
        offset = 0
        while True:
            data = await http.get_json(url, params={"country": "il", "limit": self.page, "offset": offset})
            if not isinstance(data, dict) or "content" not in data:
                raise FetchError("unexpected response")
            jobs += [self.parse(j, board) for j in data["content"]]
            offset += self.page
            if offset >= (data.get("totalFound") or 0) or not data["content"] or offset >= 2000:
                return jobs

    def parse(self, j: dict, board: Board) -> Job:
        loc = j.get("location") or {}
        country = "Israel" if (loc.get("country") or "").lower() == "il" else loc.get("country", "")
        return Job(
            title=j.get("name", ""),
            company=(j.get("company") or {}).get("name") or board.company,
            location=join(loc.get("city"), loc.get("region"), country),
            url=f"https://jobs.smartrecruiters.com/{board.slug}/{j.get('id', '')}",
            source=self.ats,
            source_id=str(j.get("id", "")),
            posted_at=iso_date(j.get("releasedDate")),
            department=(j.get("department") or {}).get("label", ""),
        )

    async def details(self, job: Job, http: Http) -> tuple[str, str]:
        """The posting's own record has the job ad text (the list has only titles)."""
        slug = job.url.rstrip("/").split("/")[-2]
        data = await http.get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{job.source_id}")
        sections = ((data or {}).get("jobAd") or {}).get("sections") or {}
        parts = [f"<h3>{sec.get('title', '')}</h3>{sec.get('text', '')}"
                 for key, sec in sections.items() if key != "companyDescription" and isinstance(sec, dict)]
        return iso_date((data or {}).get("releasedDate")), "\n".join(parts)
