"""Clients for ClinicalTrials.gov (API v2) and openFDA. Both are free and need no key.

The parse_* functions are pure so they can be unit-tested without the network.
"""
import logging
import re
import time
from datetime import date, datetime

import requests

from . import config

log = logging.getLogger(__name__)

_session = requests.Session()
_session.headers.update({"User-Agent": "biotech-pipeline-radar (student portfolio project)"})


class ApiError(RuntimeError):
    pass


def get_json(url, params, retries=4, not_found_ok=False, pause=None, timeout=90):
    """GET a JSON document, retrying on network errors and busy servers. The nightly loader pauses
    between requests to be polite; the web app passes pause=0 so a visitor isn't kept waiting."""
    for attempt in range(1, retries + 1):
        time.sleep(config.REQUEST_PAUSE_SECONDS if pause is None else pause)
        try:
            resp = _session.get(url, params=params, timeout=timeout)
        except requests.RequestException as exc:
            if attempt == retries:
                raise ApiError(f"{url}: {exc}") from exc
            time.sleep(2 ** attempt)
            continue
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 404 and not_found_ok:     # openFDA answers 404 for "no matches"
            return None
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            log.warning("%s HTTP %d, retry %d", url, resp.status_code, attempt)
            time.sleep(2 ** attempt * 2)
            continue
        raise ApiError(f"{url}: HTTP {resp.status_code}: {resp.text[:300]}")
    raise ApiError(f"{url}: gave up")


# ------------------------------------------------------------------ dates
def parse_date(value):
    """Accepts 2025-03-14, 2025-03 (first of month), 20250314 and 03/14/2025."""
    if not value:
        return None
    v = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%m/%d/%Y", "%Y-%m"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    m = re.match(r"(\d{4}-\d{2}-\d{2})", v)
    return date.fromisoformat(m.group(1)) if m else None


# ------------------------------------------------------------------ ClinicalTrials.gov
TRIAL_FIELDS = ",".join([
    "NCTId", "BriefTitle", "Acronym", "OverallStatus", "Phase", "StudyType",
    "StartDate", "PrimaryCompletionDate", "CompletionDate", "StudyFirstPostDate", "LastUpdatePostDate",
    "EnrollmentCount", "LeadSponsorName", "LeadSponsorClass",
    "InterventionType", "InterventionName", "Condition", "HasResults",
    "ConditionMeshId", "ConditionMeshTerm", "ConditionAncestorTerm",
    "LocationStatus", "LocationState", "LocationCountry",
])

# A site counts toward "recruiting in your state" unless it says it has stopped
OPEN_SITE_STATUSES = {None, "", "RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION", "AVAILABLE"}

ACTIVE_STATUSES = ["RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION"]
ENDED_STATUSES = ["COMPLETED", "TERMINATED", "WITHDRAWN", "SUSPENDED"]
TRACKED_STATUSES = set(ACTIVE_STATUSES + ENDED_STATUSES)

PHASE_RANK = {
    ("EARLY_PHASE1",): 0.5, ("PHASE1",): 1.0, ("PHASE1", "PHASE2"): 1.5, ("PHASE2",): 2.0,
    ("PHASE2", "PHASE3"): 2.5, ("PHASE3",): 3.0, ("PHASE4",): 4.0,
}


def phase_info(phases):
    """['PHASE1', 'PHASE2'] -> ('PHASE1/PHASE2', 1.5). 'NA' or nothing -> (None, None)."""
    ps = tuple(sorted(p for p in (phases or []) if p and p != "NA"))
    if not ps:
        return None, None
    return "/".join(ps), PHASE_RANK.get(ps, max(PHASE_RANK.get((p,), 0) for p in ps) or None)


