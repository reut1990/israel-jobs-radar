"""Jobs listed in the Israeli Tech Map (github.com/mluggy/techmap, jobs/*.csv).

The Tech Map republishes Comeet and LinkedIn jobs of Israeli companies with the city in
Hebrew. Most of them are also read straight from Comeet, so this source mainly
fills gaps (boards the company list did not find) and is a good check that
deduplication works: the same position must not be stored twice.
"""
from __future__ import annotations

import csv
import glob
import os
from urllib.parse import urlparse, urlunparse

from ..models import Job


def _clean_url(url: str) -> str:
    u = urlparse(url)
    return urlunparse(u._replace(query=""))


def read_techmap_jobs(techmap_dir: str) -> list[Job]:
    jobs: list[Job] = []
    for path in sorted(glob.glob(os.path.join(techmap_dir, "jobs", "*.csv"))):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                title, url = (row.get("title") or "").strip(), (row.get("url") or "").strip()
                if not title or not url:
                    continue
                jobs.append(Job(
                    title=title,
                    company=(row.get("company") or "").strip(),
                    location=join_city(row.get("city") or ""),
                    url=_clean_url(url),
                    source="techmap",
                    department=os.path.splitext(os.path.basename(path))[0],
                    # The Tech Map's own date for the job (it has watched these boards for
                    # years, so this is close to when the job was published).
                    posted_at=(row.get("updated") or "")[:10],
                ))
    return jobs


def join_city(city: str) -> str:
    city = city.strip()
    return f"{city}, ישראל" if city else "ישראל"
