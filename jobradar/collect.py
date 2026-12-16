"""Collect every open job in Israel and update data/jobs.csv.

    python -m jobradar.collect [--techmap /tmp/techmap] [--only greenhouse,comeet] [--limit N]

Steps: load boards from data/companies.csv -> read every board concurrently (one
module per job system, see jobradar/sources) -> keep jobs located in Israel ->
add Tech Map jobs -> merge duplicates (jobradar/dedup.py) -> update the job store
(jobradar/storage.py, keeps first-seen dates) -> write a run report.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter, defaultdict

from .changes import append_changes
from .companies import load_boards
from .describe import describe
from .enrich import add_details
from .dedup import group_duplicates, norm_company
from .http import FetchError, Http
from .locations import israeli_city
from .models import Board, Job
from .sources import REGISTRY
from .sources.techmap import read_techmap_jobs
from .storage import JobStore, now_utc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD_TIMEOUT = {"workday": 240, "smartrecruiters": 120, "eightfold": 120}


async def read_board(board: Board, http: Http) -> tuple[Board, list[Job], str]:
    try:
        jobs = await asyncio.wait_for(REGISTRY[board.ats].fetch(board, http), BOARD_TIMEOUT.get(board.ats, 60))
        return board, jobs, ""
    except FetchError as e:
        return board, [], str(e) or "fetch error"
    except asyncio.TimeoutError:
        return board, [], "timeout"
    except Exception as e:  # noqa: BLE001 - one bad board must not stop the run
        return board, [], f"{type(e).__name__}: {e}"


def keep_israeli(jobs: list[Job]) -> list[Job]:
    out = []
    for j in jobs:
        j.city = israeli_city(j.location)
        if j.city and j.title.strip():
            out.append(j)
    return out


def fresh_techmap_jobs(techmap: list[Job], board_jobs: list[Job], results) -> list[Job]:
    """The Tech Map list is a few days old. For a company whose job-system board was
    read in this run, the board is the up-to-date list: keep only the Tech Map jobs
    that are the same job as one on the board, and drop the rest as closed."""
    read_ok = {norm_company(b.company) for b, _, err in results if not err and b.ats != "careers-page"}
    keep = [j for j in techmap if norm_company(j.company) not in read_ok]
    check = [j for j in techmap if norm_company(j.company) in read_ok]
    if check:
        relevant = [j for j in board_jobs if norm_company(j.company) in read_ok]
        for group in group_duplicates(relevant + check):
            if any(j.source != "techmap" for j in group):
                keep += [j for j in group if j.source == "techmap"]
    return keep


async def read_all(boards: list[Board], concurrency: int):
    async with Http(total=concurrency) as http:
        done = 0
        results = []
        for coro in asyncio.as_completed([read_board(b, http) for b in boards]):
            results.append(await coro)
            done += 1
            if done % 200 == 0:
                print(f"  {done}/{len(boards)} boards read", file=sys.stderr, flush=True)
        return results


def build_report(results, techmap_jobs: list[Job], groups: list[list[Job]], store_counts: dict,
                 seconds: float) -> dict:
    per_source: dict[str, Counter] = defaultdict(Counter)
    errors: Counter = Counter()
    for board, jobs, err in results:
        c = per_source[board.ats]
        c["boards"] += 1
        if err:
            c["boards_failed"] += 1
            errors[f"{board.ats}: {err[:60]}"] += 1
        else:
            c["boards_ok"] += 1
            c["jobs_all_locations"] += len(jobs)
            il = [j for j in jobs if j.city]
            c["jobs_israel"] += len(il)
            c["boards_with_israeli_jobs"] += bool(il)
    if techmap_jobs:
        per_source["techmap"]["jobs_israel"] = len(techmap_jobs)

    raw = sum(len(g) for g in groups)
    multi = [g for g in groups if len(g) > 1]
    cross = [g for g in multi if len({j.source for j in g}) > 1]
    same_source = [g for g in multi if len({j.source for j in g}) == 1]
    pairs = Counter(" + ".join(sorted({j.source for j in g})) for g in cross)
    return {
        "run_at": now_utc(),
        "seconds": round(seconds),
        "israeli_jobs_before_dedup": raw,
        "unique_jobs": len(groups),
        "duplicates_removed": raw - len(groups),
        "jobs_found_on_several_sources": len(cross),
        "duplicates_within_one_source": sum(len(g) - 1 for g in same_source),
        "overlap_by_sources": dict(pairs.most_common()),
        "companies_with_jobs": len({norm_company(g[0].company) for g in groups}),
        "store": store_counts,
        "per_source": {k: dict(v) for k, v in sorted(per_source.items())},
        "top_errors": dict(errors.most_common(15)),
    }


def report_markdown(r: dict) -> str:
    lines = [
        f"## Job collection, {r['run_at']} ({r['seconds']}s)",
        "",
        f"- Israeli jobs read: **{r['israeli_jobs_before_dedup']:,}**",
        f"- Unique jobs after removing duplicates: **{r['unique_jobs']:,}** "
        f"({r['duplicates_removed']:,} duplicates removed; {r['jobs_found_on_several_sources']:,} jobs were on "
        f"more than one source)",
        f"- Tech Map jobs dropped because the company's own board no longer lists them: "
        f"{r.get('techmap_dropped_as_closed', 0):,}",
        f"- Open jobs with a publish date from their source: {r.get('open_jobs_with_publish_date', 0):,} "
        f"({r.get('dates_read_from_job_pages', 0):,} read from job pages this run)",
        f"- Open jobs with a summary: {r.get('open_jobs_with_summary', 0):,}; with skills: "
        f"{r.get('open_jobs_with_skills', 0):,}",
        f"- Companies with open Israeli jobs: **{r['companies_with_jobs']:,}**",
        f"- This run: {r['store']['new']:,} new, {r['store'].get('reopened', 0):,} reopened, "
        f"{r['store']['closed_now']:,} closed; {r['store']['open']:,} open in total",
        "",
        "| Source | Boards | Read OK | Failed | With Israeli jobs | Israeli jobs |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, c in sorted(r["per_source"].items(), key=lambda x: -x[1].get("jobs_israel", 0)):
        lines.append(f"| {name} | {c.get('boards', '')} | {c.get('boards_ok', '')} | {c.get('boards_failed', '')} | "
                     f"{c.get('boards_with_israeli_jobs', '')} | {c.get('jobs_israel', 0):,} |")
    if r["overlap_by_sources"]:
        lines += ["", "Same job on several sources: " +
                  ", ".join(f"{k}: {v}" for k, v in r["overlap_by_sources"].items())]
    if r["top_errors"]:
        lines += ["", "Most common read failures: " + "; ".join(f"{k} ({v})" for k, v in r["top_errors"].items())]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--companies", default=os.path.join(ROOT, "data", "companies.csv"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "jobs.csv"))
    ap.add_argument("--report", default=os.path.join(ROOT, "data", "last_run.json"))
    ap.add_argument("--changes", default=os.path.join(ROOT, "data", "changes"),
                    help="folder for the monthly log of new / closed jobs")
    ap.add_argument("--techmap", default="", help="path to a clone of github.com/mluggy/techmap")
    ap.add_argument("--only", default="", help="comma-separated job systems to read (default: all)")
    ap.add_argument("--limit", type=int, default=0, help="read only the first N boards (for testing)")
    ap.add_argument("--concurrency", type=int, default=120)
    args = ap.parse_args(argv)

    t0 = time.time()
    boards = load_boards(args.companies)
    if args.only:
        wanted = set(args.only.split(","))
        boards = [b for b in boards if b.ats in wanted]
    if args.limit:
        boards = boards[: args.limit]
    print(f"Reading {len(boards)} boards: {dict(Counter(b.ats for b in boards))}", file=sys.stderr)

    results = asyncio.run(read_all(boards, args.concurrency))
    jobs: list[Job] = []
    failed_companies: set[str] = set()
    for board, board_jobs, err in results:
        if err:
            failed_companies.add(norm_company(board.company))
        jobs += keep_israeli(board_jobs)

    techmap_all = keep_israeli(read_techmap_jobs(args.techmap)) if args.techmap else []
    techmap_jobs = fresh_techmap_jobs(techmap_all, jobs, results)
    techmap_stale = len(techmap_all) - len(techmap_jobs)
    jobs += techmap_jobs

    store = JobStore(args.out)
    details_checked = asyncio.run(add_details(jobs, store))
    for j in jobs:
        if j.description:
            j.summary, j.skills = describe(j.description)
            j.description = ""   # not stored; frees memory
    groups = group_duplicates(jobs)
    run_at = now_utc()
    counts = store.update(groups, failed_companies, now=run_at, details_checked=details_checked)
    store.save()
    append_changes(args.changes, run_at, store.changes)

    report = build_report(results, techmap_jobs, groups, counts, time.time() - t0)
    report["techmap_dropped_as_closed"] = techmap_stale
    report["dates_read_from_job_pages"] = sum(1 for j in jobs if j.url in details_checked and j.posted_at)
    report["job_pages_read"] = len(details_checked)
    open_rows = [r for r in store.rows.values() if r["status"] == "open"]
    report["open_jobs_with_publish_date"] = sum(1 for r in open_rows if r["posted_at"])
    report["open_jobs_with_summary"] = sum(1 for r in open_rows if r["summary"])
    report["open_jobs_with_skills"] = sum(1 for r in open_rows if r["skills"])
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    md = report_markdown(report)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
