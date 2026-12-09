from jobradar.dedup import group_duplicates
from jobradar.export import build, job_date
from jobradar.models import Job
from jobradar.storage import JobStore


def test_job_date_prefers_an_earlier_published_date():
    assert job_date("2026-12-09T10:17Z", "2026-12-01") == "2026-12-01T00:00Z"
    assert job_date("2026-12-09T10:17Z", "2026-12-09") == "2026-12-09T10:17Z"
    assert job_date("2026-12-09T10:17Z", "") == "2026-12-09T10:17Z"


def test_export_marks_jobs_from_the_first_run_and_sorts_newest_first(tmp_path):
    s = JobStore(str(tmp_path / "jobs.csv"))
    a = Job("Old Job Engineer", "Acme", "Tel Aviv", "https://x/a", "comeet", city="Tel Aviv")
    s.update(group_duplicates([a]), set(), now="2026-12-09T09:30Z")
    b = Job("New Job Engineer", "Acme", "Haifa", "https://x/b", "comeet", city="Haifa")
    s.update(group_duplicates([a, b]), set(), now="2026-12-09T10:17Z")
    data = build(s, "2026-12-09T10:17Z")
    rows = [dict(zip(data["fields"], r)) for r in data["jobs"]]
    assert [r["title"] for r in rows] == ["New Job Engineer", "Old Job Engineer"]
    assert rows[0]["since"] == 0 and rows[1]["since"] == 1
