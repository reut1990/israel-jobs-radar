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
    assert counts == {"new": 1, "reopened": 0, "open": 2, "closed_now": 1}
    assert sorted((k, r["title"]) for k, r in s.changes) == [("closed", "B"), ("new", "C")]
    rows = {r["title"]: r for r in JobStore(path).rows.values()}
    assert rows["A"]["first_seen"] == "2026-12-01T10:00Z" and rows["A"]["last_seen"] == "2026-12-02"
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


def test_reopened_job_keeps_first_seen_and_is_logged(tmp_path):
    s = JobStore(str(tmp_path / "jobs.csv"))
    s.update(group_duplicates([j("A")]), set(), now="2026-12-01T10:00Z")
    s.update([], set(), now="2026-12-01T11:00Z")
    counts = s.update(group_duplicates([j("A")]), set(), now="2026-12-01T12:00Z")
    assert counts["reopened"] == 1 and [k for k, _ in s.changes] == ["reopened"]
    assert list(s.rows.values())[0]["first_seen"] == "2026-12-01T10:00Z"


def test_change_log_is_appended_per_month(tmp_path):
    from jobradar.changes import append_changes
    s = JobStore(str(tmp_path / "jobs.csv"))
    s.update(group_duplicates([j("A")]), set(), now="2026-12-01T10:00Z")
    append_changes(str(tmp_path / "changes"), "2026-12-01T10:00Z", s.changes)
    s.update([], set(), now="2026-12-01T11:00Z")
    path = append_changes(str(tmp_path / "changes"), "2026-12-01T11:00Z", s.changes)
    lines = open(path).read().splitlines()
    assert path.endswith("2026-12.csv") and len(lines) == 3
    assert lines[1].split(",")[1] == "new" and lines[2].split(",")[1] == "closed"


def test_posted_date_never_moves_forward(tmp_path):
    s = JobStore(str(tmp_path / "jobs.csv"))
    a = j("A")
    a.posted_at = "2026-11-20"
    s.update(group_duplicates([a]), set(), now="2026-12-01T10:00Z")
    b = j("A")
    b.posted_at = "2026-12-09"     # Comeet's date is the last edit: it moves when the job is edited
    s.update(group_duplicates([b]), set(), now="2026-12-09T10:00Z")
    assert list(s.rows.values())[0]["posted_at"] == "2026-11-20"