# Kind of treatment, from the intervention types and names. Rules run in order and
# the first match wins, so a CRISPR trial counts as gene editing, not gene therapy.
MODALITY_RULES = [
    ("Gene editing", None, r"crispr|cas9|base edit|prime edit|gene edit|zinc finger|talen"),
    ("Gene therapy", {"GENETIC"}, r"\baav|gene therapy|gene transfer|lentivir|adeno-associated|vector"),
    ("Cell therapy", None, r"car[- ]?t\b|car-nk|cell therapy|stem cell|\btils?\b|nk cells?|"
                           r"t[- ]cells?\b|mesenchymal|autologous cells?|allogeneic cells?"),
    ("RNA medicine", None, r"mrna|sirna|antisense|oligonucleotide|\basos?\b|rnai"),
    ("Vaccine", None, r"vaccin"),
    ("Antibody or biologic", {"BIOLOGICAL"}, r"mab\b|antibod|fusion protein|biosimilar"),
    ("Small-molecule drug", {"DRUG", "COMBINATION_PRODUCT", "DIETARY_SUPPLEMENT"}, None),
    ("Device", {"DEVICE", "DIAGNOSTIC_TEST"}, None),
    ("Procedure or radiation", {"PROCEDURE", "RADIATION"}, None),
    ("Behavioral", {"BEHAVIORAL"}, None),
]
MODALITIES = [m for m, _, _ in MODALITY_RULES] + ["Other", "Observational study"]


def modality(types, names):
    text = " ".join(n for n in names if "placebo" not in n.lower()).lower()
    types = set(types or [])
    for label, type_set, pattern in MODALITY_RULES:
        if pattern and re.search(pattern, text):
            return label
        if type_set and types & type_set:
            return label
    return "Other"


def _date_struct(module, name):
    return parse_date((module.get(name) or {}).get("date"))


def parse_study(study):
    ps = study.get("protocolSection", {})
    ident = ps.get("identificationModule", {})
    status = ps.get("statusModule", {})
    design = ps.get("designModule", {})
    sponsor = ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {})
    arms = ps.get("armsInterventionsModule", {})
    nct = ident.get("nctId")
    if not nct:
        return None
    phase, rank = phase_info(design.get("phases"))
    study_type = (design.get("studyType") or "INTERVENTIONAL").upper()
    interventions = arms.get("interventions") or []
    browse = study.get("derivedSection", {}).get("conditionBrowseModule", {})
    meshes, seen = [], set()
    for m in browse.get("meshes") or []:
        key = m.get("id") or m.get("term")
        if key and m.get("term") and key not in seen:
            seen.add(key)
            meshes.append({"mesh_id": key, "term": m["term"]})
    locations = ps.get("contactsLocationsModule", {}).get("locations") or []
    return {
        "nct_id": nct,
        "title": ident.get("briefTitle") or nct,
        "acronym": ident.get("acronym"),
        "status": status.get("overallStatus") or "UNKNOWN",
        "phase": phase,
        "phase_rank": rank,
        "start_date": _date_struct(status, "startDateStruct"),
        "primary_completion_date": _date_struct(status, "primaryCompletionDateStruct"),
        "completion_date": _date_struct(status, "completionDateStruct"),
        "first_posted": _date_struct(status, "studyFirstPostDateStruct"),
        "last_update": _date_struct(status, "lastUpdatePostDateStruct"),
        "enrollment": (design.get("enrollmentInfo") or {}).get("count"),
        "sponsor": sponsor.get("name"),
        "sponsor_class": sponsor.get("class"),
        "intervention_types": sorted({i.get("type") for i in interventions if i.get("type")}),
        "interventions": [i.get("name") for i in interventions if i.get("name")][:12],
        "conditions": (ps.get("conditionsModule", {}).get("conditions") or [])[:12],
        "has_results": bool(study.get("hasResults")),
        "us_states": sorted({l["state"].strip() for l in locations
                             if l.get("country") == "United States" and l.get("state")
                             and l.get("status") in OPEN_SITE_STATUSES}),
        "countries": sorted({l["country"].strip() for l in locations if l.get("country")}),
        "meshes": meshes,
        "categories": categories([m["term"] for m in meshes] +
                                 [a.get("term") for a in browse.get("ancestors") or []]),
        "study_type": study_type,
        "modality": modality([i.get("type") for i in interventions if i.get("type")],
                             [i.get("name") or "" for i in interventions])
                    if study_type == "INTERVENTIONAL" else "Observational study",
    }


