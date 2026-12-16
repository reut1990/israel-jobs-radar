"""A simple reader for companies whose jobs are only on their own careers page.

It is used for "own-site" companies and for job systems without a public API
(iCims, Oracle, SuccessFactors, Teamtailor, ...). It reads the page HTML (no
browser, so pages that build the job list with JavaScript give nothing) and:

  1. takes schema.org JobPosting data (JSON-LD) when the page has it: this is
     exact, with title, link, location and date;
  2. otherwise takes links that look like job postings: the link goes to a job
     page (/jobs/..., /position/..., /careers/<name>, a known ATS job URL) and its
     text looks like a job title (contains a role word such as engineer,
     developer, manager, מפתח/ת, ...).

Links give no reliable location. A link job is kept when its own text names an
Israeli city, or when the company is small (<= 500 people, almost all Israeli
startups in the Tech Map) and the page names no place outside Israel.
"""
from __future__ import annotations

import html as htmllib
import json
import re
from urllib.parse import urljoin, urlparse

from ..http import Http
from ..locations import israeli_city
from ..models import Board, Job
from .base import Source, iso_date, join, register

JSONLD_RE = re.compile(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)
ANCHOR_RE = re.compile(r"<a\b([^>]*?)href\s*=\s*[\"']([^\"'#]+)[\"']([^>]*)>(.*?)</a>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")
SCRIPT_RE = re.compile(r"<(script|style|noscript)\b.*?</\1>", re.S | re.I)

JOB_PATH_RE = re.compile(
    r"/(jobs?|positions?|openings?|vacanc(?:y|ies)|careers?|career-opportunities|join-us|job-details?|"
    r"requisitions?|משרות|משרה|דרושים)/[^/?#]{3,}|comeet\.com/jobs/.+/[0-9a-f]{2}\.[0-9a-f]{3}/.+/|"
    r"greenhouse\.io/[^/]+/jobs/\d+|lever\.co/[^/]+/[0-9a-f-]{36}|ashbyhq\.com/[^/]+/[0-9a-f-]{36}|"
    r"[?&](gh_jid|jobid|job_id|positionid|id)=",
    re.I,
)
ROLE_RE = re.compile(
    r"\b(engineer|developer|programmer|architect|manager|director|head of|lead|leader|analyst|scientist|"
    r"researcher|designer|specialist|consultant|representative|executive|officer|administrator|admin|"
    r"technician|operator|coordinator|accountant|controller|counsel|lawyer|attorney|recruiter|"
    r"partner|associate|intern|student|devops|sre|qa|tester|writer|editor|marketer|marketing|sales|"
    r"support|success|account|product|data|vp|cto|cfo|ceo|bookkeeper|assistant|nurse|physician|"
    r"chemist|biologist|planner|buyer|expert|owner|agent|advisor|strategist|producer|animator|"
    r"מהנדס|מהנדסת|מפתח|מפתחת|מתכנת|מתכנתת|מנהל|מנהלת|אנליסט|אנליסטית|רכז|רכזת|נציג|נציגת|"
    r"טכנאי|טכנאית|מעצב|מעצבת|חוקר|חוקרת|ראש צוות|סטודנט|סטודנטית|בודק|בודקת|יועץ|יועצת|מזכיר|מזכירה|"
    r"איש|אשת|ר\"צ)\b",
    re.I,
)
NOT_A_JOB_RE = re.compile(
    r"^(see|view|browse|explore|all|open|our|search|apply|join|careers?|jobs?|positions?|learn|read|"
    r"back|next|more|home|life at|culture|benefits|why|meet|internships? program|לכל|כל המשרות|הגש)\b",
    re.I,
)
MORE_JOBS_RE = re.compile(r"open (positions|roles|jobs)|all (jobs|positions|openings)|view (jobs|openings|"
                          r"positions)|see (all )?(open )?(jobs|positions|openings)|job openings|משרות פתוחות|"
                          r"לכל המשרות", re.I)
FOREIGN_RE = re.compile(
    r"\b(new york|san francisco|london|berlin|paris|boston|austin|seattle|chicago|toronto|"
    r"bangalore|bengaluru|singapore|sydney|amsterdam|madrid|warsaw|kyiv|kiev|bucharest|"
    r"munich|dublin|united states|united kingdom|usa|germany|india|poland|ukraine|romania|"
    r"new jersey|california|texas|florida|massachusetts|virginia|georgia|illinois|ohio|pennsylvania|"
    r"north carolina|arizona|colorado|minnesota|michigan|maryland|connecticut|"
    r"remote\s*[-–(,]\s*(us|usa|uk|eu|emea|europe))\b",
    re.I,
)
SMALL_SIZES = {"1-10", "11-50", "51-200", "201-500", "1-50", "s", "xs", "m"}


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(TAG_RE.sub(" ", fragment))).strip()


def _walk_jsonld(node):
    if isinstance(node, list):
        for n in node:
            yield from _walk_jsonld(n)
    elif isinstance(node, dict):
        t = node.get("@type")
        if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
            yield node
        for key in ("@graph", "itemListElement", "item", "mainEntity"):
            if key in node:
                yield from _walk_jsonld(node[key])


