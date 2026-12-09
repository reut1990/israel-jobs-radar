"""Log of what changed in each run: which jobs are new, which closed, which reopened.

One CSV per month in data/changes/ (e.g. data/changes/2026-12.csv), one row per
change, appended by every run. data/jobs.csv holds the current state; this log is
the history, e.g. for "new in the last hour" on the board.
"""
from __future__ import annotations

import csv
import os

FIELDS = ["run_at", "change", "id", "title", "company", "city", "url"]


def append_changes(folder: str, run_at: str, changes: list[tuple[str, dict]]) -> str:
    """Append this run's changes to the month's file. Returns the file path."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{run_at[:7]}.csv")
    is_new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if is_new_file:
            w.writeheader()
        order = {"new": 0, "reopened": 1, "closed": 2}
        for kind, row in sorted(changes, key=lambda c: (order[c[0]], c[1]["company"].lower(), c[1]["title"])):
            w.writerow({"run_at": run_at, "change": kind, "id": row["id"], "title": row["title"],
                        "company": row["company"], "city": row["city"], "url": row["url"]})
    return path
