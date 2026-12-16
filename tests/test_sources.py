"""Each source parses a sample of its real API response shape (no network)."""
import asyncio

import httpx

from jobradar.http import Http
from jobradar.models import Board
from jobradar.sources import REGISTRY
from jobradar.sources.careers_page import jobs_from_jsonld, jobs_from_links
from jobradar.sources.workday import _israel_facets

BOARD = Board(ats="careers-page", slug="acme", company="Acme", company_size="11-50")


def run_with(responses: dict, board: Board):
    """Run a source's fetch against canned responses keyed by URL substring."""
    def handler(request: httpx.Request):
        for part, body in responses.items():
            if part in str(request.url):
                if isinstance(body, str):
                    return httpx.Response(200, text=body)
                return httpx.Response(200, json=body)
        return httpx.Response(404)

    async def go():
        async with Http() as http:
            http.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            return await REGISTRY[board.ats].fetch(board, http)
    return asyncio.run(go())


def test_greenhouse():
    data = {"jobs": [{"id": 7, "title": "Backend Engineer", "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/7",
                      "location": {"name": "Tel Aviv, Israel"}, "first_published": "2026-12-01T08:00:00-05:00"}]}
    [j] = run_with({"boards-api.greenhouse.io/v1/boards/acme/jobs": data}, Board("greenhouse", "acme", "Acme"))
    assert (j.title, j.location, j.source_id, j.posted_at) == ("Backend Engineer", "Tel Aviv, Israel", "7", "2026-12-01")


def test_lever_uses_country_code():
    data = [{"id": "abc", "text": "QA Lead", "hostedUrl": "https://jobs.lever.co/acme/abc", "country": "IL",
             "categories": {"location": "Remote", "team": "R&D"}, "createdAt": 1764576000000}]
    [j] = run_with({"api.lever.co/v0/postings/acme": data}, Board("lever", "acme", "Acme"))
    assert "Israel" in j.location and j.department == "R&D" and j.posted_at == "2025-12-01"


def test_comeet_api():
    data = [{"uid": "BB.123", "name": "Data Analyst", "department": "BI",
             "location": {"name": "Herzliya", "city": "Herzliya", "country": "IL"},
             "url_comeet_hosted_page": "https://www.comeet.com/jobs/acme/AA.001/data-analyst/BB.123",
             "time_updated": "2026-12-05T10:00:00Z"}]
    board = Board("comeet", "acme/AA.001", "Acme", api_url="https://www.comeet.co/careers-api/2.0/company/AA.001/positions?token=ABCDEF123456")
    [j] = run_with({"careers-api/2.0/company/AA.001": data}, board)
    assert j.source_id == "BB.123" and "Israel" in j.location and j.url.endswith("/BB.123")


def test_smartrecruiters_pages_israeli_jobs():
    data = {"totalFound": 1, "content": [{"id": "99", "name": "Sales Rep", "releasedDate": "2026-11-30T00:00:00Z",
                                          "location": {"city": "Petah Tikva", "country": "il"}}]}
    [j] = run_with({"api.smartrecruiters.com/v1/companies/acme/postings": data}, Board("smartrecruiters", "acme", "Acme"))
    assert j.location == "Petah Tikva, Israel" and j.url == "https://jobs.smartrecruiters.com/acme/99"


def test_ashby_and_workable():
    ash = {"jobs": [{"id": "u1", "title": "PM", "location": "Tel Aviv", "jobUrl": "https://jobs.ashbyhq.com/acme/u1",
                     "isListed": True}, {"id": "u2", "title": "Hidden", "isListed": False}]}
    assert [j.title for j in run_with({"api.ashbyhq.com": ash}, Board("ashby", "acme", "Acme"))] == ["PM"]
    wk = {"jobs": [{"title": "Designer", "shortcode": "S1", "city": "Haifa", "country": "Israel",
                    "url": "https://apply.workable.com/j/S1"}]}
    [j] = run_with({"apply.workable.com/api/v1/widget/accounts/acme": wk}, Board("workable", "acme", "Acme"))
    assert j.location == "Haifa, Israel"


