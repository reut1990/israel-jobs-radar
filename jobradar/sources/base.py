"""What every job source looks like, and the registry of sources by ATS name."""
from __future__ import annotations

from datetime import datetime, timezone

from ..http import Http
from ..models import Board, Job

REGISTRY: dict[str, "Source"] = {}


class Source:
    """Reads the open jobs of one board. Subclasses set `ats` and implement `fetch`.

    `fetch` returns every job it can read (Israeli or not: the collector keeps the
    Israeli ones) and raises http.FetchError when the board cannot be read, so the
    collector knows not to mark that company's jobs as closed.
    """

    ats: str = ""

    async def fetch(self, board: Board, http: Http) -> list[Job]:
        raise NotImplementedError

    async def details(self, job: Job, http: Http) -> tuple[str, str]:
        """(publish date, description) read from the job's own page, for sources whose
        job list lacks them. Sources without such a page keep this default."""
        return "", ""


def register(cls: type[Source]) -> type[Source]:
    REGISTRY[cls.ats] = cls()
    return cls


def iso_date(value) -> str:
    """Turn the date formats sources use (ISO strings, epoch ms/s) into YYYY-MM-DD."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 10**11 else value
        return datetime.fromtimestamp(secs, tz=timezone.utc).strftime("%Y-%m-%d")
    s = str(value).strip()
    return s[:10] if len(s) >= 10 and s[4] == "-" else ""


def join(*parts) -> str:
    """Join location parts with ", ", dropping empty and repeated pieces."""
    seen: list[str] = []
    for p in parts:
        if not isinstance(p, str):
            continue
        for piece in p.split(","):
            piece = piece.strip()
            if piece and piece.lower() not in (x.lower() for x in seen):
                seen.append(piece)
    return ", ".join(seen)
