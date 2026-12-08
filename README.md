# Israel Jobs Radar

Scans the career pages of Israeli tech companies every hour and shows newly
published jobs on one board, with a free-text job title filter and a
date-posted filter.

**Status: step 1, the company list.** The scanner and the board come next.

## The company list

| File | What it is |
| --- | --- |
| `data/companies.xlsx` / `data/companies.csv` | The list: one row per company, with its job system and where to read its jobs |
| `data/companies_seed.csv` | Company names before job-system detection |
| `data/supplement.csv` | Companies added by hand (e.g. Israeli R&D centres of multinationals, banks, telecoms) |

Columns in `companies.csv`:

- `ats`: the job system: `greenhouse`, `comeet`, `lever`, `workday`, `smartrecruiters`,
  `ashby`, `workable`, `breezy`, `bamboohr`, `hibob`, `teamtailor`, ... ,
  **`own-site`** (jobs only on the company's own site, needs its own scraper) or
  `not-found` (no careers page found).
- `ats_slug`, `ats_board_url`, `ats_api_url`: where the jobs live.
- `jobs_source`: `ATS API` (easy, reliable), `ATS page (scrape)`, `company site only`, `LinkedIn only`.
- `confidence`: `high` when the board is linked from the company's own site or has
  jobs in Israel; `medium - board of parent/other company, verify` when the site links
  to a board with another name (often an acquirer, e.g. CyberArk -> Palo Alto Networks);
  `medium - board linked but unreadable`; `low - verify` when it was only a guess from the
  company name and the company's own site blocked the check.
- `jobs_total`, `jobs_israel`: open jobs on the day of the check.

### How it's built

1. `scripts/build_seed.py` takes the ~8,000 active companies in the
   [Israeli Tech Map](https://github.com/mluggy/techmap) and adds `data/supplement.csv`.
2. `scripts/detect_ats.py` opens each company's website and careers page, looks for
   links to known job systems, then tries the public job-board APIs with slugs
   guessed from the name, and counts open and Israeli jobs.
3. The GitHub Actions workflow `Build company list` runs both and commits the results.

## Data licence

Company data comes from the [Israeli Tech Map](https://github.com/mluggy/techmap)
by mluggy, licensed under the Open Database License (ODbL) v1.0. The derived
list in `data/` is shared under the same licence.
