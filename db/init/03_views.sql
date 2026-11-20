-- Biotech Pipeline Radar: rankings, views and summary functions
-- Dropped and recreated on every update so column changes apply cleanly.
DROP FUNCTION IF EXISTS headline() CASCADE;
DROP MATERIALIZED VIEW IF EXISTS condition_stats CASCADE;
DROP MATERIALIZED VIEW IF EXISTS condition_category CASCADE;
DROP VIEW IF EXISTS v_recalls_monthly, v_shortage_categories, v_shortage_drugs,
    v_condition_trials CASCADE;
-- views from the earlier version of this project
DROP VIEW IF EXISTS v_area_sponsors, v_finish_line, v_pipeline, v_area_summary, v_area_trials CASCADE;

-- Words that MeSH uses for "some disease" without saying which; they'd crowd the ranking
CREATE OR REPLACE FUNCTION excluded_terms() RETURNS text[]
LANGUAGE sql STABLE AS $$
    SELECT coalesce(array(SELECT jsonb_array_elements_text(setting('excluded_terms')::jsonb)), '{}')
$$;

-- One row per disease (MeSH term) per view (pipeline / treatments / all), overall
-- ('All' treatment types) and per treatment type. A study counts in every view it belongs to.
-- Refreshed by the loader after every update (REFRESH MATERIALIZED VIEW condition_stats).
CREATE MATERIALIZED VIEW condition_stats AS
SELECT
    c.mesh_id,
    max(c.term)                                                              AS term,
    sc.scope,
    coalesce(t.modality, 'All')                                              AS modality,
    count(*) FILTER (WHERE is_active(t.status))                              AS active,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank BETWEEN 2.5 AND 3) AS late,
    count(*) FILTER (WHERE t.first_posted >= current_date - 365)             AS new_12m,
    count(*) FILTER (WHERE is_active(t.status) AND t.sponsor_class = 'INDUSTRY') AS industry,
    coalesce(sum(t.enrollment) FILTER (WHERE is_active(t.status)), 0)        AS patients,
    count(*) FILTER (WHERE t.status = 'COMPLETED'
                       AND coalesce(t.completion_date, t.last_update) >= current_date - 1095) AS completed_3y,
    count(*) FILTER (WHERE t.status = 'TERMINATED' AND t.last_update >= current_date - 1095) AS stopped_3y,
    -- active studies in each column of the heat strip
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 0.5)       AS p_early1,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 1)         AS p1,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 1.5)       AS p1_2,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 2)         AS p2,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 2.5)       AS p2_3,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 3)         AS p3,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank = 4)         AS p4,
    count(*) FILTER (WHERE is_active(t.status) AND t.phase_rank IS NULL
                       AND t.study_type = 'INTERVENTIONAL')                  AS p_na,
    count(*) FILTER (WHERE is_active(t.status) AND t.study_type <> 'INTERVENTIONAL') AS p_obs
FROM trial_conditions c
JOIN trials t USING (nct_id)
CROSS JOIN LATERAL (
    SELECT v.scope FROM (VALUES ('pipeline'), ('treatments'), ('all')) v (scope)
    WHERE in_scope(v.scope, t.study_type, t.phase_rank)
) sc
GROUP BY GROUPING SETS ((c.mesh_id, sc.scope), (c.mesh_id, sc.scope, t.modality));

CREATE UNIQUE INDEX condition_stats_key ON condition_stats (mesh_id, scope, modality);
CREATE INDEX condition_stats_term ON condition_stats (lower(term));
CREATE INDEX condition_stats_rank ON condition_stats (scope, modality, active DESC);

-- Each disease's main topic group (the most common one across its trials),
-- ignoring the catch-all groups ClinicalTrials.gov also attaches. Refreshed with condition_stats.
CREATE MATERIALIZED VIEW condition_category AS
WITH totals AS (
    SELECT mesh_id, count(*) AS n FROM trial_conditions GROUP BY mesh_id
),
shares AS (
    SELECT c.mesh_id, cat, count(*)::numeric / max(tt.n) AS share
    FROM trial_conditions c
    JOIN trials t USING (nct_id)
    JOIN totals tt USING (mesh_id),
    unnest(t.categories) cat
    GROUP BY c.mesh_id, cat
)
-- A disease's area is the first area (in the order below, same as sources.CATEGORY_ORDER) that at
-- least half of its trials fall under; if none reaches half, the most common one. Shares keep a
-- disease studied alongside others (a lung-cancer trial that also lists anemia) from being pulled away.
SELECT DISTINCT ON (mesh_id) mesh_id, cat AS category
FROM shares
ORDER BY mesh_id, (share >= 0.5) DESC,
         CASE WHEN share >= 0.5 THEN array_position(ARRAY[
             'Cancer', 'Infections', 'Brain and nerves', 'Mental health', 'Heart and blood', 'Metabolism',
             'Lungs', 'Immune system', 'Digestive system', 'Kidneys and reproduction', 'Muscles and bones',
             'Skin', 'Eyes', 'Ear, nose and throat', 'Mouth and teeth', 'Injuries',
             'Birth and genetic conditions'], cat) END,
         share DESC, cat;