# Area of medicine, worked out from the MeSH disease hierarchy. ClinicalTrials.gov lists every
# broader term above a study's diseases ("ancestors"): lung cancer sits under Neoplasms and
# under Respiratory Tract Diseases. These are the upper levels of MeSH's disease tree (C01-C26).
# (ClinicalTrials.gov used to send ready-made topic groups too, but stopped; see the README.)
CATEGORY_TERMS = {
    "Cancer": ["Neoplasms"],
    "Infections": ["Infections", "Bacterial Infections and Mycoses", "Bacterial Infections", "Mycoses",
                   "Virus Diseases", "Parasitic Diseases", "Communicable Diseases"],
    "Brain and nerves": ["Nervous System Diseases"],
    "Mental health": ["Mental Disorders", "Behavior and Behavior Mechanisms", "Substance-Related Disorders"],
    "Heart and blood": ["Cardiovascular Diseases", "Hemic and Lymphatic Diseases", "Hematologic Diseases"],
    "Metabolism": ["Nutritional and Metabolic Diseases", "Metabolic Diseases", "Nutrition Disorders",
                   "Endocrine System Diseases"],
    "Lungs": ["Respiratory Tract Diseases"],
    "Immune system": ["Immune System Diseases"],
    "Digestive system": ["Digestive System Diseases"],
    "Kidneys and reproduction": ["Urogenital Diseases", "Female Urogenital Diseases and Pregnancy Complications",
                                 "Male Urogenital Diseases", "Pregnancy Complications", "Urologic Diseases",
                                 "Kidney Diseases", "Genital Diseases"],
    "Muscles and bones": ["Musculoskeletal Diseases"],
    "Skin": ["Skin and Connective Tissue Diseases", "Skin Diseases"],
    "Eyes": ["Eye Diseases"],
    "Ear, nose and throat": ["Otorhinolaryngologic Diseases"],
    "Mouth and teeth": ["Stomatognathic Diseases", "Mouth Diseases", "Tooth Diseases"],
    "Injuries": ["Wounds and Injuries"],
    "Birth and genetic conditions": ["Congenital, Hereditary, and Neonatal Diseases and Abnormalities"],
}
# When a disease belongs to several areas, the first one in this order wins (lung cancer is
# Cancer, not Lungs; COVID-19 is Infections). The database uses the same order.
CATEGORY_ORDER = list(CATEGORY_TERMS)
_TERM_TO_CATEGORY = {t.lower(): c for c, terms in CATEGORY_TERMS.items() for t in terms}


def categories(terms):
    """Areas of medicine for a list of MeSH terms (a study's diseases plus their ancestors)."""
    found = {_TERM_TO_CATEGORY[t.lower()] for t in terms if t and t.lower() in _TERM_TO_CATEGORY}
    return [c for c in CATEGORY_ORDER if c in found]


PIPELINE_FILTER = ("AREA[StudyType]INTERVENTIONAL AND (AREA[Phase]EARLY_PHASE1 OR AREA[Phase]PHASE1 "
                   "OR AREA[Phase]PHASE2 OR AREA[Phase]PHASE3)")


def search_trials(on_page, statuses=None, updated_since=None, pipeline_only=False,
                  max_pages=400, page_size=1000, label="studies"):
    """Download every matching study, one page of up to 1,000 at a time.

    Each parsed page is handed to on_page(list_of_studies) right away, so even a few hundred
    thousand studies never sit in memory together. statuses=None means any status;
    pipeline_only keeps Early Phase 1 - Phase 3 treatment trials (used by the quick start).
    Returns (studies_seen, complete): complete is False if max_pages cut the download short.
    """
    params = {"format": "json", "pageSize": page_size, "countTotal": "true", "fields": TRIAL_FIELDS}
    if statuses:
        params["filter.overallStatus"] = ",".join(statuses)
    clauses = [PIPELINE_FILTER] if pipeline_only else []
    if updated_since:
        clauses.append(f"AREA[LastUpdatePostDate]RANGE[{updated_since},MAX]")
    if clauses:
        params["filter.advanced"] = " AND ".join(clauses)
    url = f"{config.CTGOV_BASE}/studies"
    local_filter = False
    try:
        payload = get_json(url, params)
    except ApiError as exc:
        if "HTTP 400" not in str(exc):
            raise
        # If ClinicalTrials.gov ever renames a field or changes its filter syntax, fall back to a
        # plainer query and filter here instead: slower, but the update still works.
        log.warning("ClinicalTrials.gov rejected the query (%s); retrying a simpler one", exc)
        params.pop("fields")
        if pipeline_only:
            local_filter = True
            rest = [c for c in clauses if c != PIPELINE_FILTER]
            if rest:
                params["filter.advanced"] = " AND ".join(rest)
            else:
                params.pop("filter.advanced", None)
        payload = get_json(url, params)

    total, seen, started = payload.get("totalCount"), 0, time.monotonic()
    for page in range(max_pages):
        studies = [t for t in (parse_study(st) for st in payload.get("studies", [])) if t]
        if local_filter:
            studies = [t for t in studies if t["study_type"] == "INTERVENTIONAL"
                       and t["phase_rank"] is not None and t["phase_rank"] <= 3]
        seen += len(payload.get("studies", []))
        on_page(studies)
        if (page + 1) % 10 == 0 and total:
            rate = seen / max(time.monotonic() - started, 1)
            left = max(total - seen, 0) / max(rate, 1) / 60
            log.info("%s: downloaded %s of %s (about %.0f min left)", label, f"{seen:,}", f"{total:,}", left)
        token = payload.get("nextPageToken")
        if not token:
            log.info("%s: downloaded all %s", label, f"{seen:,}")
            return seen, True
        if page == max_pages - 1:
            break
        params = dict(params, pageToken=token)
        params.pop("countTotal", None)
        payload = get_json(url, params)
    log.warning("stopped after %d pages (%d of %s studies); raise max_pages to load them all",
                max_pages, seen, total)
    return seen, False