def _jsonld_location(p: dict) -> str:
    parts = []
    locs = p.get("jobLocation") or []
    for loc in locs if isinstance(locs, list) else [locs]:
        addr = (loc or {}).get("address") or {}
        if isinstance(addr, str):
            parts.append(addr)
            continue
        country = addr.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        parts += [addr.get("addressLocality"), addr.get("addressRegion"), country]
    if (p.get("jobLocationType") or "").upper() == "TELECOMMUTE":
        req = p.get("applicantLocationRequirements") or {}
        parts.append("Remote " + (req.get("name", "") if isinstance(req, dict) else ""))
    return join(*[x if isinstance(x, str) else "" for x in parts])


def jobs_from_jsonld(html: str, page_url: str, board: Board) -> list[Job]:
    jobs = []
    for block in JSONLD_RE.findall(html):
        try:
            data = json.loads(htmllib.unescape(block.strip()))
        except ValueError:
            continue
        for p in _walk_jsonld(data):
            title = _text(str(p.get("title") or p.get("name") or ""))
            if not title:
                continue
            jobs.append(Job(
                title=title,
                company=board.company,
                location=_jsonld_location(p),
                url=urljoin(page_url, str(p.get("url") or page_url)),
                source="careers-page",
                posted_at=iso_date(p.get("datePosted")),
                description=str(p.get("description") or ""),
            ))
    return jobs


def jobs_from_links(html: str, page_url: str, board: Board) -> list[Job]:
    body = SCRIPT_RE.sub(" ", html)
    page_text = _text(body)
    small = board.company_size.lower() in SMALL_SIZES and board.ats == "careers-page"
    page_is_local = small and not FOREIGN_RE.search(page_text)
    jobs: dict[str, Job] = {}
    for _, href, _, inner in ANCHOR_RE.findall(body):
        url = urljoin(page_url, htmllib.unescape(href.strip()))
        if not url.startswith("http") or url.rstrip("/") == page_url.rstrip("/"):
            continue
        if not JOB_PATH_RE.search(url):
            continue
        text = _text(inner)
        if not (3 <= len(text) <= 160) or NOT_A_JOB_RE.search(text) or not ROLE_RE.search(text):
            continue
        city = israeli_city(text)
        if not city and FOREIGN_RE.search(text):
            continue
        if not city and not page_is_local:
            continue
        # A job card's link often holds title + location + team in separate elements:
        # the title is the first piece that reads like a role.
        pieces = [p for p in (_text(x) for x in re.split(r"<[^>]+>|\s[|•·]\s", inner)) if p]
        title = next((p for p in pieces if ROLE_RE.search(p)), text)[:120]
        title = re.sub(r"[\s>»›→|·•-]+$", "", title).strip()
        key = url.split("?")[0].rstrip("/")
        if key not in jobs:
            jobs[key] = Job(title=title, company=board.company, location=city or "Israel", url=url,
                            source="careers-page")
    return list(jobs.values())


TIME_RE = re.compile(r"<time[^>]+datetime=[\"'](\d{4}-\d{2}-\d{2})", re.I)
META_DATE_RE = re.compile(r"(?:datePosted|date_posted|article:published_time)[\"']?\s*(?:content=|:)\s*[\"'](\d{4}-\d{2}-\d{2})", re.I)


MAIN_RE = re.compile(r"<(main|article)\b[^>]*>(.*?)</\1>", re.S | re.I)
CHROME_RE = re.compile(r"<(header|footer|nav|aside|form)\b.*?</\1>", re.S | re.I)


def date_from_job_page(html: str) -> str:
    """Publish date on a job's own page: schema.org datePosted, else a <time> tag."""
    return details_from_job_page(html)[0]


def details_from_job_page(html: str) -> tuple[str, str]:
    """(publish date, description) from a job's own page: schema.org JobPosting data
    when the page has it, else a <time> tag and the page's main text."""
    date, description = "", ""
    for block in JSONLD_RE.findall(html):
        try:
            data = json.loads(htmllib.unescape(block.strip()))
        except ValueError:
            continue
        for p in _walk_jsonld(data):
            date = date or iso_date(p.get("datePosted"))
            description = description or str(p.get("description") or "")
    if not date:
        m = META_DATE_RE.search(html) or TIME_RE.search(html)
        date = m.group(1) if m else ""
    if not description:
        body = SCRIPT_RE.sub(" ", html)
        main = MAIN_RE.search(body)
        description = CHROME_RE.sub(" ", main.group(2) if main else body)[:200_000]
    return date, description


@register
class CareersPage(Source):
    ats = "careers-page"

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        url = board.board_url or board.slug
        html, final = await http.get_text(url)
        jobs = jobs_from_jsonld(html, final, board) or jobs_from_links(html, final, board)
        if jobs:
            return jobs
        # One more page: the "open positions" link on the careers page, if any.
        host = urlparse(final).netloc
        for _, href, _, inner in ANCHOR_RE.findall(SCRIPT_RE.sub(" ", html)):
            nxt = urljoin(final, htmllib.unescape(href.strip()))
            if MORE_JOBS_RE.search(_text(inner)) and urlparse(nxt).netloc == host and nxt.rstrip("/") != final.rstrip("/"):
                html2, final2 = await http.get_text(nxt)
                return jobs_from_jsonld(html2, final2, board) or jobs_from_links(html2, final2, board)
        return []

    async def details(self, job: Job, http: Http) -> tuple[str, str]:
        html, _ = await http.get_text(job.url)
        return details_from_job_page(html)
