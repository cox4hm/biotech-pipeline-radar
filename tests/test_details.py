"""Trial pages: parsing full ClinicalTrials.gov records, FDA labels and plain-English results.

Samples in tests/samples/ are real API answers, shortened (see tests/samples/README.md).
"""
import json
from pathlib import Path

from app import details, explain, sources

SAMPLES = Path(__file__).parent / "samples"


def load(name):
    return json.loads((SAMPLES / name).read_text())


# ------------------------------------------------------------------ a recruiting trial
def test_recruiting_trial_basics():
    d = details.parse_details(load("study_recruiting.json"))
    assert d["nct_id"] == "NCT06982521"
    assert d["status_label"] == "Recruiting" and d["recruiting"]
    assert d["phase_name"] == "Phase 3" and "FDA" in d["phase_meaning"]
    assert d["enrollment"] == 540 and d["enrollment_estimated"]
    assert d["dates"]["primary_completion"] == {"date": "2028-04-30", "estimated": True}
    assert d["results"] is None and not d["has_results"]


def test_who_can_join():
    e = details.parse_details(load("study_recruiting.json"))["eligibility"]
    assert e["ages"] == "Ages 18 and older" and e["sex"] == "All sexes" and not e["healthy_volunteers"]
    assert e["inclusion"][0]["text"] == "Patient has ECOG performance status of 0-1"
    assert len(e["exclusion"]) == 3
    # numbered sub-points keep their nesting
    levels = [c["level"] for c in e["inclusion"]]
    assert max(levels) == 2 and levels[0] == 0


def test_sites_grouped_by_state_and_country():
    d = details.parse_details(load("study_recruiting.json"))
    names = [(p["group"], p["name"]) for p in d["places"]]
    assert names[0] == ("US", "California")                  # US first, most open sites first
    assert ("World", "Spain") in names
    assert d["us_states"] == ["Arizona", "California", "Virginia"]
    assert d["site_count"] == 8
    assert d["contacts"][0]["phone"] == "617-322-0731"


def test_design_in_plain_words():
    d = details.parse_details(load("study_recruiting.json"))
    assert d["design"]["randomized"] and not d["design"]["placebo"]
    assert any("at random" in s for s in d["design"]["sentences"])
    assert any("open label" in s for s in d["design"]["sentences"])


def test_location_fields_in_the_nightly_download():
    t = sources.parse_study(load("study_recruiting.json"))
    assert t["us_states"] == ["Arizona", "California", "Virginia"]
    assert t["countries"] == ["Spain", "United Kingdom", "United States"]


# ------------------------------------------------------------------ results
def test_results_sentences():
    r = details.parse_details(load("study_results.json"))["results"]
    primary = r["outcomes"][0]
    assert primary["type"] == "Primary"
    text = " ".join(primary["plain"])
    assert "62.1% with Pembrolizumab, compared with 50.3% with SOC Chemotherapy" in text
    assert "statistically significant (p < 0.001, one-sided test)" in text
    assert "about 50% less likely" in text
    assert primary["groups"][0]["n"] == 154


def test_side_effects():
    se = details.parse_details(load("study_results.json"))["results"]["side_effects"]
    first = se["groups"][0]
    assert first["serious"] == {"n": 79, "of": 154, "pct": 79 / 154 * 100}
    assert "79 of 154 (51%) with Pembrolizumab First Course" in se["plain"][0]
    chemo = " ".join(se["plain"])
    assert "anaemia (51%)" in chemo and "neutropenia (23%)" in chemo


def test_not_significant_and_no_test():
    oms = load("outcome_measures.json")
    ns = " ".join(explain.explain_outcome(oms["least_squares_mean_not_significant"])["plain"])
    assert "not statistically significant (p = 0.1115)" in ns
    assert "-14.3 points with KarXT" in ns
    none = " ".join(explain.explain_outcome(oms["count_no_analysis"])["plain"])
    assert "2 of 10 (20%) with Imatinib" in none
    assert "didn't report a statistical test" in none
    assert "small (under 30 people)" in none


def test_p_values():
    assert explain.significant("<0.001") is True
    assert explain.significant("=0.2422") is False
    assert explain.significant("0.05") is False
    assert explain.significant("NS") is None
    assert explain.p_words("<0.0001") == "p < 0.0001"


def test_references_link_to_pubmed():
    refs = details.parse_details(load("study_results.json"))["references"]
    assert refs[0]["is_result"] and refs[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/27718847/"


# ------------------------------------------------------------------ FDA labels
def test_label_parsing():
    lab = details.parse_label(load("fda_label_fulvestrant.json"))
    assert lab["drug_class"] == ["Estrogen Receptor Antagonist"]
    assert lab["mechanism"].startswith("Many breast cancers have estrogen receptors")   # section number removed
    assert "dailymed" in lab["label_url"]
    assert details.parse_label({"results": []}) is None


def test_names_worth_looking_up():
    d = details.parse_details(load("study_results.json"))
    pembro = d["interventions"][0]
    assert details.label_names(pembro) == ["Pembrolizumab", "KEYTRUDA"]      # codes like MK-3475 skipped
    placebo = {"raw_type": "DRUG", "name": "Placebo", "is_placebo": True, "other_names": []}
    assert details.label_names(placebo) == []
    device = {"raw_type": "DEVICE", "name": "Insulin pump", "other_names": []}
    assert details.label_names(device) == []


def test_site_check():
    from app import loader
    assert loader.site_check(5000, 4000) is None
    assert "location fields" in loader.site_check(5000, 100)
    assert loader.site_check(200, 0) is None          # too few to judge