def test_workday_finds_israel_location_filter():
    facets = [{"facetParameter": "locationMainGroup", "values": [
        {"facetParameter": "locationCountry", "values": [
            {"descriptor": "United States of America", "id": "us1", "count": 300},
            {"descriptor": "Israel", "id": "il1", "count": 12}]}]}]
    assert _israel_facets(facets) == {"locationCountry": ["il1"]}


def test_careers_page_jsonld():
    html = """<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",
      "title":"Embedded Engineer","url":"/careers/embedded","datePosted":"2026-12-02",
      "jobLocation":{"@type":"Place","address":{"addressLocality":"Yokneam","addressCountry":"IL"}}}</script>"""
    [j] = jobs_from_jsonld(html, "https://acme.co.il/careers", BOARD)
    assert j.url == "https://acme.co.il/careers/embedded" and "Yokneam" in j.location


def test_careers_page_links():
    html = """
      <a href="/careers">Careers</a>
      <a href="/careers/all">View all jobs</a>
      <a href="/careers/senior-devops-engineer">Senior DevOps Engineer <span>Tel Aviv</span></a>
      <a href="/jobs/product-manager">Product Manager</a>
      <a href="/blog/how-we-hire">How we hire</a>
      <a href="https://www.comeet.com/jobs/acme/AA.001/qa-engineer/BB.777">QA Engineer</a>"""
    jobs = jobs_from_links(html, "https://acme.com/careers", BOARD)
    assert sorted(j.title for j in jobs) == ["Product Manager", "QA Engineer", "Senior DevOps Engineer"]
    assert {j.title: j.location for j in jobs}["Senior DevOps Engineer"] == "Tel Aviv"


def test_careers_page_links_skips_foreign_pages_for_unknown_locations():
    html = """<p>Offices in New York and London</p>
      <a href="/jobs/product-manager">Product Manager</a>
      <a href="/jobs/backend-engineer">Backend Engineer - Tel Aviv</a>"""
    jobs = jobs_from_links(html, "https://acme.com/careers", BOARD)
    assert [j.title for j in jobs] == ["Backend Engineer - Tel Aviv"]


def test_workday_posted_on():
    from datetime import datetime, timezone
    from jobradar.sources.workday import posted_date
    today = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert posted_date("Posted Today", today) == "2026-12-09"
    assert posted_date("Posted Yesterday", today) == "2026-12-08"
    assert posted_date("Posted 3 Days Ago", today) == "2026-12-06"
    assert posted_date("Posted 30+ Days Ago", today) == ""


def test_careers_page_job_date():
    from jobradar.sources.careers_page import date_from_job_page
    ld = '<script type="application/ld+json">{"@type":"JobPosting","title":"X","datePosted":"2026-12-07T11:19:40-05:00"}</script>'
    assert date_from_job_page(ld) == "2026-12-07"
    assert date_from_job_page('<small><time datetime="2026-11-30T10:00">Posted Nov 30</time></small>') == "2026-11-30"
    assert date_from_job_page("<p>no date</p>") == ""


def test_workday_job_page_date():
    from jobradar.models import Job
    url = "https://acme.wd5.myworkdayjobs.com/careers/job/Israel---Haifa/Engineer_123"
    job = Job("Engineer", "Acme", "Haifa", url, "workday")

    def handler(request):
        assert str(request.url).endswith("/wday/cxs/acme/careers/job/Israel---Haifa/Engineer_123")
        return httpx.Response(200, json={"jobPostingInfo": {"startDate": "2026-10-02", "jobDescription": "<p>Build things</p>"}})

    async def go():
        async with Http() as http:
            http.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            return await REGISTRY["workday"].details(job, http)
    assert asyncio.run(go()) == ("2026-10-02", "<p>Build things</p>")
