"""Find out which job system (ATS) each company uses, and where its jobs live.

For every company in data/companies_seed.csv:
  1. Fetch its website and careers page and look for links/embeds of known job
     systems (Greenhouse, Comeet, Lever, Workday, SmartRecruiters, Ashby, ...).
  2. If nothing is found, try the public job-board APIs with slugs guessed from
     the company name and domain, and only trust a guess when the board has
     jobs located in Israel (otherwise it is kept as a low-confidence guess).
  3. Where the job system has a public API, count open jobs and Israeli jobs.

Companies with a careers page but no known job system are marked "own-site":
their jobs have to be read from their own site.

Output: data/companies.csv and data/companies.xlsx
Usage:  python scripts/detect_ats.py [--limit N] [--concurrency 120]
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
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
API_UA = "israel-jobs-radar/0.1 (+https://github.com/reut1990/israel-jobs-radar)"

OUT_FIELDS = [
    "name", "sector", "size", "website", "careers_url", "ats", "ats_slug",
    "ats_board_url", "ats_api_url", "jobs_source", "confidence", "jobs_total",
    "jobs_israel", "detected_via", "site_status", "linkedin_url", "id", "source",
]

ISRAEL_RE = re.compile(
    r"\bisrael\b|tel[\s-]?aviv|herzl?iya|haifa|jerusalem|petah?[\s-]?tikv|ramat[\s-]?gan|"
    r"netanya|ra'?anana|yokneam|yoqneam|rehovot|hod[\s-]?hasharon|kfar[\s-]?saba|"
    r"be'?er[\s-]?sheva|beersheba|rosh[\s-]?ha'?ayin|airport city|caesarea|modi'?in|holon|"
    r"bnei[\s-]?brak|givatayim|ness[\s-]?ziona|or[\s-]?yehuda|ashdod|ashkelon|lod\b|"
    r"kiryat|migdal[\s-]?haemek|yavne|matam|תל אביב|ישראל|חיפה|ירושלים|הרצליה",
    re.I,
)

# Job systems recognised from links or embeds in a company's pages.
# (ats name, regex, function that turns the match into (slug, board url))
ATS_PATTERNS: list[tuple[str, re.Pattern, callable]] = [
    ("greenhouse", re.compile(r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://job-boards.greenhouse.io/{m.group(1)}")),
    ("greenhouse", re.compile(r"greenhouse\.io/embed/job_board/js\?for=([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://job-boards.greenhouse.io/{m.group(1)}")),
    ("comeet", re.compile(r"comeet\.com/jobs/([^/\"'?#\s<>]+)/([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})"),
     lambda m: (f"{m.group(1)}/{m.group(2).upper()}", f"https://www.comeet.com/jobs/{m.group(1)}/{m.group(2).upper()}")),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_.-]+)"),
     lambda m: (m.group(1), f"https://jobs.lever.co/{m.group(1)}")),
    ("workday", re.compile(r"([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)"),
     lambda m: (f"{m.group(1)}/{m.group(2)}/{m.group(3)}", f"https://{m.group(1)}.{m.group(2)}.myworkdayjobs.com/{m.group(3)}")),
    ("smartrecruiters", re.compile(r"(?:careers|jobs)\.smartrecruiters\.com/([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://careers.smartrecruiters.com/{m.group(1)}")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)"),
     lambda m: (m.group(1), f"https://jobs.ashbyhq.com/{m.group(1)}")),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://apply.workable.com/{m.group(1)}")),
    ("breezy", re.compile(r"([a-z0-9-]+)\.breezy\.hr"),
     lambda m: (m.group(1), f"https://{m.group(1)}.breezy.hr")),
    ("bamboohr", re.compile(r"([a-z0-9-]+)\.bamboohr\.com/(?:careers|jobs)"),
     lambda m: (m.group(1), f"https://{m.group(1)}.bamboohr.com/careers")),
    ("hibob", re.compile(r"([a-z0-9-]+)\.careers\.hibob\.com"),
     lambda m: (m.group(1), f"https://{m.group(1)}.careers.hibob.com")),
    ("teamtailor", re.compile(r"([a-z0-9-]+)\.teamtailor\.com"),
     lambda m: (m.group(1), f"https://{m.group(1)}.teamtailor.com/jobs")),
    ("recruitee", re.compile(r"([a-z0-9-]+)\.recruitee\.com"),
     lambda m: (m.group(1), f"https://{m.group(1)}.recruitee.com")),
    ("personio", re.compile(r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)"),
     lambda m: (m.group(1), f"https://{m.group(1)}.jobs.personio.com")),
    ("pinpoint", re.compile(r"([a-z0-9-]+)\.pinpointhq\.com"),
     lambda m: (m.group(1), f"https://{m.group(1)}.pinpointhq.com")),
    ("jobvite", re.compile(r"jobs\.jobvite\.com/([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://jobs.jobvite.com/{m.group(1)}")),
    ("rippling", re.compile(r"ats\.rippling\.com/([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://ats.rippling.com/{m.group(1)}/jobs")),
    ("gem", re.compile(r"jobs\.gem\.com/([A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), f"https://jobs.gem.com/{m.group(1)}")),
    ("icims", re.compile(r"(careers-[a-z0-9-]+)\.icims\.com"),
     lambda m: (m.group(1), f"https://{m.group(1)}.icims.com/jobs")),
    ("eightfold", re.compile(r"([a-z0-9-]+)\.eightfold\.ai/careers"),
     lambda m: (m.group(1), f"https://{m.group(1)}.eightfold.ai/careers")),
    ("successfactors", re.compile(r"(career\d*\.successfactors\.(?:com|eu)/career\?company=[A-Za-z0-9_-]+)"),
     lambda m: (m.group(1), "https://" + m.group(1))),
    ("oracle-hcm", re.compile(r"([a-z0-9-]+\.fa\.[a-z0-9-]+\.oraclecloud\.com/hcmUI/CandidateExperience/[^\"'\s<>]+)"),
     lambda m: (m.group(1), "https://" + m.group(1))),
    ("taleo", re.compile(r"([a-z0-9-]+)\.taleo\.net"),
     lambda m: (m.group(1), f"https://{m.group(1)}.taleo.net")),
    ("niloosoft", re.compile(r"([a-z0-9-]+\.niloosoft\.com[^\"'\s<>]*)"),
     lambda m: (m.group(1), "https://" + m.group(1))),
    ("hunterhrms", re.compile(r"([a-z0-9-]+\.hunterhrms\.com[^\"'\s<>]*)"),
     lambda m: (m.group(1), "https://" + m.group(1))),
]
# Systems whose jobs can be read from a public JSON API.
API_ATS = {"greenhouse", "lever", "ashby", "smartrecruiters", "workable", "breezy", "comeet", "workday"}
# Slugs that appear in embeds but are not companies.
BAD_SLUGS = {"embed", "js", "jobs", "careers", "job_board", "api", "www", "static", "assets", "app", "v1",
             "search", "tt", "cdn", "scripts", "media", "images", "img"}
COMEET_UID_ONLY = re.compile(r"^[0-9A-F]{2}\.[0-9A-F]{3}$")

CAREER_LINK_RE = re.compile(
    r"career|jobs|join[\s-]?(?:us|the[\s-]?team|our[\s-]?team)|work[\s-]?(?:with|at)[\s-]?us|we.?re[\s-]?hiring|"
    r"open[\s-]?positions|vacanc|קריירה|משרות|דרושים|הצטרפו|בואו לעבוד",
    re.I,
)
HREF_RE = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")
COMEET_UID_RE = re.compile(r"company[-_]?uid[\"']?\s*[:=]\s*[\"']([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})")
COMEET_TOKEN_RE = re.compile(r"[\"']?token[\"']?\s*[:=]\s*[\"']([0-9A-Fa-f]{12,})[\"']")
COMEET_POSITION_RE = re.compile(r"comeet\.com/jobs/[^/\"']+/[0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3}/[^/\"']+/([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})")


@dataclass
class Hit:
    ats: str
    slug: str
    board_url: str
    via: str
    extra: dict = field(default_factory=dict)


def find_ats(text: str, via: str) -> list[Hit]:
    hits: list[Hit] = []
    for ats, rx, conv in ATS_PATTERNS:
        for m in rx.finditer(text):
            slug, board = conv(m)
            if slug.split("/")[0].lower() in BAD_SLUGS | {"workday", "comeet", "greenhouse", "lever"}:
                continue
            hits.append(Hit(ats, slug, board, via))
            break
    uid = COMEET_UID_RE.search(text)
    if uid:
        tok = COMEET_TOKEN_RE.search(text)
        hits.append(Hit("comeet", uid.group(1).upper(), "", via,
                        {"uid": uid.group(1).upper(), "token": tok.group(1) if tok else ""}))
    return hits


def career_links(html: str, base: str) -> list[str]:
    base_host = urlparse(base).netloc.lower().removeprefix("www.")
    out: list[str] = []
    for href, label in HREF_RE.findall(html):
        if href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        label = TAG_RE.sub(" ", label)
        if not (CAREER_LINK_RE.search(href) or CAREER_LINK_RE.search(label)):
            continue
        url = urljoin(base, href.strip())
        host = urlparse(url).netloc.lower().removeprefix("www.")
        if "linkedin.com" in host or "facebook.com" in host or "glassdoor" in host:
            continue
        # Same site, sub-domain of it, or an external jobs host.
        if host == base_host or host.endswith("." + base_host) or base_host.endswith("." + host) \
                or any(k in host for k in ("career", "jobs", "comeet", "greenhouse", "lever", "workday")):
            if url not in out:
                out.append(url)
    # Prefer the most career-like links first.
    out.sort(key=lambda u: (0 if re.search(r"career|jobs|משרות", u, re.I) else 1, len(u)))
    return out[:3]


def slug_guesses(name: str, website: str, linkedin: str) -> list[str]:
    guesses: list[str] = []
    base = re.sub(r"\(.*?\)", "", name).lower()
    base = re.sub(r"\b(ltd|inc|israel|r&d|group)\b\.?", "", base).strip()
    words = re.findall(r"[a-z0-9]+", base)
    if words:
        guesses += ["".join(words), "-".join(words)]
    host = urlparse(website if "://" in website else "https://" + website).netloc.lower().removeprefix("www.")
    if host:
        label = host.split(".")[0]
        guesses.append(label)
        guesses.append(re.sub(r"[^a-z0-9]", "", label))
    if linkedin:
        guesses.append(linkedin.rstrip("/").split("/")[-1].lower())
    seen: list[str] = []
    for g in guesses:
        if g and len(g) >= 3 and g not in seen and g not in BAD_SLUGS:
            seen.append(g)
    return seen[:3]


def count_israel(locations: list[str]) -> int:
    return sum(1 for loc in locations if loc and ISRAEL_RE.search(loc))


class Detector:
    def __init__(self, concurrency: int):
        self.site_sem = asyncio.Semaphore(concurrency)
        self.api_sems: dict[str, asyncio.Semaphore] = {}
        limits = httpx.Limits(max_connections=concurrency + 60, max_keepalive_connections=60)
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=6.0), follow_redirects=True, limits=limits,
            headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9,he;q=0.8"},
        )

    def _api_sem(self, url: str) -> asyncio.Semaphore:
        host = urlparse(url).netloc
        if host not in self.api_sems:
            self.api_sems[host] = asyncio.Semaphore(25)
        return self.api_sems[host]

    async def get_page(self, url: str) -> tuple[int, str, str]:
        async with self.site_sem:
            try:
                r = await self.client.get(url)
                ctype = r.headers.get("content-type", "")
                text = r.text[:2_000_000] if ("html" in ctype or "text" in ctype or not ctype) else ""
                return r.status_code, text, str(r.url)
            except Exception as e:  # noqa: BLE001
                return 0, "", type(e).__name__

    async def api(self, method: str, url: str, **kw) -> tuple[int, object]:
        async with self._api_sem(url):
            for attempt in range(2):
                try:
                    r = await self.client.request(method, url, headers={"User-Agent": API_UA}, **kw)
                    if r.status_code == 429 and attempt == 0:
                        await asyncio.sleep(3)
                        continue
                    try:
                        return r.status_code, r.json()
                    except Exception:  # noqa: BLE001
                        return r.status_code, None
                except Exception:  # noqa: BLE001
                    await asyncio.sleep(1)
            return 0, None

    # ---- API readers: return (jobs_total, jobs_israel, api_url) or None if no such board ----
    async def greenhouse(self, slug):
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        st, data = await self.api("GET", url)
        if st != 200 or not isinstance(data, dict) or "jobs" not in data:
            return None
        locs = [(j.get("location") or {}).get("name", "") for j in data["jobs"]]
        return len(locs), count_israel(locs), url

    async def lever(self, slug):
        for host in ("api.lever.co", "api.eu.lever.co"):
            url = f"https://{host}/v0/postings/{slug}?mode=json"
            st, data = await self.api("GET", url)
            if st == 200 and isinstance(data, list):
                locs = []
                for j in data:
                    c = j.get("categories") or {}
                    locs.append(" ".join([c.get("location") or ""] + (c.get("allLocations") or [])))
                return len(locs), count_israel(locs), url
        return None

    async def ashby(self, slug):
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        st, data = await self.api("GET", url)
        if st != 200 or not isinstance(data, dict) or "jobs" not in data:
            return None
        locs = []
        for j in data["jobs"]:
            parts = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
            addr = ((j.get("address") or {}).get("postalAddress") or {})
            parts.append(addr.get("addressCountry") or "")
            locs.append(" ".join(parts))
        return len(locs), count_israel(locs), url

    async def smartrecruiters(self, slug):
        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
        st, data = await self.api("GET", url, params={"limit": 100})
        if st != 200 or not isinstance(data, dict) or not data.get("totalFound"):
            return None
        locs = [" ".join(str(v) for v in (j.get("location") or {}).values()) for j in data.get("content", [])]
        il = count_israel(locs)
        st2, d2 = await self.api("GET", url, params={"limit": 1, "country": "il"})
        if st2 == 200 and isinstance(d2, dict):
            il = max(il, d2.get("totalFound") or 0)
        return data["totalFound"], il, url

    async def workable(self, slug):
        url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}"
        st, data = await self.api("GET", url)
        if st != 200 or not isinstance(data, dict) or "jobs" not in data:
            return None
        locs = [" ".join(str(j.get(k) or "") for k in ("country", "city", "state")) for j in data["jobs"]]
        return len(locs), count_israel(locs), url

    async def breezy(self, slug):
        url = f"https://{slug}.breezy.hr/json"
        st, data = await self.api("GET", url)
        if st != 200 or not isinstance(data, list):
            return None
        locs = [json.dumps(j.get("location") or {}) for j in data]
        return len(locs), count_israel(locs), url

    async def workday(self, slug):
        tenant, wd, site = slug.split("/")
        url = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
        body = {"limit": 1, "offset": 0, "searchText": "", "appliedFacets": {}}
        st, data = await self.api("POST", url, json=body)
        if st != 200 or not isinstance(data, dict):
            return None
        total = data.get("total") or 0
        st2, d2 = await self.api("POST", url, json={**body, "searchText": "Israel"})
        il = (d2 or {}).get("total", 0) if st2 == 200 and isinstance(d2, dict) else ""
        return total, il, url

    async def comeet(self, hit: Hit):
        uid, token = hit.extra.get("uid", ""), hit.extra.get("token", "")
        slug_part = ""
        if "/" in hit.slug:
            slug_part, uid = hit.slug.split("/")
        if uid and not token and slug_part:
            st, html, _ = await self.get_page(f"https://www.comeet.com/jobs/{slug_part}/{uid}")
            if st == 200:
                tok = COMEET_TOKEN_RE.search(html)
                token = tok.group(1) if tok else ""
                if not token:
                    positions = set(COMEET_POSITION_RE.findall(html))
                    if positions:
                        return len(positions), "", f"https://www.comeet.com/jobs/{slug_part}/{uid}"
        if uid and token:
            url = f"https://www.comeet.co/careers-api/2.0/company/{uid}/positions?token={token}"
            st, data = await self.api("GET", url)
            if st == 200 and isinstance(data, list):
                locs = [json.dumps(p.get("location") or {}, ensure_ascii=False) for p in data]
                return len(locs), count_israel(locs), url
        return None

    async def read_board(self, hit: Hit):
        try:
            if hit.ats == "comeet":
                return await self.comeet(hit)
            fn = getattr(self, hit.ats, None)
            return await fn(hit.slug) if fn else None
        except Exception:  # noqa: BLE001
            return None

    # ---- per company ----
    async def detect(self, c: dict) -> dict:
        row = {k: c.get(k, "") for k in OUT_FIELDS}
        row.update({"ats": "", "ats_slug": "", "ats_board_url": "", "ats_api_url": "", "jobs_source": "",
                    "confidence": "", "jobs_total": "", "jobs_israel": "", "detected_via": "", "site_status": ""})
        hits: list[Hit] = []
        if c.get("hint_ats"):
            slug = c["hint_slug"] + (f"/{c['hint_uid']}" if c.get("hint_uid") else "")
            board = f"https://www.comeet.com/jobs/{slug}" if c["hint_ats"] == "comeet" and c.get("hint_uid") else ""
            hits.append(Hit(c["hint_ats"], slug, board, "known board"))

        website = c.get("website", "").strip()
        careers_found = c.get("careers_url", "").strip()
        if careers_found:
            hits += find_ats(careers_found, "careers link")
        pages: list[str] = [u for u in (careers_found, website) if u]
        visited: set[str] = set()
        site_ok = False
        while pages and len(visited) < 4:
            url = pages.pop(0)
            if "://" not in url:
                url = "https://" + url
            if url in visited:
                continue
            visited.add(url)
            st, html, final = await self.get_page(url)
            if st == 0 and url.startswith("https://"):
                st, html, final = await self.get_page("http://" + url[8:])
            if st and st < 400:
                site_ok = True
            elif not row["site_status"]:
                row["site_status"] = f"{st or final}"
            if not html:
                continue
            hits += find_ats(final + "\n" + html, "careers page" if url != website else "website")
            if any(h.via in ("careers page",) for h in hits):
                break
            links = career_links(html, final)
            if links and not careers_found:
                careers_found = links[0]
            for link in links:
                hits += find_ats(link, "careers link")
                if link not in visited and link not in pages:
                    pages.append(link)
        if site_ok:
            row["site_status"] = "ok"
        elif not row["site_status"]:
            row["site_status"] = "no website"
        row["careers_url"] = careers_found

        # Prefer boards whose slug looks like this company (a careers page can link
        # to a sister company), then use the first one we can read.
        tokens = [t for t in re.findall(r"[a-z0-9]{3,}", (c["name"] + " " + domain_label(website)).lower())
                  if t not in ("ltd", "inc", "the", "group", "israel", "technologies", "com")]
        hits.sort(key=lambda h: (h.via != "known board",
                                 not any(t in h.slug.lower().replace("-", "") for t in tokens)))
        chosen, result = None, None
        for h in hits:
            if h.ats in API_ATS:
                res = await self.read_board(h)
                if res:
                    chosen, result = h, res
                    break
        if not chosen and hits:
            chosen = hits[0]

        # Nothing linked: guess slugs on the public APIs.
        if not chosen:
            guesses = slug_guesses(c["name"], website, c.get("linkedin_url", ""))
            fallback = None
            for ats in ("greenhouse", "lever", "ashby", "smartrecruiters", "workable", "breezy"):
                for g in guesses:
                    res = await self.read_board(Hit(ats, g, "", "guess"))
                    if not res:
                        continue
                    if res[1]:
                        chosen, result = Hit(ats, g, "", "slug guess, has Israeli jobs"), res
                        break
                    if fallback is None:
                        fallback = (Hit(ats, g, "", "slug guess only"), res)
                if chosen:
                    break
            if not chosen and fallback:
                chosen, result = fallback

        if chosen:
            row["ats"] = chosen.ats
            row["ats_slug"] = chosen.slug
            row["ats_board_url"] = chosen.board_url or board_url(chosen.ats, chosen.slug)
            row["detected_via"] = chosen.via
            if result:
                row["jobs_total"], row["jobs_israel"], row["ats_api_url"] = result
            if chosen.via == "slug guess only":
                row["confidence"] = "low - verify"
            elif chosen.ats in API_ATS and not result:
                row["confidence"] = "medium - board linked but unreadable"
            else:
                row["confidence"] = "high"
            row["jobs_source"] = "ATS API" if result else "ATS page (scrape)"
            if not careers_found:
                row["careers_url"] = row["ats_board_url"]
        elif careers_found:
            row["ats"] = "own-site"
            row["jobs_source"] = "company site only"
            row["confidence"] = "high" if site_ok else "low - verify"
            row["detected_via"] = "careers page"
        else:
            row["ats"] = "not-found"
            row["jobs_source"] = "LinkedIn only" if c.get("linkedin_url") else ""
            row["confidence"] = ""
        return apply_rules(row)


NAME_STOPWORDS = {"ltd", "inc", "the", "group", "israel", "technologies", "technology", "com", "www", "and"}
LINKED_VIA = {"website", "careers page", "careers link"}
ATS_FIELDS = ("ats_slug", "ats_board_url", "ats_api_url", "jobs_total", "jobs_israel")


def name_tokens(row: dict) -> list[str]:
    text = (row["name"] + " " + domain_label(row.get("website", ""))).lower()
    return [t for t in re.findall(r"[a-z0-9]{3,}", text) if t not in NAME_STOPWORDS]


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def apply_rules(row: dict, seed_careers: str = "") -> dict:
    """Clean-up rules that also run on saved results (see --merge)."""
    via = row.get("detected_via", "")
    has_own_careers = bool(row.get("careers_url")) and row.get("careers_url") != row.get("ats_board_url")
    if via.startswith("slug guess"):
        linked = find_ats(seed_careers, "careers link")
        if any(h.ats == row["ats"] and h.slug.lower() == row["ats_slug"].lower() for h in linked):
            row.update(detected_via="careers link", confidence="high")
            return row
    site_blocked = row.get("site_status") not in ("ok", "no website")
    if via.startswith("slug guess") and site_blocked and _int(row.get("jobs_total")) and row["ats"] != "breezy":
        return row  # can't check the company's own site, so keep the guess for a human to verify
    if via.startswith("slug guess") and not _int(row.get("jobs_israel")):
        # A board found only by guessing a name, with no Israeli jobs, is usually
        # another company with the same name (e.g. "microsoft" on Breezy).
        for k in ATS_FIELDS:
            row[k] = ""
        if has_own_careers:
            row.update(ats="own-site", jobs_source="company site only", confidence="high",
                       detected_via="careers page")
        else:
            row.update(ats="not-found", careers_url="", confidence="",
                       jobs_source="LinkedIn only" if row.get("linkedin_url") else "", detected_via="")
    elif via in LINKED_VIA and row.get("ats_slug"):
        slug = row["ats_slug"].lower().replace("-", "").replace("_", "")
        if COMEET_UID_ONLY.match(row["ats_slug"]):
            return row
        if not any(t in slug for t in name_tokens(row)) and row.get("confidence") == "high":
            row["confidence"] = "medium - board of parent/other company, verify"
    return row


def domain_label(website: str) -> str:
    host = urlparse(website if "://" in website else "https://" + website).netloc.lower().removeprefix("www.")
    return host.split(".")[0] if host else ""


def board_url(ats: str, slug: str) -> str:
    return {
        "greenhouse": f"https://job-boards.greenhouse.io/{slug}",
        "lever": f"https://jobs.lever.co/{slug}",
        "ashby": f"https://jobs.ashbyhq.com/{slug}",
        "smartrecruiters": f"https://careers.smartrecruiters.com/{slug}",
        "workable": f"https://apply.workable.com/{slug}",
        "breezy": f"https://{slug}.breezy.hr",
        "comeet": f"https://www.comeet.com/jobs/{slug}" if "/" in slug else "",
    }.get(ats, "")


async def run(companies: list[dict], concurrency: int) -> list[dict]:
    det = Detector(concurrency)
    results: list[dict | None] = [None] * len(companies)
    done = 0
    start = time.time()
    queue: asyncio.Queue = asyncio.Queue()
    for i, c in enumerate(companies):
        queue.put_nowait((i, c))

    async def worker():
        nonlocal done
        while True:
            try:
                i, c = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            try:
                results[i] = await asyncio.wait_for(det.detect(c), timeout=900)
            except Exception as e:  # noqa: BLE001
                row = {k: c.get(k, "") for k in OUT_FIELDS}
                row.update({"ats": "not-found", "site_status": f"error: {type(e).__name__}", "careers_url": c.get("careers_url", "")})
                results[i] = row
            done += 1
            if done % 250 == 0:
                print(f"{done}/{len(companies)} done in {time.time() - start:.0f}s", flush=True)

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    await det.client.aclose()
    return results  # type: ignore[return-value]


def write_outputs(rows: list[dict], out_csv: str, out_xlsx: str) -> None:
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        w.writeheader()
        w.writerows(rows)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("openpyxl missing, skipping xlsx", file=sys.stderr)
        return
    wb = Workbook()
    ws = wb.active
    ws.title = "Companies"
    ws.append(OUT_FIELDS)
    for r in rows:
        ws.append([_num(r.get(k, "")) for k in OUT_FIELDS])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
    widths = {"name": 30, "sector": 20, "website": 32, "careers_url": 45, "ats_board_url": 45,
              "ats_api_url": 45, "jobs_source": 18, "confidence": 20, "detected_via": 24}
    for i, k in enumerate(OUT_FIELDS, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(k, 13)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions

    # Summary sheet
    from collections import Counter
    s = wb.create_sheet("Summary")
    s.append(["Job system", "Companies", "With Israeli jobs now"])
    by_ats = Counter(r["ats"] for r in rows)
    with_il = Counter(r["ats"] for r in rows if str(r.get("jobs_israel") or "0") not in ("0", ""))
    for ats, n in by_ats.most_common():
        s.append([ats, n, with_il.get(ats, 0)])
    s.append([])
    s.append(["Total companies", len(rows)])
    s.append([])
    s.append(["Found by", "Companies"])
    by_src = Counter(src for r in rows for src in (r.get("source") or "").split(";") if src)
    for src, n in by_src.most_common():
        s.append([src, n])
    for cell in s[1]:
        cell.font = Font(bold=True)
    s.column_dimensions["A"].width = 22
    s.column_dimensions["B"].width = 12
    s.column_dimensions["C"].width = 22
    wb.save(out_xlsx)


def _num(v):
    return int(v) if isinstance(v, str) and v.isdigit() else v


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", default=os.path.join(ROOT, "data", "companies_seed.csv"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "companies.csv"))
    ap.add_argument("--xlsx", default=os.path.join(ROOT, "data", "companies.xlsx"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=120)
    ap.add_argument("--shard", default="", help="i/n: only check every n-th company starting at i")
    ap.add_argument("--merge", nargs="*", help="merge shard CSVs into the final outputs instead of checking")
    args = ap.parse_args()

    if args.merge:
        with open(args.seed, encoding="utf-8") as fh:
            seed = {r["id"]: r["careers_url"] for r in csv.DictReader(fh)}
        rows = []
        for path in args.merge:
            with open(path, encoding="utf-8") as fh:
                rows += [apply_rules(r, seed.get(r["id"], "")) for r in csv.DictReader(fh)]
        rows.sort(key=lambda r: r["name"].lower())
        write_outputs(rows, args.out, args.xlsx)
        print(f"merged {len(rows)} rows")
        return

    with open(args.seed, encoding="utf-8") as fh:
        companies = list(csv.DictReader(fh))
    if args.limit:
        # Test runs: favour bigger companies so the sample is informative.
        order = {"1,001+": 0, "201-1,000": 1, "": 2, "51-200": 3, "11-50": 4, "1-10": 5}
        companies = sorted(companies, key=lambda c: order.get(c["size"], 9))[: args.limit]
    if args.shard:
        i, n = (int(x) for x in args.shard.split("/"))
        companies = companies[i::n]
    print(f"checking {len(companies)} companies", flush=True)
    rows = asyncio.run(run(companies, args.concurrency))
    rows.sort(key=lambda r: r["name"].lower())
    if args.shard:
        with open(args.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
            w.writeheader()
            w.writerows(rows)
    else:
        write_outputs(rows, args.out, args.xlsx)
    from collections import Counter
    print(Counter(r["ats"] for r in rows).most_common())


if __name__ == "__main__":
    main()
