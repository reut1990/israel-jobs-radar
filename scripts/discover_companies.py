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
from jobradar.locations import israeli_city  # noqa: E402
from jobradar.models import Board  # noqa: E402
from jobradar.sources import REGISTRY  # noqa: E402

DISCOVERED = os.path.join(ROOT, "data", "discovered.csv")
CHECKED = os.path.join(ROOT, "data", "boards_checked.csv")  # every crawled board we have read
CHECKED_FIELDS = ["ats", "ats_slug", "ats_board_url", "checked_on", "israel_jobs"]
FIELDS = ["name", "website", "sector", "ats", "ats_slug", "ats_board_url", "israel_jobs_when_found",
          "first_seen", "source"]

# Common Crawl URL patterns per job system.
CC_QUERIES = [
    ("comeet", "www.comeet.com/jobs/", "prefix"),
    ("greenhouse", "boards.greenhouse.io", "domain"),
    ("greenhouse", "job-boards.greenhouse.io", "domain"),
    ("lever", "jobs.lever.co", "domain"),
    ("ashby", "jobs.ashbyhq.com", "domain"),
    ("workable", "apply.workable.com", "domain"),
    ("breezy", "breezy.hr", "domain"),
    ("smartrecruiters", "jobs.smartrecruiters.com", "domain"),
    ("smartrecruiters", "careers.smartrecruiters.com", "domain"),
    ("workday", "myworkdayjobs.com", "domain"),
]
PROGRESS = os.path.join(ROOT, "data", "crawl_progress.json")  # index pages already read, per crawl
# Workday sites that are not public job boards.
WORKDAY_SKIP = re.compile(r"intern(al)?_|internal|contingent|nonpublic|non_public|alumni|employee", re.I)
# Places that share a name with a city outside Israel (Nazareth PA, Jerusalem OH, ...):
# only trusted when the location also says Israel.
AMBIGUOUS_CITIES = {"Nazareth", "Jerusalem", "Arad", "Ariel", "Lod", "Nesher", "Afula", "Kadima-Tzoran",
                    "Glilot", "Eilat", "Dimona", "Hadera", "Shoham", "Yehud", "Sderot"}
COUNTRY_RE = re.compile(r"\bisrael\b|\bISR\b|\bIL\b|ישראל", re.I)
READABLE = {"greenhouse", "lever", "ashby", "comeet", "workable", "breezy", "smartrecruiters", "workday"}

