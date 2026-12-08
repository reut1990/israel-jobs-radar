"""Build the seed list of Israeli tech companies.

Sources:
  1. Israeli Tech Map (github.com/mluggy/techmap, ODbL licence): ~8,000 active
     companies registered in Israel, with website, category and size.
  2. data/supplement.csv: hand-picked companies and Israeli R&D centres of
     multinationals that the tech map is missing.

Output: data/companies_seed.csv (no network needed apart from the git clone).

Usage: python scripts/build_seed.py --techmap /path/to/techmap
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIZES = {"xs": "1-10", "s": "11-50", "m": "51-200", "l": "201-1,000", "xl": "1,001+"}
SEED_FIELDS = [
    "id", "name", "sector", "size", "website", "careers_url", "linkedin_url",
    "hint_ats", "hint_slug", "hint_uid", "source",
]
COMEET_JOB_RE = re.compile(r"comeet\.com/jobs/([^/]+)/([0-9A-F]{2}\.[0-9A-F]{3})", re.I)


def domain(url: str | None) -> str:
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def norm_name(name: str) -> str:
    name = name.lower()
    name = re.sub(r"\b(ltd|inc|israel|technologies|technology|software|group|r&d|labs?)\b", "", name)
    return re.sub(r"[^a-z0-9֐-׿]", "", name)


def comeet_hints(techmap_dir: str) -> dict[str, tuple[str, str]]:
    """Company name -> (comeet slug, comeet uid), taken from the tech map's job CSVs."""
    hints: dict[str, tuple[str, str]] = {}
    for path in glob.glob(os.path.join(techmap_dir, "jobs", "*.csv")):
        with open(path, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                m = COMEET_JOB_RE.search(row.get("url", ""))
                if m:
                    hints.setdefault(row["company"], (m.group(1), m.group(2).upper()))
    return hints


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--techmap", required=True, help="path to a clone of mluggy/techmap")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "companies_seed.csv"))
    args = ap.parse_args()

    categories = json.load(open(os.path.join(args.techmap, "categories.json"), encoding="utf-8"))
    comeet = comeet_hints(args.techmap)

    rows: list[dict] = []
    seen_domains: set[str] = set()
    seen_names: set[str] = set()

    for path in sorted(glob.glob(os.path.join(args.techmap, "companies", "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        if not d.get("isActive"):
            continue
        hint_ats = hint_slug = hint_uid = ""
        if d.get("greenhouseId"):
            hint_ats, hint_slug = "greenhouse", d["greenhouseId"]
        elif d.get("leverId"):
            hint_ats, hint_slug = "lever", d["leverId"]
        elif d.get("breezyId"):
            hint_ats, hint_slug = "breezy", d["breezyId"]
        elif d["name"] in comeet:
            hint_ats = "comeet"
            hint_slug, hint_uid = comeet[d["name"]]
        elif d.get("comeetId"):
            hint_ats, hint_slug = "comeet", d["comeetId"]
        rows.append({
            "id": "il-" + os.path.basename(path)[:-5],
            "name": d["name"].strip(),
            "sector": categories.get(str(d.get("categoryId")), ""),
            "size": SIZES.get(d.get("size") or "", ""),
            "website": d.get("websiteUrl") or "",
            "careers_url": d.get("careersUrl") or "",
            "linkedin_url": f"https://www.linkedin.com/company/{d['linkedinId']}" if d.get("linkedinId") else "",
            "hint_ats": hint_ats, "hint_slug": hint_slug, "hint_uid": hint_uid,
            "source": "techmap",
        })
        if domain(d.get("websiteUrl")):
            seen_domains.add(domain(d.get("websiteUrl")))
        seen_names.add(norm_name(d["name"]))

    added = 0
    with open(os.path.join(ROOT, "data", "supplement.csv"), encoding="utf-8") as fh:
        for i, r in enumerate(csv.DictReader(fh)):
            dom = domain(r["website"])
            if dom in seen_domains or norm_name(r["name"]) in seen_names:
                continue
            seen_domains.add(dom)
            seen_names.add(norm_name(r["name"]))
            rows.append({
                "id": f"sup-{i:04d}", "name": r["name"], "sector": r["sector"], "size": "",
                "website": r["website"], "careers_url": "", "linkedin_url": "",
                "hint_ats": "", "hint_slug": "", "hint_uid": "", "source": "supplement",
            })
            added += 1

    rows.sort(key=lambda r: r["name"].lower())
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SEED_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} companies ({added} from supplement) to {args.out}")


if __name__ == "__main__":
    main()
