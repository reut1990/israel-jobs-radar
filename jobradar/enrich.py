"""Fill in what a source's job list leaves out, from each job's own page.

Some lists have no publish date (Workday says only "Posted 30+ Days Ago", careers
pages and BambooHR give none) or no description (Workday, SmartRecruiters,
BambooHR, links found on careers pages). For those jobs the job's own page is
opened once to read them. The store remembers which jobs were checked
(details_checked), so after the first runs only new jobs cost a request.
"""
from __future__ import annotations

import asyncio

from .http import FetchError, Http
from .models import Job
from .sources import REGISTRY, Source
from .storage import JobStore

MAX_PER_RUN = 800   # spreads the first backlog over a few runs
TIMEOUT = 25


def reads_job_pages(source: str) -> bool:
    """Whether this source has its own details() (the others use Source.details, which gives nothing)."""
    src = REGISTRY.get(source)
    return src is not None and type(src).details is not Source.details


def needs_details(job: Job, store: JobStore) -> bool:
    if (job.posted_at and job.description) or not reads_job_pages(job.source):
        return False
    row = store.row_for_url(job.url)
    if not row:
        return True
    if row.get("details_checked"):
        return False
    has_date = bool(job.posted_at or row["posted_at"])
    has_text = bool(job.description or row.get("summary") or row.get("skills"))
    return not (has_date and has_text)


async def add_details(jobs: list[Job], store: JobStore, concurrency: int = 40) -> set[str]:
    """Fill posted_at and description from job pages. Returns the URLs that were checked."""
    todo = [j for j in jobs if needs_details(j, store)]
    todo.sort(key=lambda j: store.row_for_url(j.url) is not None)   # jobs new to the store first
    todo = todo[:MAX_PER_RUN]
    checked: set[str] = set()
    if not todo:
        return checked
    async with Http(per_host=3, total=concurrency) as http:
        async def one(job: Job) -> None:
            try:
                date, text = await asyncio.wait_for(REGISTRY[job.source].details(job, http), TIMEOUT)
                job.posted_at = job.posted_at or date or ""
                job.description = job.description or text or ""
                checked.add(job.url)
            except (FetchError, asyncio.TimeoutError):
                pass   # try again next run
            except Exception:  # noqa: BLE001 - a bad page must not stop the run
                checked.add(job.url)
        await asyncio.gather(*(one(j) for j in todo))
    return checked
