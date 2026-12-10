from jobradar.dedup import group_duplicates, norm_company, norm_title
from jobradar.models import Job


def job(title, company="Acme", city="Tel Aviv", source="greenhouse", url="", sid=""):
    return Job(title=title, company=company, location=city, url=url, source=source, source_id=sid, city=city)


def test_normalisation():
    assert norm_company("Acme Technologies Ltd.") == norm_company("ACME (Israel)") == "acme"
    assert norm_title("Sr. Backend Engineer - Tel Aviv") == norm_title("Senior Backend Engineer (Hybrid)")
    assert norm_title("Backend Engineer, Herzliya") == "backend engineer"


def test_same_job_on_two_boards_is_kept_once():
    a = job("Senior Backend Engineer", source="comeet", url="https://www.comeet.com/jobs/acme/AA.001/x/BB.123")
    b = job("Senior Backend Engineer", source="techmap", url="https://www.comeet.com/jobs/acme/AA.001/x/BB.123")
    c = job("Sr. Backend Engineer (Hybrid)", source="careers-page", url="https://acme.com/careers/backend")
    groups = group_duplicates([c, b, a])
    assert len(groups) == 1
    assert groups[0][0].source == "comeet"   # the ATS API is the preferred copy


def test_same_position_id_with_different_title_text_is_one_job():
    a = job("Data Engineer", source="comeet", url="https://www.comeet.com/jobs/acme/AA.001/data-engineer/BB.123")
    b = job("Data Engineer – Platform", source="techmap", url="https://www.comeet.com/jobs/Acme/AA.001/data/BB.123")
    assert len(group_duplicates([a, b])) == 1


def test_country_only_location_joins_the_city_one():
    a = job("QA Engineer", city="Haifa")
    b = job("QA Engineer", city="Israel", source="careers-page")
    assert len(group_duplicates([a, b])) == 1


def test_different_jobs_stay_apart():
    jobs = [job("Backend Engineer"), job("Frontend Engineer"), job("Backend Engineer", city="Haifa"),
            job("Backend Engineer", company="Other")]
    assert len(group_duplicates(jobs)) == 4


def test_country_only_is_not_merged_when_city_is_ambiguous():
    jobs = [job("QA Engineer", city="Haifa"), job("QA Engineer", city="Tel Aviv"), job("QA Engineer", city="Israel")]
    assert len(group_duplicates(jobs)) == 3


def test_merged_job_takes_the_earliest_date(tmp_path):
    from jobradar.storage import JobStore
    a = job("Data Engineer", source="comeet", url="https://www.comeet.com/jobs/acme/AA.001/de/BB.123")
    a.posted_at = "2026-12-08"
    b = job("Data Engineer", source="techmap", url="https://www.comeet.com/jobs/acme/AA.001/de/BB.123")
    b.posted_at = "2026-11-24"
    s = JobStore(str(tmp_path / "jobs.csv"))
    s.update(group_duplicates([a, b]), set(), now="2026-12-09T10:00Z")
    assert list(s.rows.values())[0]["posted_at"] == "2026-11-24"
