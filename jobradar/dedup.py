"""Merge the same job seen on several sources into one record.

Two jobs are the same job when either
  1. they share an id: the same posting URL, or the same ATS position id
     (a Comeet position listed on Comeet and in the Tech Map has the same id), or
  2. they have the same normalised company + title + city, or
  3. one names only "Israel" as its location, and the company + title match exactly
     one job that names a city.

Jobs are grouped with union-find over those keys, and each group becomes one job.
The details shown come from the most reliable source in the group (an ATS API
before the Tech Map list before a scraped careers page).
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from urllib.parse import parse_qs, urlparse

from .locations import israeli_city
from .models import Job

# Lower number = more trusted details.
SOURCE_RANK = {"careers-page": 9, "techmap": 5}

_COMPANY_NOISE = re.compile(
    r"\b(ltd|limited|inc|corp|corporation|co|llc|plc|gmbh|israel|il|technologies|technology|tech|"
    r"group|holdings|solutions|labs|software|systems|r&d|the)\b\.?",
    re.I,
)
_TITLE_NOISE = re.compile(
    r"[\(\[][^\)\]]*\b(hybrid|remote|on[- ]?site|m/f|f/m|m/w|full[- ]time|part[- ]time|temporary|"
    r"maternity|israel|tel aviv|tlv|haifa|herzliya|jerusalem)\b[^\)\]]*[\)\]]",
    re.I,
)
_COMEET_POS = re.compile(r"comeet\.com/jobs/[^/]+/[0-9a-f]{2}\.[0-9a-f]{3}/[^/]*/([0-9a-f]{2}\.[0-9a-f]{3})", re.I)
_GH_ID = re.compile(r"greenhouse\.io/[^/]+/jobs/(\d+)", re.I)
_LEVER_ID = re.compile(r"lever\.co/[^/]+/([0-9a-f-]{36})", re.I)
_ASHBY_ID = re.compile(r"ashbyhq\.com/[^/]+/([0-9a-f-]{36})", re.I)


def norm_text(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^\w֐-׿]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_company(name: str) -> str:
    name = re.sub(r"\(.*?\)", " ", name)
    return norm_text(_COMPANY_NOISE.sub(" ", name)).replace(" ", "")


def norm_title(title: str) -> str:
    t = _TITLE_NOISE.sub(" ", title)
    # "Backend Engineer - Tel Aviv" / "Backend Engineer, Herzliya"
    parts = re.split(r"\s+[-–—|,]\s+|,\s*", t)
    if len(parts) > 1 and israeli_city(parts[-1]) and len(parts[-1]) < 30:
        t = " ".join(parts[:-1])
    t = norm_text(t)
    t = re.sub(r"\b(sr)\b", "senior", t)
    t = re.sub(r"\b(jr)\b", "junior", t)
    return t


def content_key(job: Job) -> str:
    return f"{norm_company(job.company)}|{norm_title(job.title)}|{(job.city or 'Israel').lower()}"


def id_keys(job: Job) -> set[str]:
    """Ids that identify this exact posting, whatever source listed it."""
    keys: set[str] = set()
    if job.source_id:
        keys.add(f"{job.source}:{job.source_id}".lower())
    for url in [job.url]:
        if not url:
            continue
        u = urlparse(url)
        keys.add(("url:" + u.netloc.lower().removeprefix("www.") + u.path.rstrip("/")).lower())
        for rx, name in ((_COMEET_POS, "comeet"), (_GH_ID, "greenhouse"), (_LEVER_ID, "lever"), (_ASHBY_ID, "ashby")):
            m = rx.search(url)
            if m:
                keys.add(f"{name}:{m.group(1)}".lower())
        gh = parse_qs(u.query).get("gh_jid")
        if gh:
            keys.add(f"greenhouse:{gh[0]}")
    return keys


def stable_id(key: str) -> str:
    return hashlib.sha1(key.encode()).hexdigest()[:12]


class _UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, i: int) -> int:
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def rank(job: Job) -> tuple[int, int]:
    return (SOURCE_RANK.get(job.source, 0), 0 if job.city and job.city != "Israel" else 1)


def group_duplicates(jobs: list[Job]) -> list[list[Job]]:
    """Group jobs that are the same posting. The first job of each group is the best one."""
    uf = _UnionFind(len(jobs))
    owner: dict[str, int] = {}

    def link(key: str, i: int) -> None:
        if key in owner:
            uf.union(owner[key], i)
        else:
            owner[key] = i

    by_company_title: dict[str, list[int]] = defaultdict(list)
    for i, job in enumerate(jobs):
        for k in id_keys(job):
            link(k, i)
        link("c:" + content_key(job), i)
        by_company_title[f"{norm_company(job.company)}|{norm_title(job.title)}"].append(i)

    # A job that only says "Israel" joins the single same-titled job that names a city.
    for idx in by_company_title.values():
        cities = {jobs[i].city for i in idx if jobs[i].city not in ("", "Israel")}
        if len(cities) == 1:
            for i in idx:
                uf.union(idx[0], i)

    groups: dict[int, list[Job]] = defaultdict(list)
    for i, job in enumerate(jobs):
        groups[uf.find(i)].append(job)
    return [sorted(g, key=rank) for g in groups.values()]
