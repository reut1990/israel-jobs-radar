from jobradar.dedup import group_duplicates
from jobradar.models import Job
from jobradar.storage import JobStore


def j(title, company="Acme", url=""):
    return Job(title=title, company=company, location="Tel Aviv", url=url or f"https://x.co/{title}",
               source="greenhouse", city="Tel Aviv")


def test_first_seen_is_kept_and_missing_jobs_close(tmp_path):
    path = str(tmp_path / "jobs.csv")
    s = JobStore(path)
    assert s.update(group_duplicates([j("A"), j("B")]), set(), now="2026-12-01T10:00Z")["new"] == 2
    s.save()

    s = JobStore(path)
    counts = s.update(group_duplicates([j("A"), j("C")]), set(), now="2026-12-02T10:00Z")
    s.save()
    assert counts == {"new": 1, "open": 2, "closed_now": 1}
    rows = {r["title"]: r for r in JobStore(path).rows.values()}
    assert rows["A"]["first_seen"] == "2026-12-01T10:00Z" and rows["A"]["last_seen"] == "2026-12-02T10:00Z"
    assert rows["B"]["status"] == "closed"
    assert rows["C"]["first_seen"] == "2026-12-02T10:00Z"


def test_jobs_of_a_failed_board_stay_open(tmp_path):
    path = str(tmp_path / "jobs.csv")
    s = JobStore(path)
    s.update(group_duplicates([j("A", company="Down Co")]), set(), now="2026-12-01T10:00Z")
    counts = s.update([], {"down"}, now="2026-12-02T10:00Z")
    assert counts["closed_now"] == 0


def test_title_edit_keeps_first_seen_via_url(tmp_path):
    s = JobStore(str(tmp_path / "jobs.csv"))
    s.update(group_duplicates([j("Backend Dev", url="https://x.co/jobs/1")]), set(), now="2026-12-01T10:00Z")
    s.update(group_duplicates([j("Backend Developer", url="https://x.co/jobs/1")]), set(), now="2026-12-02T10:00Z")
    rows = list(s.rows.values())
    assert len(rows) == 1 and rows[0]["first_seen"] == "2026-12-01T10:00Z"