TECH_WORDS = re.compile(
    r"software|technolog|internet|computer|semiconductor|electronic|telecom|cyber|security|fintech|"
    r"financial technology|information|data|cloud|artificial intelligence|machine learning|video game|"
    r"e-commerce|online|biotech|medical device|robot|aerospace|digital|startup|web|saas|app",
    re.I,
)
WIKIDATA_QUERY = """
SELECT ?c ?cLabel ?website (GROUP_CONCAT(DISTINCT ?kindLabel; separator=" | ") AS ?kinds) WHERE {
  VALUES ?type { wd:Q4830453 wd:Q6881511 wd:Q783794 wd:Q891723 wd:Q1058914 wd:Q18388277 wd:Q210167
                 wd:Q658255 wd:Q20730955 wd:Q2995256 wd:Q166280 }
  ?c wdt:P31 ?type ; wdt:P856 ?website .
  { ?c wdt:P17 wd:Q801 . } UNION { ?c wdt:P159 ?hq . ?hq wdt:P17 wd:Q801 . }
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
            if ats == "workday" and WORKDAY_SKIP.search(slug):
                return None
            parts = {x.lower() for x in slug.split("/")}
            if not parts & (BAD_SLUGS | {"workday", "wday", "www", "login"}) and len(slug) > 1:
                return slug, board
    return None


def prettify(slug: str) -> str:
    s = slug.split("/")[0]
    s = re.sub(r"(careers?|jobs|inc|ltd|hq)?\d*$", "", s, flags=re.I) or s
    s = re.sub(r"[-_.]+", " ", s).strip()
    return s.upper() if len(s) <= 4 else s.title()


def norm(name: str) -> str:
    name = re.sub(r"\b(ltd|inc|israel|technologies|technology|software|group|r&d|labs?)\b", "", name.lower())
    return re.sub(r"[^a-z0-9֐-׿]", "", name)


# ---------------------------------------------------------------- Common Crawl

def cc_boards(crawls: int, max_pages: int, deadline: float) -> dict[tuple[str, str], str]:
    """{(ats, slug): board url} for job boards in the latest crawls' URL index.

    The index is slow (about a minute a page), so each run reads up to `max_pages`
    new pages per pattern and remembers where it stopped in data/crawl_progress.json;
    the next run goes on from there. Stops at `deadline`.
    """
    found: dict[tuple[str, str], str] = {}
    progress = json.load(open(PROGRESS)) if os.path.exists(PROGRESS) else {}
    try:
        with httpx.Client(timeout=180, headers={"User-Agent": "israel-jobs-radar company discovery"}) as cc:
            info = cc.get("https://index.commoncrawl.org/collinfo.json").json()
            for crawl in info[:crawls]:
                api, cid = crawl["cdx-api"], crawl["id"]
                done = progress.setdefault(cid, {})
                for ats, pattern, match in CC_QUERIES:
                    if time.time() > deadline:
                        print("  Common Crawl time budget used up, going on with what we have", flush=True)
                        return found
                    params = {"url": pattern, "output": "json", "fl": "url", "matchType": match}
                    state = done.setdefault(pattern, {"pages": None, "next": 0})
                    try:
                        if state["pages"] is None:
                            state["pages"] = _cc_get(cc, api, {**params, "showNumPages": "true"}).json().get("pages", 0)
                    except Exception as e:  # noqa: BLE001
                        print(f"  {cid} {pattern}: {e}", flush=True)
                        continue
                    before, first = len(found), state["next"]
                    while state["next"] < state["pages"] and state["next"] - first < max_pages:
                        if time.time() > deadline:
                            break
                        try:
                            r = _cc_get(cc, api, {**params, "page": state["next"]})
                        except Exception as e:  # noqa: BLE001
                            print(f"  {cid} {pattern} page {state['next']}: {e}", flush=True)
                            break
                        for line in r.text.splitlines():
                            try:
                                url = json.loads(line)["url"]
                            except (ValueError, KeyError):
                                continue
                            hit = board_from_url(ats, url)
                            if hit:
                                found.setdefault((ats, hit[0].lower()), hit[1])
                        state["next"] += 1
                    print(f"{cid} {pattern}: pages {first}-{state['next']} of {state['pages']}, "
                          f"+{len(found) - before} boards", flush=True)
    finally:
        with open(PROGRESS, "w") as fh:
            json.dump(progress, fh, indent=1, sort_keys=True)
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
                il = [j for j in jobs or [] if strictly_israel(j.location)]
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


def strictly_israel(location: str) -> bool:
    city = israeli_city(location)
    return bool(city) and (city not in AMBIGUOUS_CITIES or bool(COUNTRY_RE.search(location)))


def one_board_per_workday_tenant(rows: list[dict]) -> list[dict]:
    """A Workday tenant often has several sites; keep the one with the most Israeli jobs."""
    best: dict[str, dict] = {}
    out = []
    for r in rows:
        if r["ats"] != "workday":
            out.append(r)
            continue
        tenant = r["ats_slug"].split("/")[0].lower()
        if tenant not in best or r["israel_jobs_when_found"] > best[tenant]["israel_jobs_when_found"]:
            best[tenant] = r
    return out + list(best.values())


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
    ap.add_argument("--max-pages", type=int, default=6, help="max new index pages per pattern per crawl in one run")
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
        known_tenants = {s.split("/")[0] for a, s in known_boards if a == "workday"}
        israeli = [r for r in one_board_per_workday_tenant(israeli)
                   if not (r["ats"] == "workday" and r["ats_slug"].split("/")[0].lower() in known_tenants)]
        save_checked(checked)
        for r in israeli:
            r.update(first_seen=today, source=f"commoncrawl:{r['ats']}")
        new_rows += israeli
        print(f"Common Crawl: {len(israeli)} boards with jobs in Israel", flush=True)

    append(new_rows)
    print(f"added {len(new_rows)} companies to {DISCOVERED}")


if __name__ == "__main__":
    main()
