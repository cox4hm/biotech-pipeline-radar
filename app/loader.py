"""Daily ETL: ClinicalTrials.gov + openFDA -> PostgreSQL.

    python -m app.loader                   # run every step
    python -m app.loader --step trials     # one step (repeatable)

Steps are independent: if one fails the others still run and the run is
marked "partial". Every write is an upsert, so re-running is safe.
"""
import argparse
import hashlib
import logging
import sys
from datetime import date, timedelta

from . import config, db, sources

log = logging.getLogger("loader")

STEPS = ["trials", "shortages", "recalls"]

TRIAL_COLS = ["nct_id", "title", "acronym", "status", "study_type", "phase", "phase_rank", "start_date",
              "primary_completion_date", "completion_date", "first_posted", "last_update", "enrollment",
              "sponsor", "sponsor_class", "intervention_types", "interventions", "conditions", "categories",
              "modality", "has_results", "us_states", "countries"]
TRIAL_UPSERT = (
    f"INSERT INTO trials ({', '.join(TRIAL_COLS)}) VALUES %s "
    "ON CONFLICT (nct_id) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in TRIAL_COLS[1:])
    + ", last_seen = now()"
)
TRIAL_TEMPLATE = "(" + ", ".join(f"%({c})s" for c in TRIAL_COLS) + ")"

SHORTAGE_UPSERT = """
INSERT INTO shortages (shortage_key, generic_name, proprietary_name, company, presentation, status,
                       therapeutic_category, dosage_form, availability, shortage_reason,
                       initial_posting_date, update_date)
VALUES (%(shortage_key)s, %(generic_name)s, %(proprietary_name)s, %(company)s, %(presentation)s, %(status)s,
        %(therapeutic_category)s, %(dosage_form)s, %(availability)s, %(shortage_reason)s,
        %(initial_posting_date)s, %(update_date)s)
ON CONFLICT (shortage_key) DO UPDATE SET
    status = EXCLUDED.status, therapeutic_category = EXCLUDED.therapeutic_category,
    availability = EXCLUDED.availability, shortage_reason = EXCLUDED.shortage_reason,
    update_date = EXCLUDED.update_date, last_seen = now()
"""

RECALL_UPSERT = """
INSERT INTO recalls (recall_number, classification, status, product_description, reason, firm,
                     report_date, initiation_date, state, country, voluntary_mandated)
VALUES (%(recall_number)s, %(classification)s, %(status)s, %(product_description)s, %(reason)s, %(firm)s,
        %(report_date)s, %(initiation_date)s, %(state)s, %(country)s, %(voluntary_mandated)s)
ON CONFLICT (recall_number) DO UPDATE SET
    classification = EXCLUDED.classification, status = EXCLUDED.status
"""


def settings():
    return {r["key"]: r["value"] for r in db.query("SELECT key, value FROM settings")}


def shortage_key(r):
    raw = "|".join(str(r.get(k) or "") for k in ("package_ndc", "presentation", "generic_name", "company"))
    return hashlib.md5(raw.encode()).hexdigest()


# ------------------------------------------------------------------ steps
def save_studies(studies):
    """Upsert one page of studies and their disease names."""
    if not studies:
        return 0
    db.bulk(TRIAL_UPSERT, studies, template=TRIAL_TEMPLATE)
    ids = [t["nct_id"] for t in studies]
    db.execute("DELETE FROM trial_conditions WHERE nct_id = ANY(%s)", (ids,))
    db.bulk("INSERT INTO trial_conditions (nct_id, mesh_id, term) VALUES %s ON CONFLICT DO NOTHING",
            [(t["nct_id"], m["mesh_id"], m["term"]) for t in studies for m in t["meshes"]])
    return len(studies)


def choose_mode(s):
    """quick on the very first run (if enabled); full if there's never been a full refresh or the
    last one is older than full_refresh_days; otherwise incremental."""
    any_run = db.one("SELECT count(*) AS n FROM fetch_runs WHERE mode IS NOT NULL AND status IN ('ok', 'partial')")
    if config.QUICK_START and not any_run["n"]:
        return "quick"
    if any_run["n"] and sites_missing():
        return "full"
    row = db.one("""SELECT max(started_at) IS NULL OR max(started_at) < now() - make_interval(days => %s) AS full
                    FROM fetch_runs WHERE mode = 'full' AND status IN ('ok', 'partial')""",
                 (int(s["full_refresh_days"]),))
    return "full" if row["full"] else "incremental"


