# Israel Jobs Radar

Scans the career pages of Israeli tech companies every hour and shows newly
published jobs on one board, with a free-text job title filter and a
date-posted filter.

**Status: step 5, the job board.**

## The company list

| File | What it is |
| --- | --- |
| `data/companies.xlsx` / `data/companies.csv` | The list: one row per company, with its job system and where to read its jobs |
| `data/companies_seed.csv` | Company names before job-system detection |
| `data/supplement.csv` | Companies added by hand (e.g. Israeli R&D centres of multinationals, banks, telecoms) |
| `data/discovered.csv` | Companies found automatically (job boards with Israeli jobs, Wikidata) |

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

1. `scripts/discover_companies.py` finds companies the tech map doesn't have, for free:
   - **Job boards on the web**: the [Common Crawl](https://commoncrawl.org) URL index lists
     the Greenhouse, Lever, Ashby, Comeet, Workable, Breezy, SmartRecruiters and Workday
     boards it has crawled. Every board we don't have yet is read, and kept if it has a job in Israel.
   - **Wikidata**: companies registered or headquartered in Israel in a tech industry, with a website.

   New companies are appended to `data/discovered.csv`, which is never trimmed.
2. `scripts/build_seed.py` merges the ~8,000 active companies in the
   [Israeli Tech Map](https://github.com/mluggy/techmap), `data/supplement.csv` and
   `data/discovered.csv`, and keeps every company from the previous list, so **the list only grows**.
   The `source` column says where each company came from (`techmap`, `supplement`,
   `wikidata`, `commoncrawl:<job system>`, or several joined with `;`).
3. `scripts/detect_ats.py` opens each company's website and careers page, looks for
   links to known job systems, then tries the public job-board APIs with slugs
   guessed from the name, and counts open and Israeli jobs.
4. The GitHub Actions workflow `Build company list` runs all three every Sunday
   (and by hand) and commits the results.

## The job collector

`python -m jobradar.collect --techmap <path to a techmap clone>` reads every board in
`data/companies.csv`, keeps the jobs located in Israel, removes duplicates and updates
`data/jobs.csv`. The GitHub Actions workflow `Collect jobs` runs it every hour and
commits the results. GitHub often skips scheduled runs, so the schedule fires every 20
minutes and a run skips itself when the last collection is under 45 minutes old. It can also be run by hand from the Actions tab. A run takes about a minute,
well inside the free Actions minutes of a public repository.

| File | What it is |
| --- | --- |
| `data/jobs.csv` | One row per job: title, company, location, city, link, sources, `posted_at` (when the job system says), `first_seen` (time of the run that first found it), `last_seen` (day), `status` (open/closed), `closed_at` |
| `data/changes/YYYY-MM.csv` | Log of every change, one row per job per run: `new`, `closed` or `reopened`, with the run time |
| `data/last_run.json` | Counts from the last run: jobs per source, duplicates removed, read failures |

How the code is split (`jobradar/`):

| Module | Job |
| --- | --- |
| `models.py` | The shared `Board`, `Job` and `StoredJob` types |
| `companies.py` | Turns the company list into boards to read (one per job-system board, shared boards read once) |
| `http.py` | One HTTP client for everything: connection pooling, per-host limits, retries |
| `sources/` | One module per job system: `greenhouse`, `comeet`, `lever`, `ashby`, `workday`, `smartrecruiters`, `workable`, `breezy`, `recruitee`, `bamboohr`, `personio`, `pinpoint`, `rippling`, `hibob`, `gem`, `eightfold`, plus `careers_page` (companies with jobs only on their own site, and job systems without an API) and `techmap` (jobs listed in the Israeli Tech Map) |
| `locations.py` | Decides whether a location is in Israel and maps city spellings (English and Hebrew) to one name |
| `dedup.py` | Merges the same job seen on several sources (see below) |
| `enrich.py` | Reads a job's own page once, for its date and description, when the list API has neither |
| `describe.py` | Turns a description into one summary sentence |
| `skills.py` | The skills list and the keyword matching |
| `storage.py` | Keeps `first_seen` across runs and marks jobs closed when they disappear |
| `changes.py` | Appends each run's new / closed / reopened jobs to the monthly change log |
| `collect.py` | Runs it all and writes the report |

**Duplicates.** The same job is stored once when it appears on several sources.
Two jobs are the same when they share a posting id or URL (a Comeet position listed on
Comeet and in the Tech Map), or the same normalised company + title + city ("Sr. Backend
Engineer (Hybrid)" at "Acme Ltd" in "תל אביב-יפו" = "Senior Backend Engineer" at "Acme"
in "Tel Aviv"). A job that only says "Israel" joins the one same-titled job that names a
city. The details come from the most reliable source (job-system API, then Tech Map,
then careers page), and the other links are kept in `other_urls`.

**Closed jobs.** A job missing from a run is marked closed, unless its company's board
failed to load in that run (so a site being down does not close its jobs). Closed jobs
are dropped after 60 days. Tech Map jobs of a company whose job-system board was read are
kept only if the board lists them too, since the Tech Map can be a few days old.

**Careers-page reader limits.** It reads the page HTML without a browser, so pages
that load their job list with JavaScript give nothing. It uses schema.org job data when
the page has it, and otherwise links that look like job postings.

Tests: `python -m pytest tests`.

## The job board

`site/` is a static page published on GitHub Pages by the workflow `Publish job board`
after every hourly collection: a job-title search, a "posted" filter (today, 3, 7 or 30
days, any time), newest jobs first with "Load more", and a NEW tag for jobs found in the
last 24 hours. Apply opens the job in a new tab. Filters are kept in the address, so a
search can be shared.

| File | Job |
| --- | --- |
| `jobradar/export.py` | Writes the open jobs to `site/data/jobs.json` (built at publish time, not committed) |
| `site/index.html`, `site/css/style.css` | The page and its look (light and dark) |
| `site/js/data.js` | Loads the jobs |
| `site/js/filters.js` | Title search and posted filter |
| `site/js/format.js` | Dates in the reader's time zone |
| `site/js/render.js` | Job cards |
| `site/js/main.js` | Wires it together |

A job's date is the earliest publish date any of its sources gives (job-system APIs,
the Tech Map's date for the job, or the job's own page for Workday, BambooHR and careers
pages, read once per job by `jobradar/enrich.py`), if that is earlier than when the
collector first found it; otherwise the first-seen time. The stored date never moves
forward: Comeet only reports when a job was last edited, so a later edit must not make
an old job look new. Jobs that were already open
on the first run and have no published date show "Seen since <date>".

Under each job the board shows a one-sentence summary and up to 8 skills. Both are
made for free from the job's description, with no AI: the summary is the first good
sentence under a heading such as "About the role" or "Responsibilities" (or the first
"We're looking for..." sentence), skipping company blurbs and benefits; the skills are
the names from `jobradar/skills.py` (English and Hebrew) found in the text, with the
ones listed under "Requirements" first. The description itself is not stored. Jobs whose
source gives no description (Tech Map/LinkedIn, HiBob, Rippling, Pinpoint, Eightfold)
show neither. Up to 800 job pages are read per run, so Workday and careers-page jobs
fill in over the first few runs.

Preview locally: `python -m jobradar.export && python -m http.server -d site`.
JS tests: `node --test tests/js/*.test.mjs`.

## Data licence

Company data comes from the [Israeli Tech Map](https://github.com/mluggy/techmap)
by mluggy, licensed under the Open Database License (ODbL) v1.0. The derived
list in `data/` is shared under the same licence.