# ------------------------------------------------------------------ openFDA
def _openfda(path, search, limit=1000, max_records=25000, sort=None):
    params = {"search": search, "limit": limit}
    if sort:
        params["sort"] = sort
    if config.OPENFDA_API_KEY:
        params["api_key"] = config.OPENFDA_API_KEY
    out, skip = [], 0
    while skip < max_records:
        payload = get_json(f"{config.OPENFDA_BASE}{path}", dict(params, skip=skip), not_found_ok=True)
        if not payload:
            break
        rows = payload.get("results", [])
        out.extend(rows)
        total = payload.get("meta", {}).get("results", {}).get("total", 0)
        skip += limit
        if not rows or skip >= total:
            break
    return out


def _first(v):
    return v[0] if isinstance(v, list) and v else (v if not isinstance(v, list) else None)


def parse_shortage(r):
    generic = _first(r.get("generic_name"))
    if not generic:
        return None
    cats = r.get("therapeutic_category") or []
    if isinstance(cats, str):
        cats = [cats]
    return {
        "generic_name": generic.strip(),
        "proprietary_name": _first(r.get("proprietary_name")),
        "company": _first(r.get("company_name")),
        "presentation": _first(r.get("presentation")),
        "package_ndc": _first(r.get("package_ndc")),
        "status": (r.get("status") or "Unknown").strip(),
        "therapeutic_category": [c.strip() for c in cats if c and c.strip()],
        "dosage_form": _first(r.get("dosage_form")),
        "availability": _first(r.get("availability")),
        "shortage_reason": _first(r.get("shortage_reason")),
        "initial_posting_date": parse_date(r.get("initial_posting_date")),
        "update_date": parse_date(r.get("update_date")),
    }


def parse_recall(r):
    if not r.get("recall_number"):
        return None
    return {
        "recall_number": r["recall_number"],
        "classification": r.get("classification"),
        "status": r.get("status"),
        "product_description": (r.get("product_description") or "")[:1000],
        "reason": (r.get("reason_for_recall") or "")[:1000],
        "firm": r.get("recalling_firm"),
        "report_date": parse_date(r.get("report_date")),
        "initiation_date": parse_date(r.get("recall_initiation_date")),
        "state": r.get("state"),
        "country": r.get("country"),
        "voluntary_mandated": r.get("voluntary_mandated"),
    }


def drug_shortages():
    """Every shortage record (current, resolved and to-be-discontinued)."""
    rows = _openfda("/drug/shortages.json", search="_exists_:generic_name")
    return [p for p in (parse_shortage(r) for r in rows) if p]


def drug_recalls(start, end):
    search = f"report_date:[{start:%Y%m%d} TO {end:%Y%m%d}]"
    rows = _openfda("/drug/enforcement.json", search=search, sort="report_date:desc")
    return [p for p in (parse_recall(r) for r in rows) if p]