def sites_missing():
    """True after upgrading from a version that didn't store trial sites. The next update then
    re-downloads every study instead of waiting for the weekly refresh, so the "near me" filter
    doesn't start out empty."""
    row = db.one("""SELECT EXISTS (SELECT 1 FROM trials)
                      AND NOT EXISTS (SELECT 1 FROM trials WHERE countries <> '{}')
                      -- if a full download just ran and still found no sites, don't repeat it every hour
                      AND NOT EXISTS (SELECT 1 FROM fetch_runs WHERE mode = 'full' AND status IN ('ok', 'partial')
                                      AND started_at > now() - interval '2 days') AS missing""")
    return bool(row and row["missing"])


def needs_full_load():
    """True right after a quick start, so callers can go straight on to the full download."""
    row = db.one("""SELECT mode FROM fetch_runs WHERE mode IS NOT NULL AND status IN ('ok', 'partial')
                    ORDER BY id DESC LIMIT 1""")
    return bool(row) and row["mode"] == "quick"


def step_trials(s, today, ctx):
    """Every active study, plus studies that ended in the last few years.

    Full mode downloads all of them (a weekly job). Incremental mode downloads only
    studies whose record changed since the last update, which is a small fraction.
    """
    years = int(s["ended_years"])
    window_start = today - timedelta(days=365 * years)
    mode = choose_mode(s)
    counts = {"saved": 0, "dropped": 0, "with_disease": 0, "with_category": 0, "with_sites": 0}

    def tally(page):
        counts["with_disease"] += sum(1 for t in page if t["meshes"])
        counts["with_category"] += sum(1 for t in page if t["categories"])
        counts["with_sites"] += sum(1 for t in page if t["countries"])

    def keep_tracked(page):
        """Incremental pages contain every status: keep the ones we track, delete the rest."""
        keep = [t for t in page if t["status"] in sources.TRACKED_STATUSES]
        drop = [t["nct_id"] for t in page if t["status"] not in sources.TRACKED_STATUSES]
        if drop:
            counts["dropped"] += db.execute("DELETE FROM trials WHERE nct_id = ANY(%s)", (drop,))
        tally(keep)
        counts["saved"] += save_studies(keep)

    def keep_all(page):
        tally(page)
        counts["saved"] += save_studies(page)

    if mode == "quick":
        log.info("quick start: loading active new-medicine trials first; every other study follows next")
        sources.search_trials(keep_all, statuses=sources.ACTIVE_STATUSES, pipeline_only=True,
                              max_pages=int(s["max_pages_active"]), label="active new-medicine trials")
    elif mode == "full":
        _, done_a = sources.search_trials(keep_all, statuses=sources.ACTIVE_STATUSES,
                                          max_pages=int(s["max_pages_active"]), label="active studies")
        _, done_e = sources.search_trials(keep_all, statuses=sources.ENDED_STATUSES,
                                          updated_since=window_start.isoformat(),
                                          max_pages=int(s["max_pages_ended"]), label="recently ended studies")
        if done_a and done_e:
            # anything not seen in a complete full download is gone or out of scope
            counts["dropped"] += db.execute("DELETE FROM trials WHERE last_seen < %s", (ctx["started_at"],))
    else:
        last = db.one("""SELECT max(started_at)::date AS d FROM fetch_runs
                         WHERE mode IS NOT NULL AND status IN ('ok', 'partial')""")["d"]
        if isinstance(last, str):
            last = date.fromisoformat(last[:10])
        since = (last - timedelta(days=2)) if last else window_start      # 2-day overlap for safety
        sources.search_trials(keep_tracked, updated_since=since.isoformat(),
                              max_pages=int(s["max_pages_active"]), label="changed studies")

    # ended studies age out of the window
    counts["dropped"] += db.execute(
        """DELETE FROM trials WHERE status = ANY(%s) AND coalesce(last_update, completion_date) < %s""",
        (sources.ENDED_STATUSES, window_start))
    db.execute("DELETE FROM events WHERE created_at < now() - interval '180 days'")
    db.execute("UPDATE fetch_runs SET mode = %s WHERE id = %s", (mode, ctx["run_id"]))
    refresh_rankings()
    log.info("trials (%s): %d saved, %d removed", mode, counts["saved"], counts["dropped"])
    for check in (category_check(counts["with_disease"], counts["with_category"]),
                  site_check(counts["saved"], counts["with_sites"])):
        if check:
            log.warning(check)
            ctx.setdefault("warnings", []).append(check)
    return counts["saved"]


