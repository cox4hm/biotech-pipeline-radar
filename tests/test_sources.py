import re
from pathlib import Path
"""Unit tests for parsing (no network or database needed)."""
from datetime import date

from app import loader, sources


def test_parse_date_formats():
    assert sources.parse_date("2025-03-14") == date(2025, 3, 14)
    assert sources.parse_date("2025-03") == date(2025, 3, 1)       # ClinicalTrials.gov partial dates
    assert sources.parse_date("20250314") == date(2025, 3, 14)     # openFDA recalls
    assert sources.parse_date("03/14/2025") == date(2025, 3, 14)   # openFDA shortages
    assert sources.parse_date("") is None and sources.parse_date(None) is None


def test_phase_info():
    assert sources.phase_info(["PHASE1", "PHASE2"]) == ("PHASE1/PHASE2", 1.5)
    assert sources.phase_info(["PHASE3"]) == ("PHASE3", 3.0)
    assert sources.phase_info(["EARLY_PHASE1"]) == ("EARLY_PHASE1", 0.5)
    assert sources.phase_info(["NA"]) == (None, None)
    assert sources.phase_info(None) == (None, None)


def test_parse_study():
    study = {"protocolSection": {
        "identificationModule": {"nctId": "NCT01234567", "briefTitle": "A trial", "acronym": "TRL"},
        "statusModule": {"overallStatus": "RECRUITING", "primaryCompletionDateStruct": {"date": "2027-06"},
                         "studyFirstPostDateStruct": {"date": "2026-01-05"}},
        "designModule": {"phases": ["PHASE2", "PHASE3"], "enrollmentInfo": {"count": 300}},
        "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Example Bio", "class": "INDUSTRY"}},
        "armsInterventionsModule": {"interventions": [{"type": "GENETIC", "name": "EX-1"}, {"type": "DRUG", "name": "Placebo"}]},
        "conditionsModule": {"conditions": ["Cystic Fibrosis"]}}, "hasResults": False}
    t = sources.parse_study(study)
    assert t["nct_id"] == "NCT01234567" and t["phase_rank"] == 2.5
    assert t["primary_completion_date"] == date(2027, 6, 1)
    assert t["intervention_types"] == ["DRUG", "GENETIC"] and t["interventions"] == ["EX-1", "Placebo"]
    assert sources.parse_study({"protocolSection": {}}) is None


def test_parse_shortage_and_recall():
    s = sources.parse_shortage({"generic_name": "Lidocaine Injection", "status": "Current",
                                "therapeutic_category": "Anesthesia", "initial_posting_date": "01/02/2026"})
    assert s["therapeutic_category"] == ["Anesthesia"] and s["initial_posting_date"] == date(2026, 1, 2)
    assert sources.parse_shortage({"status": "Current"}) is None
    r = sources.parse_recall({"recall_number": "D-1-2026", "classification": "Class I", "report_date": "20261101"})
    assert r["report_date"] == date(2026, 11, 1)


def test_shortage_key_stable():
    a = {"package_ndc": "1", "presentation": "p", "generic_name": "g", "company": "c"}
    assert loader.shortage_key(a) == loader.shortage_key(dict(a))
    assert loader.shortage_key(a) != loader.shortage_key(dict(a, package_ndc="2"))


def test_modality_rules_run_in_order():
    assert sources.modality(["GENETIC"], ["CRISPR-edited CD34+ cells"]) == "Gene editing"
    assert sources.modality(["GENETIC"], ["AAV5-hFVIII"]) == "Gene therapy"
    assert sources.modality(["BIOLOGICAL"], ["CAR-T cells targeting CD19"]) == "Cell therapy"
    assert sources.modality(["BIOLOGICAL"], ["mRNA-1273 vaccine"]) == "RNA medicine"
    assert sources.modality(["BIOLOGICAL"], ["Influenza vaccine"]) == "Vaccine"
    assert sources.modality(["BIOLOGICAL"], ["Pembrolizumab"]) == "Antibody or biologic"
    assert sources.modality(["DRUG"], ["Placebo", "Metformin"]) == "Small-molecule drug"
    assert sources.modality(["DRUG"], ["Placebo matching CRISPR study"]) == "Small-molecule drug"   # placebo names ignored
    assert sources.modality([], []) == "Other"


