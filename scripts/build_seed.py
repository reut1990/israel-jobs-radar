"""Build the seed list of Israeli tech companies.

Sources:
  1. Israeli Tech Map (github.com/mluggy/techmap, ODbL licence): ~8,000 active
     companies registered in Israel, with website, category and size.
  2. data/supplement.csv: hand-picked companies and Israeli R&D centres of
     multinationals that the tech map is missing.
  3. data/discovered.csv: companies found by scripts/discover_companies.py
     (job boards with Israeli jobs seen on the web, and Wikidata).
Companies already in the previous companies_seed.csv are always kept, so the
list only grows.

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

    # Companies found by scripts/discover_companies.py (job boards on the web, Wikidata).
    def name_keys(name: str) -> list[str]:
        squashed = re.sub(r"[^a-z0-9\u0590-\u05ff]", "", name.lower())
        keys = {norm_name(name), squashed, squashed.rstrip("0123456789"),
                norm_name(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name))}
        return [k for k in keys if k]

    by_name: dict[str, dict] = {}
    for r in rows:
        for k in name_keys(r["name"]):
            by_name.setdefault(k, r)
    by_domain = {domain(r["website"]): r for r in rows if domain(r["website"])}
    discovered = 0
    disc_path = os.path.join(ROOT, "data", "discovered.csv")
    if os.path.exists(disc_path):
        with open(disc_path, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ats, slug = r.get("ats", ""), r.get("ats_slug", "")
                uid = ""
                if ats == "comeet" and "/" in slug:
                    slug, uid = slug.split("/", 1)
                keys = name_keys(r["name"]) + ([norm_name(slug.replace("-", " ").replace("_", " "))] if slug else [])
                match = next((by_name[k] for k in keys if k in by_name), None) or by_domain.get(domain(r.get("website")))
                if match:
                    # Already listed: add the job board we found if it had none.
                    if ats and not match["hint_ats"]:
                        match.update(hint_ats=ats, hint_slug=slug, hint_uid=uid)
                    if r["source"] not in match["source"]:
                        match["source"] += ";" + r["source"]
                    continue
                key = f"{ats}-{slug}-{uid}" if ats else domain(r.get("website"))
                row = {
                    "id": "disc-" + re.sub(r"[^a-z0-9.-]", "-", key.lower()).strip("-"),
                    "name": r["name"], "sector": r.get("sector", ""), "size": "",
                    "website": r.get("website", ""), "careers_url": "", "linkedin_url": "",
                    "hint_ats": ats, "hint_slug": slug, "hint_uid": uid, "source": r["source"],
                }
                rows.append(row)
                for k in name_keys(r["name"]):
                    by_name.setdefault(k, row)
                if domain(row["website"]):
                    by_domain[domain(row["website"])] = row
                discovered += 1

    # The list only grows: keep every company from the previous seed, even if a
    # source dropped it (e.g. it left the tech map).
    kept = 0
    if os.path.exists(args.out):
        ids = {r["id"] for r in rows}
        with open(args.out, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["id"] not in ids:
                    rows.append({k: r.get(k, "") for k in SEED_FIELDS})
                    ids.add(r["id"])
                    kept += 1

    rows.sort(key=lambda r: r["name"].lower())
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SEED_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} companies ({added} from supplement, {discovered} discovered, "
          f"{kept} kept from the previous list) to {args.out}")


if __name__ == "__main__":
    main()