def category_check(with_disease, with_category):
    """APIs can drop a field without any error (ClinicalTrials.gov did exactly that with its topic
    groups), so check the result instead of trusting the request: almost every study with a
    disease should land in some area of medicine."""
    if with_disease >= 500 and with_category < 0.5 * with_disease:
        return (f"data check: only {with_category:,} of {with_disease:,} studies with a disease got an area "
                "of medicine; ClinicalTrials.gov may have changed the ancestor field (see sources.CATEGORY_TERMS)")
    return None


def site_check(saved, with_sites):
    """Most studies list at least one site; if almost none came through, the location fields changed."""
    if saved >= 1000 and with_sites < 0.3 * saved:
        return (f"data check: only {with_sites:,} of {saved:,} studies came with a site location; "
                "ClinicalTrials.gov may have changed the location fields (see sources.TRIAL_FIELDS)")
    return None


def refresh_rankings():
    db.execute("REFRESH MATERIALIZED VIEW condition_stats")
    db.execute("REFRESH MATERIALIZED VIEW condition_category")


def step_shortages(s, today, ctx=None):
    rows = sources.drug_shortages()
    seen = {}
    for r in rows:                      # the feed can repeat a presentation; keep the newest
        r["shortage_key"] = shortage_key(r)
        prev = seen.get(r["shortage_key"])
        if not prev or (r["update_date"] or date.min) >= (prev["update_date"] or date.min):
            seen[r["shortage_key"]] = r
    # Process "Current" rows last so a drug's resolved rows don't hide a new listing
    ordered = sorted(seen.values(), key=lambda r: r["status"] == "Current")
    return db.run_many([(SHORTAGE_UPSERT, r) for r in ordered]) if ordered else 0


def step_recalls(s, today, ctx=None):
    start = today - timedelta(days=31 * int(s["recall_months"]))
    rows = sources.drug_recalls(start, today)
    stmts = [(RECALL_UPSERT, r) for r in rows]
    stmts.append(("DELETE FROM recalls WHERE report_date < %s", (start,)))
    return db.run_many(stmts)


STEP_FUNCS = {"trials": step_trials, "shortages": step_shortages, "recalls": step_recalls}


def run(steps=None, source="manual", today=None):
    today = today or date.today()
    steps = steps or STEPS
    run = db.one("INSERT INTO fetch_runs (source) VALUES (%s) RETURNING id, started_at", (source,))
    run_id, ctx = run["id"], {"run_id": run["id"], "started_at": run["started_at"]}
    s = settings()
    written, failures = 0, []
    for name in steps:
        log.info("step %s ...", name)
        try:
            n = STEP_FUNCS[name](s, today, ctx)
            written += n
            log.info("step %s: %d rows", name, n)
        except Exception as exc:
            log.exception("step %s failed", name)
            failures.append(f"{name}: {exc}")
    status = "ok" if not failures else ("failed" if len(failures) == len(steps) else "partial")
    db.execute(
        "UPDATE fetch_runs SET finished_at = now(), status = %s, rows_written = %s, message = %s WHERE id = %s",
        (status, written, "; ".join(failures + ctx.get("warnings", []))[:2000] or None, run_id))
    result = {"run_id": run_id, "status": status, "rows": written, "failed": len(failures)}
    log.info("done: %s", result)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description="Load clinical trial and FDA data")
    p.add_argument("--step", action="append", choices=STEPS)
    p.add_argument("--source", default="manual")
    args = p.parse_args(argv)
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")
    result = run(args.step, args.source)
    if needs_full_load() and not args.step:
        log.info("quick start finished: the dashboard is usable now; starting the full download")
        result = run(None, args.source)
    print(result)
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