CREATE UNIQUE INDEX condition_category_key ON condition_category (mesh_id);

CREATE VIEW v_condition_trials AS
SELECT c.mesh_id, c.term, t.*, is_active(t.status) AS active,
       CASE WHEN t.study_type = 'INTERVENTIONAL' THEN phase_label(t.phase_rank)
            WHEN t.study_type = 'EXPANDED_ACCESS' THEN 'Expanded access'
            ELSE 'Observational' END AS phase_name,
       'https://clinicaltrials.gov/study/' || t.nct_id AS link
FROM trial_conditions c
JOIN trials t USING (nct_id);

-- ------------------------------------------------------------- supply side
CREATE VIEW v_shortage_drugs AS
SELECT
    generic_name,
    count(*)                                               AS presentations,
    array_agg(DISTINCT company) FILTER (WHERE company IS NOT NULL) AS companies,
    (SELECT array_agg(DISTINCT c) FROM shortages s2, unnest(s2.therapeutic_category) c
      WHERE s2.generic_name = s.generic_name AND s2.status = 'Current') AS categories,
    min(initial_posting_date)                              AS first_posted,
    max(update_date)                                       AS last_update,
    mode() WITHIN GROUP (ORDER BY shortage_reason)         AS reason
FROM shortages s
WHERE status = 'Current'
GROUP BY generic_name;

CREATE VIEW v_shortage_categories AS
SELECT c AS category, count(DISTINCT generic_name) AS drugs
FROM shortages, unnest(therapeutic_category) c
WHERE status = 'Current'
GROUP BY c;

CREATE VIEW v_recalls_monthly AS
SELECT date_trunc('month', report_date)::date AS month,
       count(*)                                               AS total,
       count(*) FILTER (WHERE classification = 'Class I')     AS class1,
       count(*) FILTER (WHERE classification = 'Class II')    AS class2,
       count(*) FILTER (WHERE classification = 'Class III')   AS class3
FROM recalls
WHERE report_date IS NOT NULL
GROUP BY 1;

-- Numbers for the sentence at the top of the page
CREATE FUNCTION headline()
RETURNS TABLE (
    all_active         bigint,
    treatment_active   bigint,
    active_trials      bigint,
    diseases           bigint,
    late_stage_active  bigint,
    industry_pct       numeric,
    new_12m            bigint,
    drugs_in_shortage  bigint,
    class1_12m         bigint,
    recalls_12m        bigint
)
LANGUAGE sql STABLE AS $$
    SELECT
        (SELECT count(*) FROM trials WHERE is_active(status)),
        (SELECT count(*) FROM trials WHERE is_active(status) AND study_type = 'INTERVENTIONAL'),
        (SELECT count(*) FROM trials WHERE is_active(status) AND in_scope('pipeline', study_type, phase_rank)),
        (SELECT count(*) FROM condition_stats WHERE scope = 'pipeline' AND modality = 'All' AND active > 0
            AND NOT (term = ANY(excluded_terms()))),
        (SELECT count(*) FROM trials WHERE is_active(status) AND study_type = 'INTERVENTIONAL'
            AND phase_rank BETWEEN 2.5 AND 3),
        (SELECT round(100.0 * count(*) FILTER (WHERE sponsor_class = 'INDUSTRY') / nullif(count(*), 0), 0)
           FROM trials WHERE is_active(status) AND in_scope('pipeline', study_type, phase_rank)),
        (SELECT count(*) FROM trials WHERE first_posted >= current_date - 365
            AND in_scope('pipeline', study_type, phase_rank)),
        (SELECT count(*) FROM v_shortage_drugs),
        (SELECT count(*) FROM recalls WHERE classification = 'Class I' AND report_date >= current_date - 365),
        (SELECT count(*) FROM recalls WHERE report_date >= current_date - 365)
$$;
