"""Find Israeli companies that the Israeli Tech Map doesn't list, for free.

Two sources, both added on top of the tech map (the list only ever grows):

1. Job boards seen on the web: the Common Crawl URL index lists public job-board
   pages it crawled (Greenhouse, Lever, Ashby, Comeet, Workable, Breezy,
   SmartRecruiters, Workday). Every board that is not already in our list is read
   with the collector's own readers, and kept if it has at least one job in Israel.
2. Wikidata: companies registered or headquartered in Israel whose industry is
   tech or software and that have a website.

Results are appended to data/discovered.csv, which is never trimmed: a company
found once stays, even if it has no Israeli jobs open later.

Usage: python scripts/discover_companies.py [--crawls 2] [--max-pages 30] [--skip-wikidata]
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import sys
import time
from datetime import date, timedelta

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from detect_ats import ATS_PATTERNS, BAD_SLUGS  # noqa: E402
from jobradar.http import FetchError, Http  # noqa: E402
from jobradar.locations import is_israel  # noqa: E402
from jobradar.models import Board  # noqa: E402
from jobradar.sources import REGISTRY  # noqa: E402

DISCOVERED = os.path.join(ROOT, "data", "discovered.csv")
CHECKED = os.path.join(ROOT, "data", "boards_checked.csv")  # every crawled board we have read
CHECKED_FIELDS = ["ats", "ats_slug", "ats_board_url", "checked_on", "israel_jobs"]
FIELDS = ["name", "website", "sector", "ats", "ats_slug", "ats_board_url", "israel_jobs_when_found",
          "first_seen", "source"]

# Common Crawl URL patterns per job system.
CC_QUERIES = [
    ("greenhouse", "boards.greenhouse.io/*", "prefix"),
    ("greenhouse", "job-boards.greenhouse.io/*", "prefix"),
    ("lever", "jobs.lever.co/*", "prefix"),
    ("ashby", "jobs.ashbyhq.com/*", "prefix"),
    ("comeet", "www.comeet.com/jobs/*", "prefix"),
    ("workable", "apply.workable.com/*", "prefix"),
    ("breezy", "breezy.hr", "domain"),
    ("smartrecruiters", "jobs.smartrecruiters.com/*", "prefix"),
    ("smartrecruiters", "careers.smartrecruiters.com/*", "prefix"),
    ("workday", "myworkdayjobs.com", "domain"),
]
READABLE = {"greenhouse", "lever", "ashby", "comeet", "workable", "breezy", "smartrecruiters", "workday"}

TECH_WORDS = re.compile(
    r"software|technolog|internet|computer|semiconductor|electronic|telecom|cyber|security|fintech|"
    r"financial technology|information|data|cloud|artificial intelligence|machine learning|video game|"
    r"e-commerce|online|biotech|medical device|robot|aerospace|digital|startup|web|saas|app",
    re.I,
)
WIKIDATA_QUERY = """
SELECT ?c ?cLabel ?website (GROUP_CONCAT(DISTINCT ?kindLabel; separator=" | ") AS ?kinds) WHERE {
  { ?c wdt:P17 wd:Q801 . } UNION { ?c wdt:P159 ?hq . ?hq wdt:P17 wd:Q801 . }
  ?c wdt:P856 ?website .
  ?c wdt:P31/wdt:P279* wd:Q4830453 .
  FILTER NOT EXISTS { ?c wdt:P576 ?dissolved . }
  OPTIONAL { { ?c wdt:P452 ?kind . } UNION { ?c wdt:P31 ?kind . }
             ?kind rdfs:label ?kindLabel . FILTER(LANG(?kindLabel) = "en") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,he". }
}
GROUP BY ?c ?cLabel ?website
"""


def board_from_url(ats: str, url: str) -> tuple[str, str] | None:
    """(slug, board url) for a crawled URL of this job system, using the list builder's patterns."""
    for name, rx, conv in ATS_PATTERNS:
        if name != ats:
            continue
        m = rx.search(url)
        if m:
            slug, board = conv(m)
            parts = {x.lower() for x in slug.split("/")}
            if not parts & (BAD_SLUGS | {"workday", "wday", "www", "login"}) and len(slug) > 1:
                return slug, board
    return None


def prettify(slug: str) -> str:
    s = slug.split("/")[0]
    s = re.sub(r"(careers?|jobs|inc|ltd|hq)$", "", s, flags=re.I) or s
    return re.sub(r"[-_.]+", " ", s).strip().title()


def norm(name: str) -> str:
    name = re.sub(r"\b(ltd|inc|israel|technologies|technology|software|group|r&d|labs?)\b", "", name.lower())
    return re.sub(r"[^a-z0-9֐-׿]", "", name)


# ---------------------------------------------------------------- Common Crawl

def cc_boards(crawls: int, max_pages: int, deadline: float) -> dict[tuple[str, str], str]:
    """{(ats, slug): board url} for every job board seen in the latest crawls (stops at `deadline`)."""
    found: dict[tuple[str, str], str] = {}
    with httpx.Client(timeout=120, headers={"User-Agent": "israel-jobs-radar company discovery"}) as cc:
        info = cc.get("https://index.commoncrawl.org/collinfo.json").json()
        apis = [c["cdx-api"] for c in info[:crawls]]
        for api in apis:
            for ats, pattern, match in CC_QUERIES:
                if time.time() > deadline:
                    print("  Common Crawl time budget used up, going on with what we have", flush=True)
                    return found
                params = {"url": pattern, "output": "json", "fl": "url", "matchType": match}
                try:
                    pages = _cc_get(cc, api, {**params, "showNumPages": "true"}).json().get("pages", 0)
                except Exception as e:  # noqa: BLE001
                    print(f"  {pattern}: {e}", flush=True)
                    continue
                before = len(found)
                for page in range(min(pages, max_pages)):
                    if time.time() > deadline:
                        break
                    try:
                        r = _cc_get(cc, api, {**params, "page": page})
                    except Exception as e:  # noqa: BLE001
                        print(f"  {pattern} page {page}: {e}", flush=True)
                        continue
                    for line in r.text.splitlines():
                        try:
                            url = json.loads(line)["url"]
                        except (ValueError, KeyError):
                            continue
                        hit = board_from_url(ats, url)
                        if hit:
                            found.setdefault((ats, hit[0].lower()), hit[1])
                print(f"{api.rsplit('/', 1)[-1]} {pattern}: {pages} pages, +{len(found) - before} boards",
                      flush=True)
    return found


def _cc_get(cc: httpx.Client, api: str, params: dict) -> httpx.Response:
    for attempt in range(5):
        r = cc.get(api, params=params)
        if r.status_code == 200:
            return r
        if r.status_code == 404:  # no captures for this pattern
            return httpx.Response(200, text='{"pages": 0}' if params.get("showNumPages") else "")
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()
    return r


async def keep_israeli(boards: dict[tuple[str, str], str], concurrency: int, deadline: float,
                       checked: dict[tuple[str, str], dict]) -> list[dict]:
    """Read each board and keep the ones with jobs in Israel. Every board read is
    recorded in `checked` so later runs skip it."""
    out: list[dict] = []
    done = 0
    start = time.time()
    async with Http(per_host=16, total=concurrency, timeout=20) as http:
        sem = asyncio.Semaphore(concurrency)

        async def check(key: tuple[str, str], board_url: str) -> None:
            nonlocal done
            ats, _ = key
            slug = _orig_slug(board_url, key)
            async with sem:
                if time.time() > deadline:
                    return
                board = Board(ats=ats, slug=slug, company=prettify(slug), board_url=board_url)
                try:
                    jobs = await asyncio.wait_for(REGISTRY[ats].fetch(board, http), timeout=120)
                except (FetchError, asyncio.TimeoutError, Exception):  # noqa: BLE001
                    jobs = None  # unreadable now: try again next run
                il = [j for j in jobs or [] if is_israel(j.location)]
                if jobs is not None:
                        checked[key] = {"ats": ats, "ats_slug": slug, "ats_board_url": board_url,
                                    "checked_on": date.today().isoformat(), "israel_jobs": len(il)}
                if il:
                    name = await company_name(http, ats, slug) or prettify(slug)
                    out.append({"name": name, "ats": ats, "ats_slug": slug, "ats_board_url": board_url,
                                "israel_jobs_when_found": len(il)})
            done += 1
            if done % 500 == 0:
                print(f"  {done}/{len(boards)} boards read in {time.time() - start:.0f}s, {len(out)} with Israeli jobs",
                      flush=True)

        await asyncio.gather(*(check(k, u) for k, u in boards.items()))
    return out


def _orig_slug(board_url: str, key: tuple[str, str]) -> str:
    """The slug with its original letter case (Workday and Comeet ids are case sensitive)."""
    ats, slug = key
    for name, rx, conv in ATS_PATTERNS:
        if name == ats:
            m = rx.search(board_url)
            if m:
                return conv(m)[0]
    return slug


async def company_name(http: Http, ats: str, slug: str) -> str:
    try:
        if ats == "greenhouse":
            return (await http.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}")).get("name", "")
        if ats == "workable":
            return (await http.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")).get("name", "")
    except Exception:  # noqa: BLE001
        return ""
    return ""


# ---------------------------------------------------------------- Wikidata

def wikidata_companies() -> list[dict]:
    r = httpx.get("https://query.wikidata.org/sparql", params={"query": WIKIDATA_QUERY, "format": "json"},
                  headers={"User-Agent": "israel-jobs-radar company discovery (github.com/reut1990/israel-jobs-radar)",
                           "Accept": "application/sparql-results+json"}, timeout=180)
    r.raise_for_status()
    out = []
    for b in r.json()["results"]["bindings"]:
        name = b["cLabel"]["value"]
        kinds = b.get("kinds", {}).get("value", "")
        if re.fullmatch(r"Q\d+", name) or not TECH_WORDS.search(kinds):
            continue
        out.append({"name": name, "website": b["website"]["value"], "sector": _sector(kinds)})
    return out


def _sector(kinds: str) -> str:
    k = kinds.lower()
    for words, sector in [
        (("cyber", "security"), "Cybersecurity"), (("semiconductor",), "Semiconductors"),
        (("fintech", "financial technology", "bank", "payment"), "Fintech"), (("game",), "Gaming"),
        (("telecom",), "Telecommunications"), (("biotech", "medical", "pharma", "health"), "Health"),
        (("aerospace", "defense", "defence"), "Aerospace"), (("artificial intelligence", "machine learning"), "AI/ML"),
        (("e-commerce", "retail", "online shop"), "E-commerce & Retail"), (("robot",), "Robotics & Automation"),
    ]:
        if any(w in k for w in words):
            return sector
    return "Software & Internet"


# ---------------------------------------------------------------- main

def load_known() -> tuple[set[tuple[str, str]], set[str], set[str]]:
    """Boards, normalised names and website domains we already have."""
    boards: set[tuple[str, str]] = set()
    names: set[str] = set()
    domains: set[str] = set()
    for path in ("companies.csv", "discovered.csv", "companies_seed.csv"):
        p = os.path.join(ROOT, "data", path)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ats = r.get("ats") or r.get("hint_ats") or ""
                slug = r.get("ats_slug") or r.get("hint_slug") or ""
                if ats and slug:
                    boards.add((ats, slug.lower()))
                    if ats == "comeet" and r.get("hint_uid"):
                        boards.add((ats, f"{slug}/{r['hint_uid']}".lower()))
                names.add(norm(r.get("name", "")))
                if r.get("website"):
                    domains.add(_domain(r["website"]))
    return boards, names, domains


def _domain(url: str) -> str:
    url = url if "://" in url else "https://" + url
    host = httpx.URL(url).host.lower()
    return host[4:] if host.startswith("www.") else host


def load_checked() -> dict[tuple[str, str], dict]:
    if not os.path.exists(CHECKED):
        return {}
    with open(CHECKED, encoding="utf-8") as fh:
        return {(r["ats"], r["ats_slug"].lower()): r for r in csv.DictReader(fh)}


def save_checked(checked: dict[tuple[str, str], dict]) -> None:
    with open(CHECKED, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CHECKED_FIELDS)
        w.writeheader()
        w.writerows(sorted(checked.values(), key=lambda r: (r["ats"], r["ats_slug"].lower())))


def append(rows: list[dict]) -> None:
    exists = os.path.exists(DISCOVERED)
    with open(DISCOVERED, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if not exists:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crawls", type=int, default=2, help="how many of the latest Common Crawl crawls to read")
    ap.add_argument("--max-pages", type=int, default=30, help="max index pages per pattern per crawl")
    ap.add_argument("--concurrency", type=int, default=80)
    ap.add_argument("--skip-wikidata", action="store_true")
    ap.add_argument("--skip-crawl", action="store_true")
    ap.add_argument("--minutes", type=float, default=100, help="time budget for the Common Crawl part")
    ap.add_argument("--recheck-days", type=int, default=28, help="re-read boards without Israeli jobs after N days")
    args = ap.parse_args()

    today = date.today().isoformat()
    known_boards, known_names, known_domains = load_known()
    new_rows: list[dict] = []

    if not args.skip_wikidata:
        try:
            wd = wikidata_companies()
            fresh = [c for c in wd if norm(c["name"]) not in known_names and _domain(c["website"]) not in known_domains]
            for c in fresh:
                c.update(first_seen=today, source="wikidata")
                known_names.add(norm(c["name"]))
                known_domains.add(_domain(c["website"]))
            new_rows += fresh
            print(f"Wikidata: {len(wd)} Israeli tech companies, {len(fresh)} new", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"Wikidata failed: {e}", flush=True)

    if not args.skip_crawl:
        start = time.time()
        budget = args.minutes * 60
        boards = cc_boards(args.crawls, args.max_pages, start + budget * 0.5)
        checked = load_checked()
        recheck_before = (date.today() - timedelta(days=args.recheck_days)).isoformat()
        unknown = {k: v for k, v in boards.items() if k[0] in READABLE and k not in known_boards
                   and checked.get(k, {}).get("checked_on", "") < recheck_before}
        # Boards never read before go first.
        unknown = dict(sorted(unknown.items(), key=lambda kv: kv[0] in checked))
        print(f"Common Crawl: {len(boards)} boards, {len(unknown)} to read (new or not read in "
              f"{args.recheck_days} days)", flush=True)
        israeli = asyncio.run(keep_israeli(unknown, args.concurrency, start + budget, checked))
        save_checked(checked)
        for r in israeli:
            r.update(first_seen=today, source=f"commoncrawl:{r['ats']}")
        new_rows += israeli
        print(f"Common Crawl: {len(israeli)} boards with jobs in Israel", flush=True)

    append(new_rows)
    print(f"added {len(new_rows)} companies to {DISCOVERED}")


if __name__ == "__main__":
    main()
