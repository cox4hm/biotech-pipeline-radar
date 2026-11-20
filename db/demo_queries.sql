-- Biotech Pipeline Radar: example queries to run in psql
--   psql "$DATABASE_URL" -f db/demo_queries.sql      (Docker: docker compose exec db psql -U biotech biotech_radar)

-- 1. Numbers behind the headline
SELECT * FROM headline();

-- 2. The top 10 diseases by active trials, with their phase mix
SELECT term, active, late, p1, p2, p3, round(100.0 * industry / nullif(active, 0)) AS pct_company
FROM condition_stats
WHERE scope = 'pipeline' AND modality = 'All' AND NOT (term = ANY(excluded_terms()))
ORDER BY active DESC LIMIT 10;

-- 3. Where is gene editing being tried? (GROUPING SETS gives one row per disease per treatment type)
SELECT term, active, late FROM condition_stats
WHERE scope = 'pipeline' AND modality = 'Gene editing' AND active > 0 ORDER BY active DESC LIMIT 10;

-- 4. "Late-stage share": diseases where the most trials are close to the finish line (min. 50 active)
SELECT term, active, late, round(100.0 * late / active, 1) AS pct_late
FROM condition_stats
WHERE scope = 'pipeline' AND modality = 'All' AND active >= 50 AND NOT (term = ANY(excluded_terms()))
ORDER BY pct_late DESC LIMIT 10;

-- 5. Stop rate: of trials that ended in the last 3 years, how many stopped early? (min. 30 ended)
SELECT term, completed_3y, stopped_3y,
       round(100.0 * stopped_3y / (completed_3y + stopped_3y), 1) AS pct_stopped
FROM condition_stats
WHERE scope = 'pipeline' AND modality = 'All' AND completed_3y + stopped_3y >= 30 AND NOT (term = ANY(excluded_terms()))
ORDER BY pct_stopped DESC LIMIT 10;

-- 6. Companies with late-stage trials in the most different diseases
SELECT t.sponsor, count(DISTINCT c.mesh_id) AS diseases, count(DISTINCT t.nct_id) AS late_trials
FROM trials t JOIN trial_conditions c USING (nct_id)
WHERE is_active(t.status) AND t.phase_rank >= 2.5 AND t.sponsor_class = 'INDUSTRY'
GROUP BY t.sponsor ORDER BY diseases DESC LIMIT 15;

-- 7. Treatment types by area of medicine
SELECT cat.category, t.modality, count(DISTINCT t.nct_id) AS active_trials
FROM trials t JOIN trial_conditions c USING (nct_id) JOIN condition_category cat USING (mesh_id)
WHERE is_active(t.status)
GROUP BY 1, 2 ORDER BY 1, 3 DESC;

-- 8. Longest-running current drug shortages
SELECT generic_name, first_posted, current_date - first_posted AS days_short, reason
FROM v_shortage_drugs ORDER BY first_posted LIMIT 10;

-- 9. The change log written by triggers
SELECT created_at::date, kind, title FROM events ORDER BY id DESC LIMIT 25;

-- 10. How big is each view? (pipeline ⊂ treatments ⊂ all)
SELECT v.scope, count(*) AS active_studies
FROM trials t, (VALUES ('pipeline'), ('treatments'), ('all')) v (scope)
WHERE is_active(t.status) AND in_scope(v.scope, t.study_type, t.phase_rank)
GROUP BY 1 ORDER BY 2;

-- 11. Full refreshes vs. changes-only updates
SELECT id, mode, started_at, finished_at - started_at AS took, rows_written, status
FROM fetch_runs ORDER BY id DESC LIMIT 10;
