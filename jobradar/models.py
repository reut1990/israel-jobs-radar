"""Shared data types used by every part of the collector."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Board:
    """One place to read a company's jobs from: an ATS board or a careers page."""

    ats: str            # "greenhouse", "comeet", ..., "careers-page"
    slug: str           # board id inside the ATS (or the careers page URL)
    company: str        # company name shown on the job board
    board_url: str = ""
    api_url: str = ""
    company_size: str = ""
    website: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.ats, self.slug.lower())


@dataclass
class Job:
    """One open job as read from one source."""

    title: str
    company: str
    location: str        # as the source wrote it
    url: str
    source: str          # ats name, "careers-page" or "techmap"
    source_id: str = ""  # the job's id inside its source, when it has one
    posted_at: str = ""  # ISO date the source says it was published, if it says
    department: str = ""
    city: str = ""       # canonical Israeli city (filled in by locations.israeli_city)
    description: str = ""   # full text or HTML as the source gives it (not stored)
    summary: str = ""       # one sentence, from describe.py
    skills: list[str] = field(default_factory=list)


@dataclass
class StoredJob:
    """One row of data/jobs.csv: a job after deduplication, with its history."""

    key: str
    title: str
    company: str
    location: str
    city: str
    url: str
    sources: list[str] = field(default_factory=list)
    other_urls: list[str] = field(default_factory=list)
    department: str = ""
    posted_at: str = ""
    first_seen: str = ""
    last_seen: str = ""
    status: str = "open"   # "open" or "closed"
    closed_at: str = ""
    summary: str = ""
    skills: list[str] = field(default_factory=list)
