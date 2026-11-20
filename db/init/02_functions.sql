-- Biotech Pipeline Radar: helper functions and triggers

CREATE OR REPLACE FUNCTION setting(p_key text) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT value FROM settings WHERE key = p_key
$$;

-- Trials that are underway or about to start
CREATE OR REPLACE FUNCTION is_active(status text) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT status IN ('RECRUITING', 'NOT_YET_RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION')
$$;

CREATE OR REPLACE FUNCTION phase_label(r numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE r
        WHEN 0.5 THEN 'Early Phase 1' WHEN 1 THEN 'Phase 1' WHEN 1.5 THEN 'Phase 1/2'
        WHEN 2 THEN 'Phase 2' WHEN 2.5 THEN 'Phase 2/3' WHEN 3 THEN 'Phase 3'
        WHEN 4 THEN 'Phase 4' ELSE 'No phase' END
$$;

CREATE OR REPLACE FUNCTION status_label(s text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE s
        WHEN 'RECRUITING' THEN 'Recruiting' WHEN 'NOT_YET_RECRUITING' THEN 'Not yet recruiting'
        WHEN 'ACTIVE_NOT_RECRUITING' THEN 'Active, not recruiting'
        WHEN 'ENROLLING_BY_INVITATION' THEN 'Enrolling by invitation'
        WHEN 'COMPLETED' THEN 'Completed' WHEN 'TERMINATED' THEN 'Stopped early (terminated)'
        WHEN 'SUSPENDED' THEN 'Paused (suspended)' WHEN 'WITHDRAWN' THEN 'Withdrawn before enrolling'
        WHEN 'UNKNOWN' THEN 'Unknown (not updated)' ELSE initcap(replace(s, '_', ' ')) END
$$;

-- Which view a study belongs to. The views nest: pipeline ⊂ treatments ⊂ all.
--   pipeline   = treatment trials at Early Phase 1 to Phase 3: new medicines in development
--   treatments = every interventional trial (adds Phase 4 and trials with no phase)
--   all        = every study, including observational studies and expanded access
CREATE OR REPLACE FUNCTION in_scope(scope text, study_type text, phase_rank numeric) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE scope
        WHEN 'pipeline'   THEN study_type = 'INTERVENTIONAL' AND phase_rank BETWEEN 0.5 AND 3
        WHEN 'treatments' THEN study_type = 'INTERVENTIONAL'
        ELSE true END
$$;

-- Change alerts stay off until the first FULL download has finished, so neither the
-- initial load nor the quick start floods the feed with old news
CREATE OR REPLACE FUNCTION alerts_armed() RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM fetch_runs WHERE status IN ('ok', 'partial') AND mode IN ('full', 'incremental'))
$$;

-- ------------------------------------------------------------- trials
-- Tens of thousands of trials change every week, so only NOTABLE changes are
-- logged: new Phase 2+ trials, moves into Phase 2 or later, late-stage trials
-- that stop or finish, and Phase 2+ results.
CREATE OR REPLACE FUNCTION trial_insert_event() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF alerts_armed() AND NEW.phase_rank >= 2
       AND NEW.first_posted >= current_date - coalesce(setting('new_trial_days'), '60')::int THEN
        INSERT INTO events (kind, nct_id, title, new_value, link)
        VALUES ('new_trial', NEW.nct_id,
                'New ' || phase_label(NEW.phase_rank) || ' trial: ' || coalesce(NEW.acronym, NEW.title),
                NEW.sponsor,
                'https://clinicaltrials.gov/study/' || NEW.nct_id);
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS trial_insert_event_trg ON trials;
CREATE TRIGGER trial_insert_event_trg
    AFTER INSERT ON trials FOR EACH ROW EXECUTE FUNCTION trial_insert_event();

CREATE OR REPLACE FUNCTION trial_update_event() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    name text := coalesce(NEW.acronym, NEW.title);
    link text := 'https://clinicaltrials.gov/study/' || NEW.nct_id;
BEGIN
    IF NEW.phase_rank IS DISTINCT FROM OLD.phase_rank AND NEW.phase_rank >= 2 THEN
        INSERT INTO events (kind, nct_id, title, old_value, new_value, link)
        VALUES ('phase_change', NEW.nct_id,
                name || ' moved from ' || phase_label(OLD.phase_rank) || ' to ' || phase_label(NEW.phase_rank),
                OLD.phase_rank::text, NEW.phase_rank::text, link);   -- ranks, so they can be compared
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status
       AND ((NEW.status IN ('TERMINATED', 'SUSPENDED', 'WITHDRAWN') AND NEW.phase_rank >= 2)
            OR (NEW.status = 'COMPLETED' AND NEW.phase_rank >= 2.5)) THEN
        INSERT INTO events (kind, nct_id, title, old_value, new_value, link)
        VALUES ('status_change', NEW.nct_id,
                name || ': ' || status_label(NEW.status),
                status_label(OLD.status), status_label(NEW.status), link);
    END IF;
    IF NEW.has_results AND NOT OLD.has_results AND NEW.phase_rank >= 2 THEN
        INSERT INTO events (kind, nct_id, title, link)
        VALUES ('results_posted', NEW.nct_id, name || ' posted results', link || '?tab=results');
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS trial_update_event_trg ON trials;
CREATE TRIGGER trial_update_event_trg
    AFTER UPDATE ON trials FOR EACH ROW
    WHEN (OLD.phase_rank IS DISTINCT FROM NEW.phase_rank
          OR OLD.status IS DISTINCT FROM NEW.status
          OR OLD.has_results IS DISTINCT FROM NEW.has_results)
    EXECUTE FUNCTION trial_update_event();

-- ------------------------------------------------------------- shortages
-- The FDA lists each package size separately, so one drug can have many rows.
-- Events fire once per DRUG: when its first row goes on the list, and when
-- its last row comes off.
CREATE OR REPLACE FUNCTION shortage_event() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    others_current boolean;
BEGIN
    IF NOT alerts_armed() THEN
        RETURN NEW;
    END IF;
    SELECT EXISTS (SELECT 1 FROM shortages s
                   WHERE s.generic_name = NEW.generic_name AND s.status = 'Current'
                     AND s.shortage_key <> NEW.shortage_key)
      INTO others_current;

    IF TG_OP = 'INSERT' AND NEW.status = 'Current' AND NOT others_current THEN
        INSERT INTO events (kind, title, new_value)
        VALUES ('shortage_new', 'Shortage: ' || NEW.generic_name, NEW.shortage_reason);
    ELSIF TG_OP = 'UPDATE' AND OLD.status = 'Current' AND NEW.status <> 'Current' AND NOT others_current THEN
        INSERT INTO events (kind, title, old_value, new_value)
        VALUES ('shortage_resolved', 'Shortage over: ' || NEW.generic_name, OLD.status, NEW.status);
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS shortage_event_trg ON shortages;
CREATE TRIGGER shortage_event_trg
    AFTER INSERT OR UPDATE OF status ON shortages
    FOR EACH ROW EXECUTE FUNCTION shortage_event();

-- ------------------------------------------------------------- recalls
CREATE OR REPLACE FUNCTION recall_event() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF alerts_armed() AND NEW.classification = 'Class I' THEN
        INSERT INTO events (kind, title, new_value)
        VALUES ('recall_class1',
                'Class I recall: ' || left(NEW.product_description, 120),
                NEW.firm);
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS recall_event_trg ON recalls;
CREATE TRIGGER recall_event_trg
    AFTER INSERT ON recalls FOR EACH ROW EXECUTE FUNCTION recall_event();
