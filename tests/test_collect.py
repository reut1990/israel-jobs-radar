from jobradar.collect import fresh_techmap_jobs
from jobradar.models import Board, Job


def j(title, company, source, city="Tel Aviv"):
    return Job(title=title, company=company, location=city, url=f"https://x/{source}/{title}", source=source, city=city)


def test_techmap_jobs_missing_from_a_read_board_are_dropped():
    board = Board("comeet", "acme/AA.001", "Acme")
    board_jobs = [j("Backend Engineer", "Acme", "comeet", city="Israel")]
    techmap = [j("Backend Engineer", "Acme", "techmap"),        # still on the board
               j("Old Closed Job Engineer", "Acme", "techmap"),  # gone from the board
               j("Designer", "Other Co", "techmap")]             # company has no board
    kept = fresh_techmap_jobs(techmap, board_jobs, [(board, board_jobs, "")])
    assert sorted(x.title for x in kept) == ["Backend Engineer", "Designer"]


def test_techmap_jobs_kept_when_the_board_failed():
    board = Board("comeet", "acme/AA.001", "Acme")
    techmap = [j("Old Closed Job Engineer", "Acme", "techmap")]
    assert fresh_techmap_jobs(techmap, [], [(board, [], "timeout")]) == techmap
