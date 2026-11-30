# Test samples

Real answers from the public APIs, saved on 30 Nov 2026 and shortened so the tests stay small and run
without the network.

| File | Source | Changes |
|---|---|---|
| `study_recruiting.json` | ClinicalTrials.gov API v2, `/studies/NCT06982521` | Locations cut to the first five; three sites (Virginia, Spain, United Kingdom) and three exclusion criteria added so the parser sees states, countries and both criteria lists |
| `study_results.json` | ClinicalTrials.gov API v2, `/studies/NCT02142738` (KEYNOTE-024) | Kept two outcome measures and a few side effects; long text shortened |
| `outcome_measures.json` | Single outcome measures from NCT05145413 and NCT04394416 | Long descriptions shortened |
| `fda_label_fulvestrant.json` | openFDA `/drug/label.json` for fulvestrant | Only the fields the app reads |
