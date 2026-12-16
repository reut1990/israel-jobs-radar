"""Write the open jobs as a small JSON file for the job board (site/data/jobs.json).

Each job gets one "date" for sorting and the "posted" filter: the date its job
system says it was published, when that is earlier than the run that first found
it, otherwise the first-seen time. Jobs that were already open when collection
started (the first run) and have no published date get "since": true, so the
board shows "Seen since <date>" and does not tag them NEW.

    python -m jobradar.export [--jobs data/jobs.csv] [--out site/data/jobs.json]
"""
from __future__ import annotations

import argparse
import json
import os

from .storage import JobStore, now_utc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = ["id", "title", "company", "city", "url", "date", "since", "summary", "skills"]


def job_date(first_seen: str, posted_at: str) -> str:
    """ISO time to show for a job: the earlier of published date and first seen."""
    if posted_at and posted_at < first_seen[:10]:
        return posted_at + "T00:00Z"
    return first_seen


def build(store: JobStore, updated: str) -> dict:
    jobs = store.open_jobs()
    first_run = min((r["first_seen"] for r in store.rows.values() if r["first_seen"]), default="")
    rows = []
    for j in jobs:
        date = job_date(j.first_seen, j.posted_at)
        since = j.first_seen == first_run and date == j.first_seen
        rows.append([j.key, j.title, j.company, j.city, j.url, date, 1 if since else 0, j.summary, j.skills])
    rows.sort(key=lambda r: (r[5], r[2].lower()), reverse=True)
    # Columns are listed once, so each job is a short array rather than an object.
    return {"updated": updated, "fields": FIELDS, "jobs": rows}


def write(store: JobStore, out: str, updated: str | None = None) -> int:
    data = build(store, updated or now_utc())
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    return len(data["jobs"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", default=os.path.join(ROOT, "data", "jobs.csv"))
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "data", "jobs.json"))
    args = ap.parse_args(argv)
    store = JobStore(args.jobs)
    last = max((r["last_seen"] for r in store.rows.values()), default="")
    run_file = os.path.join(os.path.dirname(args.jobs), "last_run.json")
    updated = json.load(open(run_file, encoding="utf-8"))["run_at"] if os.path.exists(run_file) else last
    print(f"Wrote {write(store, args.out, updated)} open jobs to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
