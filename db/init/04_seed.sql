-- Biotech Pipeline Radar: starting data (safe to re-run)

INSERT INTO settings (key, value, description) VALUES
    ('ended_years',      '3',
     'Also load studies that finished or stopped within this many years (for "how trials ended").'),
    ('max_pages_active', '400',
     'Up to this many pages of 1,000 active studies in a full refresh.'),
    ('max_pages_ended',  '400',
     'Up to this many pages of 1,000 recently ended studies in a full refresh.'),
    ('full_refresh_days', '7',
     'Daily updates download only studies that changed; every this many days the loader re-downloads everything.'),
    ('new_trial_days',   '60',
     'A Phase 2+ trial first posted within this many days counts as "new" in the change feed.'),
    ('recall_months',    '36',
     'How many months of FDA drug recalls to keep.'),
    ('excluded_terms',
     '["Disease", "Syndrome", "Chronic Disease", "Disease Progression", "Recurrence", "Pathologic Processes", "Neoplasm Metastasis", "Neoplasms, Second Primary", "Emergencies", "Critical Illness"]',
     'JSON list of vague MeSH terms left out of the ranking.')
ON CONFLICT (key) DO NOTHING;

-- Settings from the earlier version of this project that no longer apply
DELETE FROM settings WHERE key IN ('trials_updated_since', 'max_trial_pages');

INSERT INTO pinned_conditions (term) VALUES
    ('Cystic Fibrosis'),
    ('Pulmonary Disease, Chronic Obstructive')
ON CONFLICT (term) DO NOTHING;

-- The first redesign capped pages lower; raise them for loading every study
UPDATE settings SET value = '400' WHERE key IN ('max_pages_active', 'max_pages_ended') AND value::int < 400;
