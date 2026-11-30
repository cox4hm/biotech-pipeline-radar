-- Biotech Pipeline Radar: tables
-- Every study on ClinicalTrials.gov that is active, or that ended in the last few years:
-- treatment trials of every phase, trials with no phase (devices, behavioral...) and observational studies.

CREATE TABLE IF NOT EXISTS settings (
    key          text PRIMARY KEY,
    value        text NOT NULL,
    description  text
);

CREATE TABLE IF NOT EXISTS fetch_runs (
    id            serial PRIMARY KEY,
    source        text NOT NULL DEFAULT 'manual',
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    status        text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'partial', 'failed')),
    mode          text,               -- full (every study) or incremental (only recently updated)
    rows_written  integer NOT NULL DEFAULT 0,
    message       text
);

CREATE TABLE IF NOT EXISTS trials (
    nct_id                   text PRIMARY KEY CHECK (nct_id ~ '^NCT[0-9]{8}$'),
    title                    text NOT NULL,
    acronym                  text,
    status                   text NOT NULL,
    study_type               text NOT NULL DEFAULT 'INTERVENTIONAL',  -- INTERVENTIONAL, OBSERVATIONAL, EXPANDED_ACCESS
    phase                    text,              -- e.g. PHASE2 or PHASE1/PHASE2; NULL = no phase
    phase_rank               numeric(2, 1),     -- 0.5 early 1 · 1 · 1.5 · 2 · 2.5 · 3 · 4
    start_date               date,
    primary_completion_date  date,
    completion_date          date,
    first_posted             date,
    last_update              date,
    enrollment               integer,
    sponsor                  text,
    sponsor_class            text,              -- INDUSTRY, NIH, FED, NETWORK, OTHER
    intervention_types       text[] NOT NULL DEFAULT '{}',
    interventions            text[] NOT NULL DEFAULT '{}',
    conditions               text[] NOT NULL DEFAULT '{}',   -- as the sponsor wrote them
    categories               text[] NOT NULL DEFAULT '{}',   -- areas of medicine, from the MeSH hierarchy
    modality                 text NOT NULL DEFAULT 'Other',  -- kind of treatment (see sources.modality)
    has_results              boolean NOT NULL DEFAULT false,
    us_states                text[] NOT NULL DEFAULT '{}',   -- US states with a site that's recruiting or about to
    countries                text[] NOT NULL DEFAULT '{}',   -- every country with a site
    first_seen               timestamptz NOT NULL DEFAULT now(),
    last_seen                timestamptz NOT NULL DEFAULT now()
);

-- Standardized disease names (MeSH) that ClinicalTrials.gov attaches to each trial.
-- This is what makes "breast cancer" and "Breast Neoplasms" count as one disease.
CREATE TABLE IF NOT EXISTS trial_conditions (
    nct_id   text NOT NULL REFERENCES trials (nct_id) ON DELETE CASCADE,
    mesh_id  text NOT NULL,
    term     text NOT NULL,
    PRIMARY KEY (nct_id, mesh_id)
);

-- Diseases you always want listed, even outside the top 50
CREATE TABLE IF NOT EXISTS pinned_conditions (
    term      text PRIMARY KEY,
    added_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS shortages (
    shortage_key          text PRIMARY KEY,
    generic_name          text NOT NULL,
    proprietary_name      text,
    company               text,
    presentation          text,
    status                text NOT NULL,
    therapeutic_category  text[] NOT NULL DEFAULT '{}',
    dosage_form           text,
    availability          text,
    shortage_reason       text,
    initial_posting_date  date,
    update_date           date,
    first_seen            timestamptz NOT NULL DEFAULT now(),
    last_seen             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS recalls (
    recall_number        text PRIMARY KEY,
    classification       text,
    status               text,
    product_description  text,
    reason               text,
    firm                 text,
    report_date          date,
    initiation_date      date,
    state                text,
    country              text,
    voluntary_mandated   text,
    first_seen           timestamptz NOT NULL DEFAULT now()
);

-- Notable changes, written by triggers (kept 180 days)
CREATE TABLE IF NOT EXISTS events (
    id          serial PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    kind        text NOT NULL CHECK (kind IN ('new_trial', 'phase_change', 'status_change', 'results_posted',
                                              'shortage_new', 'shortage_resolved', 'recall_class1')),
    nct_id      text REFERENCES trials (nct_id) ON DELETE CASCADE,
    title       text NOT NULL,
    old_value   text,
    new_value   text,
    link        text
);

CREATE INDEX IF NOT EXISTS trials_status_idx      ON trials (status);
CREATE INDEX IF NOT EXISTS trials_last_seen_idx   ON trials (last_seen);
CREATE INDEX IF NOT EXISTS trial_conditions_mesh  ON trial_conditions (mesh_id);
CREATE INDEX IF NOT EXISTS shortages_status_idx   ON shortages (status);
CREATE INDEX IF NOT EXISTS recalls_date_idx       ON recalls (report_date DESC);
CREATE INDEX IF NOT EXISTS events_created_idx     ON events (created_at DESC);

-- Upgrading from the first version of this project (watch areas): add the new
-- columns and drop the old area tables. Harmless on a fresh database.
-- Version 2 stored ClinicalTrials.gov topic groups in "branches"; the API stopped sending them,
-- so the column now holds areas of medicine worked out from MeSH (filled on the next full update).
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'trials' AND column_name = 'branches') THEN
        ALTER TABLE trials RENAME COLUMN branches TO categories;
    END IF;
END $$;
ALTER TABLE trials ADD COLUMN IF NOT EXISTS categories text[] NOT NULL DEFAULT '{}';
ALTER TABLE trials ADD COLUMN IF NOT EXISTS modality text NOT NULL DEFAULT 'Other';
ALTER TABLE trials ADD COLUMN IF NOT EXISTS study_type text NOT NULL DEFAULT 'INTERVENTIONAL';
ALTER TABLE fetch_runs ADD COLUMN IF NOT EXISTS mode text;
-- Version 4: trial sites, and saved copies of full trial records and FDA drug labels
ALTER TABLE trials ADD COLUMN IF NOT EXISTS us_states text[] NOT NULL DEFAULT '{}';
ALTER TABLE trials ADD COLUMN IF NOT EXISTS countries text[] NOT NULL DEFAULT '{}';
DROP TABLE IF EXISTS trial_areas, watch_areas CASCADE;

-- Full trial records (summary, design, who can join, sites, results), fetched from ClinicalTrials.gov
-- the first time someone opens a trial and kept so the next visitor gets it instantly.
-- Refreshed when ClinicalTrials.gov shows a newer update or the copy is a few days old.
CREATE TABLE IF NOT EXISTS trial_details (
    nct_id       text PRIMARY KEY CHECK (nct_id ~ '^NCT[0-9]{8}$'),
    fetched_at   timestamptz NOT NULL DEFAULT now(),
    last_update  date,
    data         jsonb NOT NULL
);

-- What the FDA drug label says about a medicine: how it works, its drug class, what it's approved for.
-- data is NULL when the FDA has no label under that name (usually: not approved in the US yet).
CREATE TABLE IF NOT EXISTS drug_labels (
    name        text PRIMARY KEY,
    fetched_at  timestamptz NOT NULL DEFAULT now(),
    data        jsonb
);

CREATE INDEX IF NOT EXISTS trials_us_states_idx ON trials USING gin (us_states);
CREATE INDEX IF NOT EXISTS trials_has_results_idx ON trials (has_results) WHERE has_results;
