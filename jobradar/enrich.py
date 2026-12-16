"""Fill in publish dates that a source's job list does not give.

Workday lists say only "Posted 30+ Days Ago", careers pages and BambooHR lists have
no date at all. For those jobs the job's own page is opened once to read its
publish date. Each job is checked only once (the store remembers it in
date_checked), so after the first runs only new jobs cost a request.
"""
from __future__ import annotations

import asyncio

from .http import FetchError, Http
from .models import Job
from .sources import REGISTRY, Source
from .storage import JobStore

MAX_PER_RUN = 600   # spreads the first backlog over a few runs
TIMEOUT = 25


def reads_page_dates(source: str) -> bool:
    """Whether this source has its own posted_at (others use Source.posted_at, which gives "")."""
    src = REGISTRY.get(source)
    return src is not None and type(src).posted_at is not Source.posted_at


def needs_date(job: Job, store: JobStore) -> bool:
    if job.posted_at or not reads_page_dates(job.source):
        return False
    row = store.row_for_url(job.url)
    return not (row and (row["posted_at"] or row.get("date_checked")))


async def add_posted_dates(jobs: list[Job], store: JobStore, concurrency: int = 40) -> set[str]:
    """Set posted_at on jobs that need it. Returns the URLs that were checked."""
    todo = [j for j in jobs if needs_date(j, store)][:MAX_PER_RUN]
    checked: set[str] = set()
    if not todo:
        return checked
    async with Http(per_host=3, total=concurrency) as http:
        async def one(job: Job) -> None:
            try:
                job.posted_at = await asyncio.wait_for(REGISTRY[job.source].posted_at(job, http), TIMEOUT) or ""
                checked.add(job.url)
            except (FetchError, asyncio.TimeoutError):
                pass   # try again next run
            except Exception:  # noqa: BLE001 - a bad page must not stop the run
                checked.add(job.url)
        await asyncio.gather(*(one(j) for j in todo))
    return checked
