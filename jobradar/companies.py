"""Turn data/companies.csv (built in step 2) into the list of boards to read."""
from __future__ import annotations

import csv
import re

from .dedup import norm_company
from .models import Board
from .sources import REGISTRY

CAREERS_URL_RE = re.compile(r"career|job|join|hiring|position|opening|vacanc|team|work-with|משרות|דרושים|קריירה",
                            re.I)


def board_for(row: dict) -> Board | None:
    ats, slug = row.get("ats", ""), row.get("ats_slug", "")
    common = dict(company=row["name"], company_size=row.get("size", ""), website=row.get("website", ""))
    if ats in REGISTRY and ats != "careers-page" and slug:
        return Board(ats=ats, slug=slug, board_url=row.get("ats_board_url", ""), api_url=row.get("ats_api_url", ""),
                     **common)
    if ats not in ("own-site", "not-found", "") and row.get("ats_board_url", "").startswith("http"):
        # A job system without a public API: read its board page like a careers page.
        url = row["ats_board_url"]
        return Board(ats="careers-page", slug=url, board_url=url, **{**common, "company_size": ""})
    url = row.get("careers_url", "")
    if ats == "own-site" and url.startswith("http") and CAREERS_URL_RE.search(url):
        return Board(ats="careers-page", slug=url, board_url=url, **common)
    return None


def load_boards(path: str) -> list[Board]:
    """One board per (ats, slug). When several companies point at one board, the
    company whose name looks most like the board's slug gives its name."""
    by_key: dict[tuple[str, str], list[Board]] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            b = board_for(row)
            if b:
                by_key.setdefault(b.key, []).append(b)
    boards = []
    for group in by_key.values():
        slug = re.sub(r"[^a-z0-9]", "", group[0].slug.lower())
        group.sort(key=lambda b: (not (norm_company(b.company) and norm_company(b.company) in slug), len(b.company)))
        boards.append(group[0])
    return boards
