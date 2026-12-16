"""Read and write data/jobs.csv: every job seen, with when it was first and last seen.

A job keeps its first-seen time for as long as it stays open, across runs. It is
matched to its earlier row by its dedup key or by any of its posting URLs, so a
small change on one source does not make it look new.

Jobs that disappear are marked closed (not deleted) unless their company's
source failed to load in this run. Closed jobs are dropped after KEEP_CLOSED_DAYS.
"""
from __future__ import annotations

import csv
import os
from datetime import datetime, timedelta, timezone

from .dedup import content_key, id_keys, norm_company, stable_id
from .models import Job, StoredJob

FIELDS = ["id", "title", "company", "location", "city", "department", "url", "other_urls", "sources",
          "posted_at", "first_seen", "last_seen", "status", "closed_at", "dedup_key", "details_checked", "summary", "skills"]
KEEP_CLOSED_DAYS = 60
_SEP = " | "


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def _parse(ts: str) -> datetime | None:
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class JobStore:
    def __init__(self, path: str):
        self.path = path
        self.rows: dict[str, dict] = {}   # dedup_key -> row
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    for extra in ("details_checked", "summary", "skills"):
                        row.setdefault(extra, "")
                    row.pop("date_checked", None)   # replaced by details_checked
                    self.rows[row["dedup_key"]] = row

    def row_for_url(self, url: str) -> dict | None:
        """The stored row of a job, found by its posting URL."""
        if not hasattr(self, "_url_idx"):
            self._url_idx = self._index_urls()
        for k in id_keys(Job("", "", "", url, "")):
            if k.startswith("url:") and k in self._url_idx:
                return self.rows.get(self._url_idx[k])
        return None

    def _index_urls(self) -> dict[str, str]:
        idx: dict[str, str] = {}
        for key, row in self.rows.items():
            for url in [row["url"]] + [u for u in row["other_urls"].split(_SEP) if u]:
                for k in id_keys(Job("", "", "", url, "")):
                    idx.setdefault(k, key)
        return idx

    def update(self, groups: list[list[Job]], failed_companies: set[str], now: str | None = None,
               details_checked: set[str] = frozenset()) -> dict:
        """Apply this run's deduplicated jobs. Returns counts of new / still open / closed."""
        now = now or now_utc()
        url_idx = self._index_urls()
        seen: set[str] = set()
        self.changes: list[tuple[str, dict]] = []   # ("new" | "reopened" | "closed", row)
        new = 0
        for group in groups:
            best = group[0]
            key = content_key(best)
            old_key = key if key in self.rows else None
            if not old_key:
                for job in group:
                    for k in id_keys(job):
                        if k.startswith("url:") and k in url_idx:
                            old_key = url_idx[k]
                            break
                    if old_key:
                        break
            old = self.rows.pop(old_key, None) if old_key and old_key not in seen else None
            if old is None:
                new += 1
            urls = []
            for j in group:
                if j.url and j.url not in urls:
                    urls.append(j.url)
            city = next((j.city for j in group if j.city and j.city != "Israel"), best.city or "Israel")
            row = {
                "id": old["id"] if old else stable_id(key),
                "title": best.title.strip(),
                "company": best.company,
                "location": best.location.strip() or city,
                "city": city,
                "department": next((j.department for j in group if j.department), ""),
                "url": urls[0] if urls else "",
                "other_urls": _SEP.join(urls[1:]),
                "sources": _SEP.join(sorted({j.source for j in group})),
                # The earliest date any source ever gave: some (Comeet) only say when the
                # job was last edited, so a later run must never move the date forward.
                "posted_at": min([j.posted_at for j in group if j.posted_at] + ([old["posted_at"]] if old and old["posted_at"] else []), default=""),
                "details_checked": (old.get("details_checked", "") if old else "")
                                   or (now[:10] if any(j.url in details_checked for j in group) else ""),
                # From the best copy that has them; kept from earlier runs when this run has none.
                "summary": next((j.summary for j in group if j.summary), old.get("summary", "") if old else ""),
                "skills": next((", ".join(j.skills) for j in group if j.skills), old.get("skills", "") if old else ""),
                "first_seen": old["first_seen"] if old and old["first_seen"] else now,
                # Day only, so hourly runs don't rewrite every row of the file.
                "last_seen": now[:10],
                "status": "open",
                "closed_at": "",
                "dedup_key": key,
            }
            self.rows[key] = row
            seen.add(key)
            if old is None:
                self.changes.append(("new", row))
            elif old["status"] == "closed":
                self.changes.append(("reopened", row))

        closed = 0
        cutoff = _parse(now) - timedelta(days=KEEP_CLOSED_DAYS) if _parse(now) else None
        for key in list(self.rows):
            row = self.rows[key]
            if key in seen:
                continue
            if row["status"] == "open" and norm_company(row["company"]) not in failed_companies:
                row["status"], row["closed_at"] = "closed", now
                closed += 1
                self.changes.append(("closed", row))
            elif row["status"] == "closed" and cutoff and (_parse(row["closed_at"]) or cutoff) < cutoff:
                del self.rows[key]
        reopened = sum(1 for kind, _ in self.changes if kind == "reopened")
        return {"new": new, "reopened": reopened, "open": len(seen), "closed_now": closed}

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        rows = sorted(self.rows.values(), key=lambda r: (r["company"].lower(), r["title"].lower()))
        rows.sort(key=lambda r: r["first_seen"], reverse=True)
        rows.sort(key=lambda r: r["status"] != "open")
        tmp = self.path + ".tmp"
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, self.path)

    def open_jobs(self) -> list[StoredJob]:
        out = []
        for r in self.rows.values():
            if r["status"] != "open":
                continue
            out.append(StoredJob(
                key=r["id"], title=r["title"], company=r["company"], location=r["location"], city=r["city"],
                url=r["url"], sources=r["sources"].split(_SEP), other_urls=[u for u in r["other_urls"].split(_SEP) if u],
                department=r["department"], posted_at=r["posted_at"], first_seen=r["first_seen"],
                last_seen=r["last_seen"], status=r["status"], closed_at=r["closed_at"],
                summary=r.get("summary", ""), skills=[s for s in r.get("skills", "").split(", ") if s]))
        return out