def test_parse_study_reads_mesh_terms_and_areas_of_medicine():
    study = {"protocolSection": {
        "identificationModule": {"nctId": "NCT07654321", "briefTitle": "T"},
        "statusModule": {"overallStatus": "RECRUITING"},
        "designModule": {"phases": ["PHASE3"]}},
        "derivedSection": {"conditionBrowseModule": {
            "meshes": [{"id": "D002289", "term": "Carcinoma, Non-Small-Cell Lung"},
                       {"id": "D002289", "term": "Carcinoma, Non-Small-Cell Lung"}, {"term": "No id given"}],
            # real shape: ClinicalTrials.gov sends ancestors, no longer browseBranches
            "ancestors": [{"id": "D012142", "term": "Respiratory Tract Neoplasms"},
                          {"id": "D009369", "term": "Neoplasms"},
                          {"id": "D008171", "term": "Lung Diseases"},
                          {"id": "D012140", "term": "Respiratory Tract Diseases"}]}}}
    t = sources.parse_study(study)
    assert t["meshes"] == [{"mesh_id": "D002289", "term": "Carcinoma, Non-Small-Cell Lung"},
                           {"mesh_id": "No id given", "term": "No id given"}]
    assert t["categories"] == ["Cancer", "Lungs"]          # in priority order
    assert t["modality"] == "Other"


def test_categories_from_mesh_terms():
    assert sources.categories(["Neoplasms"]) == ["Cancer"]          # a top-level term is its own area
    assert sources.categories(["Virus Diseases", "Respiratory Tract Diseases", "Infections"]) == ["Infections", "Lungs"]
    assert sources.categories(["Endocrine System Diseases", "Metabolic Diseases"]) == ["Metabolism"]
    assert sources.categories(["Signs and Symptoms", None, ""]) == []


def test_category_order_matches_the_database_view():
    sql = (Path(__file__).parent.parent / "db" / "init" / "03_views.sql").read_text()
    listed = re.findall(r"'([^']+)'", sql[sql.index("array_position(ARRAY["):sql.index("], cat)")])
    assert listed == sources.CATEGORY_ORDER


def test_search_streams_pages_and_falls_back_when_the_api_rejects_fields(monkeypatch):
    calls, pages = [], []

    def study(n, phases, stype="INTERVENTIONAL"):
        return {"protocolSection": {"identificationModule": {"nctId": f"NCT0123456{n}", "briefTitle": "T"},
                                    "statusModule": {"overallStatus": "RECRUITING"},
                                    "designModule": {"studyType": stype, "phases": phases}}}

    def fake_get(url, params, **kw):
        calls.append(dict(params))
        if len(calls) == 1:
            raise sources.ApiError("…/studies: HTTP 400: unknown field")
        if "pageToken" not in params:
            return {"studies": [study(1, ["PHASE4"]), study(2, ["PHASE2"])], "totalCount": 3, "nextPageToken": "p2"}
        return {"studies": [study(3, [], "OBSERVATIONAL")]}

    monkeypatch.setattr(sources, "get_json", fake_get)
    seen, complete = sources.search_trials(pages.append, statuses=sources.ACTIVE_STATUSES)
    assert (seen, complete) == (3, True)
    assert [len(p) for p in pages] == [2, 1]                       # handed over page by page
    assert pages[1][0]["modality"] == "Observational study"
    assert "fields" not in calls[1]                                # retried without the field list


def test_search_reports_when_max_pages_cuts_it_short(monkeypatch):
    def fake_get(url, params, **kw):
        return {"studies": [], "totalCount": 5000, "nextPageToken": "more"}
    monkeypatch.setattr(sources, "get_json", fake_get)
    seen, complete = sources.search_trials(lambda page: None, max_pages=2)
    assert complete is False


def test_category_check_flags_a_silently_missing_field():
    assert loader.category_check(10_000, 0).startswith("data check")
    assert loader.category_check(10_000, 9_000) is None
    assert loader.category_check(100, 0) is None      # too small a sample to judge
