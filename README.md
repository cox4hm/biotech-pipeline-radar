# Biotech Pipeline Radar

[![Tests](https://github.com/cox4hm/biotech-pipeline-radar/actions/workflows/tests.yml/badge.svg)](https://github.com/cox4hm/biotech-pipeline-radar/actions/workflows/tests.yml)

**Where are new medicines being tested right now, and which are closest to reaching patients?**

A live dashboard built on every active study on ClinicalTrials.gov plus FDA drug-shortage and recall data,
refreshed automatically every day and written so that anyone, not just scientists, can follow it.

**Live demo:** https://biotech-radar-cox4hm.northcentralus.cloudapp.azure.com

![The Biotech Pipeline Radar: a ranked heat map of the 50 diseases with the most active trials](docs/screenshot.png)

## What it does

- **Ranks the 50 diseases with the most drug development**, with a heat strip showing how many trials sit at each
  phase. Re-rank by late-stage trials, trials registered this year, company-run trials or patients enrolled.
- **Three views of the same data:** *New medicines* (Phase 1 to 3), *All treatment trials* (adds approved-drug,
  device, surgery and behavioral trials) and *Every study* (adds observational studies).
- **Filters** by area of medicine and by kind of treatment: gene therapy, gene editing, cell therapy, RNA
  medicines, antibodies, vaccines, small-molecule drugs.
- **Company pipelines:** pick any drug company (or search any sponsor) to see every medicine it's testing in
  active Phase 1 to 3 trials, drawn as an investor-style pipeline chart: one bar per medicine reaching its furthest
  phase, colored by area of medicine, with the diseases it targets. Open a medicine to see its trials. A disease's
  list of sponsors links straight to each one's pipeline.
- **Disease profiles:** phase mix, treatment types, top sponsors, the late-stage trials closest to an FDA
  decision, new trials, how recent trials ended, and related diseases.
- **A page for every trial**, written for patients and families:
  - **In plain terms:** the sponsor's summary, plus what the trial's phase means.
  - **The treatment and how it works:** each medicine's drug class and mechanism of action from its FDA label,
    what it's already approved for, and a note when no US label exists yet.
  - **Who can join:** ages, sex, the inclusion and exclusion criteria as readable lists, and who to contact.
  - **Where:** every site grouped by state and country, with open sites in the visitor's state first.
  - **How it works:** randomization, placebo and blinding in plain words, and what decides whether it worked.
  - **Results:** each posted outcome explained from the trial's own numbers ("62.1% with Pembrolizumab, compared
    with 50.3% with chemotherapy… statistically significant"), side-effect rates by group, and links to the
    published papers.
- **Find a trial to join:** every trial for a disease, filtered to recruiting now, a US state, a phase, or a drug
  or sponsor name. Search any drug or trial number (NCT…) from the top of the page.
- **Search any disease, drug or trial number**, pin the diseases you follow, and share any view, including a
  single trial, by link.
- **Medicine supply:** current FDA drug shortages by type and cause, and recalls by seriousness.
- **What changed:** a daily feed of trials advancing, finishing or stopping, written by the database itself.

## What this project demonstrates

| Area | In this project |
|---|---|
| **Data engineering** | A daily pipeline over a few hundred thousand records from two public APIs: streaming page-by-page loads, changes-only daily updates with a weekly full refresh, retries and a fallback when the API rejects a query |
| **SQL and database design** | PostgreSQL with materialized views built in one pass using `LATERAL` joins and `GROUPING SETS`, triggers that record a history the source doesn't keep, bulk upserts, and an idempotent schema that upgrades older installs |
| **Backend** | A small Flask JSON API with whitelisted query parameters, plus an admin page protected by a token |
| **Data visualization** | Hand-built HTML/SVG charts with no chart library; a colorblind-safe palette checked with a validator; light and dark modes; keyboard navigation and screen-reader labels |
| **Product thinking** | Plain-English copy, a 7-step explainer for non-scientists, trial pages written for patients and families, and honest caveats on the page |
| **Explaining results** | A rules-based engine that turns posted outcome measures, statistical tests and adverse-event tables into plain sentences, and says when the data can't support a conclusion (no test reported, groups under 30 people) |
| **Operations** | Docker Compose, systemd timers on Ubuntu, a self-catching-up scheduler, schema upgrades applied on start, HTTPS hosting on a cloud VM with Caddy, and unit tests running in GitHub Actions |
| **Domain knowledge** | Clinical trial phases, MeSH disease vocabulary, FDA recall classes and shortage reporting |

## Architecture

```mermaid
flowchart LR
    CT["ClinicalTrials.gov API"] -->|"studies, page by page"| L
    FDA["openFDA API"] -->|"shortages, recalls"| L
    L["Loader (app/loader.py)<br/>daily: changes only<br/>weekly: full refresh"] -->|"bulk upserts"| DB[("PostgreSQL")]
    DB --> T["Triggers<br/>change history"]
    DB --> MV["Materialized views<br/>disease rankings"]
    MV --> API["Flask JSON API (app/web.py)"]
    T --> API
    API --> UI["Dashboard<br/>HTML, CSS, SVG"]
    S["Scheduler<br/>Docker or systemd"] -.->|"every morning"| L
```

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows, macOS or Linux).

```bash
git clone https://github.com/cox4hm/biotech-pipeline-radar.git
cd biotech-pipeline-radar
docker compose up -d --build
```

Open **http://localhost:8002**. The first load uses a **quick start**: active new-medicine trials arrive in a few
minutes and the dashboard is usable right away, then the full download of every study continues in the
background (10 to 30 minutes; watch it with `docker compose logs -f scheduler`). After that, a daily update
downloads only what changed. To set an admin password, create a `.env` file with `ADMIN_TOKEN=something-long`
before starting.

### Put it online

[docs/hosting.md](docs/hosting.md) walks through running it on a free Azure for Students virtual machine with
HTTPS, so anyone with the link can use it.

<details>
<summary>Other ways to run it</summary>

### Ubuntu without Docker

```bash
git clone https://github.com/cox4hm/biotech-pipeline-radar.git
cd biotech-pipeline-radar
bash deploy/setup_ubuntu.sh
```

The script installs PostgreSQL (if needed), creates the database, runs the first load (quick start, then the
full download), schedules a daily update at 7:10 a.m. Eastern and starts the dashboard at
**http://localhost:8002**. It prints an admin token at the end; it's also saved in `.env`.

It runs alongside the Credit Stress Tracker (port 8000) and the Defense Contract Tracker (port 8001), each with
its own database.

**Running Ubuntu in VirtualBox?** Add a port-forwarding rule: VM **Settings → Network → Advanced → Port
Forwarding**, Host Port `8002`, Guest Port `8002`.

### Everyday commands

```bash
# Docker
docker compose logs -f scheduler              # watch updates
docker compose exec -T db psql -U biotech biotech_radar < db/demo_queries.sql   # example SQL
#   (PowerShell: Get-Content db/demo_queries.sql | docker compose exec -T db psql -U biotech biotech_radar)
docker compose down                           # stop (data is kept); add -v to wipe the database

# Ubuntu without Docker
set -a && . ./.env && set +a                  # load settings into the shell
.venv/bin/python -m app.loader                # update now
.venv/bin/python -m app.loader --step trials  # just one part: trials | shortages | recalls
journalctl -u bpr-loader.service -n 50        # last update's log
psql "$DATABASE_URL" -f db/demo_queries.sql   # example SQL
.venv/bin/python -m pytest -q tests           # unit tests
bash deploy/update.sh                         # after pulling a new version
```


</details>

## How it works

```
ClinicalTrials.gov API ─┐
                        ├─► app/loader.py ──► PostgreSQL ──► app/web.py ──► browser
openFDA API ────────────┘     3 steps,         tables, triggers,  Flask JSON API   HTML/SVG charts,
                              bulk upserts     materialized views                 plain-English story
```

| Step | Source | What it stores |
|---|---|---|
| `trials` | ClinicalTrials.gov `/studies` | Every study that's active, plus those that ended in the last 3 years, with standardized disease names. Weekly: a full download. Other days: only studies whose record changed since the last update |
| `shortages` | openFDA `/drug/shortages.json` | The FDA drug shortage list |
| `recalls` | openFDA `/drug/enforcement.json` | Drug recalls from the last 36 months |

### Trial pages

The nightly download keeps only what the rankings need, plus the US states and countries where each trial has
sites (for the "near me" filter). When someone opens a trial, `app/details.py` fetches its full record from
ClinicalTrials.gov (`/studies/{NCT}`), turns it into plain fields and saves the result in `trial_details`, so the
next visitor gets it instantly. The saved copy is refreshed when ClinicalTrials.gov shows a newer update or it's
a few days old, and served as-is if ClinicalTrials.gov is down. Fresh downloads are capped at 40 a minute to stay
polite to the source.

For each medicine, the app looks up its FDA label on openFDA (`/drug/label.json`) by name, brand names included,
and saves the drug class, mechanism of action and approved uses in `drug_labels`. Development codes such as
MK-3475 are skipped because labels never use them.

`app/explain.py` turns posted results into sentences with fixed rules: what was measured, what each group got,
whether the trial's own statistical test found a difference (p below 0.05), what a hazard ratio means, and the
confidence interval. It says so when no test was reported or groups are small, and every number comes straight
from the record. Side effects are summarized as serious-event rates by group and the most common other effects.

### Keeping a very large download fast

Loading every study on ClinicalTrials.gov means hundreds of thousands of records, so the loader:

- **Streams page by page:** each page of 1,000 studies is saved before the next one downloads, so memory stays
  flat no matter how big the registry gets.
- **Downloads only what changed:** daily updates ask for studies whose record was updated since the last run
  (with a two-day overlap), usually a small fraction of the registry. Studies that move to a status the radar
  doesn't track are removed.
- **Re-downloads everything weekly** (`full_refresh_days` setting) and removes anything that disappeared, so
  nothing drifts out of date. The run log on the admin page shows which kind each update was.
- **Bulk-loads** with `execute_values` and refreshes pre-computed rankings once at the end.

The first load starts with a **quick start** (active new-medicine trials only, a few minutes) so the dashboard
is usable right away, then downloads everything (10 to 30 minutes), printing progress as it goes. Daily updates
after that take a few minutes. Change alerts only switch on after the first full download, so the initial load
doesn't flood the feed.

### Ranking diseases

ClinicalTrials.gov tags each trial with standardized **MeSH** disease names, so "breast cancer", "Breast Carcinoma"
and "Breast Neoplasms" all count as one disease. The ranking measure is **active Phase 1–3 trials**: the clearest
public signal of where companies and researchers are investing right now. The other views and rankings (late-stage,
new this year, company-run, patients) are one click away. A trial for two diseases counts toward both. Vague terms ("Disease", "Syndrome"…) are left out; the list is the `excluded_terms` setting.

### Database design

- **Tables** (`db/init/01_schema.sql`): `trials`, `trial_conditions` (trial ↔ disease), `pinned_conditions`,
  `shortages`, `recalls`, `events`, `settings`, `fetch_runs`, plus `trial_details` and `drug_labels` (saved
  copies of full trial records and FDA labels, stored as `jsonb`). The SQL files can be re-run safely, and the
  scheduler applies them on start (`app/migrate.py`), so an existing install upgrades without losing data.
- **Materialized views** (`03_views.sql`): `condition_stats` aggregates every disease for each of the three
  views, overall and per treatment type, in a single pass (a `LATERAL` join puts each study in every view it
  belongs to, and `GROUPING SETS` produces the overall and per-type rows), so switching views, rankings and
  filters is instant. The `in_scope()` function defines the views in one place.
  `condition_category` picks each disease's main area of medicine: the first area, in a fixed priority order, that
  at least half of its trials fall under (so lung cancer is Cancer rather than Lungs). The loader refreshes both
  after each update.
- **Triggers** (`02_functions.sql`) turn daily snapshots into a history. ClinicalTrials.gov only shows each trial's
  *current* phase and status; comparing each update with the stored row is how the project knows a trial moved
  to Phase 3 last Tuesday. Only notable changes are logged, so the feed isn't flooded by routine edits.
- **Bulk loading** with `execute_values` in 5,000-row chunks keeps a full refresh to a few minutes.

### Messy-data decisions

- **Treatment types** come from intervention names and types with ordered rules (`sources.MODALITY_RULES`): a
  CRISPR trial is "gene editing", not "gene therapy"; placebo arms are ignored. It's an approximation, and the
  page says so.
- **Partial dates** (`2027-06`) are stored as the first of the month.
- **Stale records:** many trials are never updated after the expected finish date. "Closest to patients" shows
  upcoming dates first and marks long-passed ones **overdue** instead of hiding them.
- **Areas of medicine** come from the MeSH disease hierarchy. ClinicalTrials.gov lists every broader term above
  a study's diseases (lung cancer sits under *Neoplasms* and *Respiratory Tract Diseases*), and
  `sources.CATEGORY_TERMS` maps the top of that tree to 17 plain-English areas.
- **APIs change without telling you.** The first version used ClinicalTrials.gov's ready-made topic groups. On the
  first full load of real data, every disease came back "Other": the API had stopped sending that field and
  quietly ignored the request for it, with no error. I traced it by querying the API directly, switched to the
  MeSH ancestors, and added a check that compares the result with what was expected. If most studies with a
  disease come back without an area, the update logs a warning and records it in the run history on the admin
  page. If the API rejects the field list or phase filter outright, the loader retries a simpler query and
  filters locally. Both paths are unit-tested in `tests/test_sources.py`.

### Visual design

Public Sans (the U.S. government's typeface; every number on the page is federal data) on a cool mist
background. Data colors are a validated colorblind-safe palette: a single blue ramp for "how many trials", and
eight fixed category colors that always come with a text label. Light and dark modes, keyboard navigation, and
a layout that works on phones.

## Decisions and trade-offs

- **Rank by active trials.** Of the measures available for every disease, the number of active Phase 1 to 3
  trials is the clearest public signal of where companies and researchers are investing now. The other measures
  are one click away rather than blended into a score nobody can explain.
- **MeSH terms instead of the sponsor's own wording.** Sponsors write "NSCLC", "lung cancer, non-small cell" and
  "advanced NSCLC"; ClinicalTrials.gov maps all of them to one MeSH heading. Counting by MeSH makes the ranking
  meaningful; the trade-off is a few broad headings like "Neoplasms", which are labeled plainly on the page.
- **Pre-compute in the database, not in Python.** Rankings for three views × eleven treatment types × every
  disease come from one materialized view refreshed after each load, so every click in the dashboard is a simple
  indexed read.
- **Changes-only updates plus a weekly full refresh.** Downloading only changed records keeps daily runs to a few
  minutes; the weekly full download catches anything the changes-only query can't see (such as records that
  disappear) and removes it.
- **Triggers for history.** The source only shows a trial's current state. Comparing each incoming row with the
  stored one inside PostgreSQL is the most reliable place to notice that something changed, whichever code path
  wrote the row.
- **No chart library.** The charts are a few hundred lines of plain JavaScript, which keeps the page light,
  works offline and gave full control over accessibility and the color rules.
- **Show messy data instead of hiding it.** Overdue trial dates, approximate treatment types and broad disease
  headings are labeled on the page. Being clear about the data's limits matters more than a polished look.

## Testing

```bash
pip install -r requirements.txt
python -m pytest -q tests
```

The unit tests cover API parsing, areas of medicine (including a check that the Python and SQL priority orders match), treatment-type rules, date handling, the API fallback, the missing-field check and page streaming. They
need no network or database, and they run automatically on every push through GitHub Actions
(`.github/workflows/tests.yml`).

## Caveats

- Trial records are written by sponsors and are sometimes out of date. Planned dates and enrollment are estimates.
- Shortage and recall data cover drugs regulated by the FDA's drug center (CDER), not every biologic.
- An educational project, not medical advice.

## Ideas to extend it

- Daily snapshots of each disease's rank, to show which areas are gaining or losing trials
- Pull FDA approvals (openFDA `drugsfda`) to show when a trial's drug actually gets approved
- Add PubMed (NCBI E-utilities) to link published results to each trial
- A "sponsor profile" page: one company's whole pipeline across areas
- Email or Discord alerts for events in chosen areas (`LISTEN/NOTIFY`)

## Project layout

```
biotech-pipeline-radar/
├── app/
│   ├── config.py      settings from .env
│   ├── db.py          psycopg2 helpers
│   ├── sources.py     ClinicalTrials.gov and openFDA clients + parsing
│   ├── loader.py      daily ETL (CLI)
│   ├── scheduler.py   daily loop for Docker
│   ├── web.py         Flask app: dashboard, JSON API, admin
│   ├── templates/     HTML
│   └── static/        app.js, viz.js (no-library charts), story.js, style.css
├── db/init/           01 schema · 02 functions/triggers · 03 views · 04 seed
├── db/demo_queries.sql
├── deploy/            setup_ubuntu.sh, update.sh, systemd units, crontab example
├── tests/             unit tests (no network or database needed)
└── Dockerfile, docker-compose.yml, requirements.txt, .env.example
```

## About

Built by **Harper Cox**, Integrated Science and Technology (biotechnology concentration), James Madison University.
One of a series of public-data dashboards; see also the
[Defense Contract Tracker](https://github.com/cox4hm/defense-contract-tracker) and the
[Credit Stress Tracker](https://github.com/cox4hm/credit-stress-tracker).

- Portfolio: [cox4hm.github.io](https://cox4hm.github.io)
- LinkedIn: [linkedin.com/in/harper-cox-41a78b327](https://www.linkedin.com/in/harper-cox-41a78b327/)
- Email: [harpercox@icloud.com](mailto:harpercox@icloud.com)

Data: [ClinicalTrials.gov](https://clinicaltrials.gov) (U.S. National Library of Medicine) and
[openFDA](https://open.fda.gov). This is an educational project, not medical advice. Code released under the MIT License.
