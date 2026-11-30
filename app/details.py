"""Everything about one trial, for the trial page: what it is, how the treatment works, who can join,
where, how it's run and what it found.

The nightly loader keeps only the fields the rankings need. When someone opens a trial, its full record
is fetched from ClinicalTrials.gov, turned into plain fields here, and saved in trial_details so the
next visitor gets it instantly. FDA drug labels (how an approved medicine works) are saved the same
way in drug_labels.

parse_* functions are pure, so tests can run them on saved API samples without the network.
"""
import logging
import re
import threading
import time
from datetime import date

from . import config, db, explain, sources
from .sources import parse_date

log = logging.getLogger(__name__)

DETAIL_MAX_AGE_DAYS = 3        # re-fetch a saved record after this long, or sooner if it changed
LABEL_MAX_AGE_DAYS = 30
MAX_SITES_PER_PLACE = 60

STATUS_LABELS = {
    "RECRUITING": "Recruiting", "NOT_YET_RECRUITING": "Not yet recruiting",
    "ACTIVE_NOT_RECRUITING": "Active, not recruiting", "ENROLLING_BY_INVITATION": "Enrolling by invitation",
    "COMPLETED": "Completed", "TERMINATED": "Stopped early", "WITHDRAWN": "Withdrawn before enrolling",
    "SUSPENDED": "Paused", "UNKNOWN": "Status unknown", "AVAILABLE": "Available",
}
ARM_TYPES = {
    "EXPERIMENTAL": "Treatment being tested", "ACTIVE_COMPARATOR": "Comparison treatment",
    "PLACEBO_COMPARATOR": "Placebo", "SHAM_COMPARATOR": "Sham (inactive) procedure",
    "NO_INTERVENTION": "No treatment", "OTHER": "Other",
}
MASKING = {
    "NONE": "Everyone knows who gets which treatment (open label).",
    "SINGLE": "One party doesn't know who gets which treatment (single blind).",
    "DOUBLE": "Two parties don't know who gets which treatment (double blind).",
    "TRIPLE": "Three parties don't know who gets which treatment (triple blind).",
    "QUADRUPLE": "Patients, doctors and the people judging the results don't know who gets which "
                 "treatment (quadruple blind).",
}
PURPOSE = {
    "TREATMENT": "treat the condition", "PREVENTION": "prevent the condition",
    "DIAGNOSTIC": "diagnose the condition", "SUPPORTIVE_CARE": "ease symptoms or side effects",
    "SCREENING": "screen for the condition", "HEALTH_SERVICES_RESEARCH": "improve how care is delivered",
    "BASIC_SCIENCE": "understand the biology", "DEVICE_FEASIBILITY": "check that a device works as intended",
    "ECT": "study a treatment approach", "OTHER": "answer another research question",
}
PHASES = {"EARLY_PHASE1": "Early Phase 1", "PHASE1": "Phase 1", "PHASE2": "Phase 2", "PHASE3": "Phase 3",
          "PHASE4": "Phase 4", "NA": None}
PHASE_MEANING = {
    "Early Phase 1": "a very small first test in people, mainly to see how the body handles the treatment",
    "Phase 1": "a first test in a small group of people, mainly to check safety and find a dose",
    "Phase 1/Phase 2": "an early test that checks safety and starts to look at whether the treatment works",
    "Phase 2": "a mid-sized test of whether the treatment works and what its side effects are",
    "Phase 2/Phase 3": "a larger test of whether the treatment works, which can lead straight into a final test",
    "Phase 3": "a large test comparing the treatment with the current standard or a placebo; good results "
               "are usually what a company takes to the FDA for approval",
    "Phase 4": "a study of a treatment that's already approved, to learn more about long-term use",
}


# ------------------------------------------------------------------ small helpers
def _date(struct):
    struct = struct or {}
    d = parse_date(struct.get("date"))
    return {"date": d.isoformat() if d else None, "estimated": struct.get("type") == "ESTIMATED"} if d else None


def _clean(text, limit=None):
    """ClinicalTrials.gov text is Markdown-ish: drop escape backslashes and tidy whitespace."""
    if not text:
        return ""
    text = text.replace("\\", "").replace("\r", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if limit and len(text) > limit:
        cut = text.rfind(". ", 0, limit)
        text = text[: cut + 1 if cut > limit * 0.6 else limit].rstrip() + " …"
    return text


def _age(value):
    """'18 Years' -> (18, 'years'); missing -> None."""
    m = re.match(r"\s*(\d+)\s*(\w+)", value or "")
    return (int(m.group(1)), m.group(2).lower().rstrip("s")) if m else None


def age_text(min_age, max_age):
    lo, hi = _age(min_age), _age(max_age)
    fmt = lambda a: f"{a[0]}" if a[1] == "year" else f"{a[0]} {a[1]}{'s' if a[0] != 1 else ''}"
    if lo and hi:
        return f"Ages {fmt(lo)} to {fmt(hi)}"
    if lo:
        return f"Ages {fmt(lo)} and older"
    if hi:
        return f"Up to age {fmt(hi)}"
    return "Any age"


def sex_text(sex):
    return {"FEMALE": "Women and girls only", "MALE": "Men and boys only"}.get((sex or "").upper(), "All sexes")


_HEADING = re.compile(r"^\s*(?:key\s+|main\s+|general\s+)?(inclusion|exclusion)\s+criteria\b.*$", re.I)
_BULLET = re.compile(r"^(\s*)(?:[*\-•–]|\d+[.)]|[a-z][.)]|[ivx]+[.)])\s+(.*)$", re.I)


def parse_criteria(text):
    """Split the eligibility text into inclusion and exclusion bullet lists.

    Each item is {"text", "level"}; level 1+ means a sub-point of the bullet above. If the text
    doesn't follow the usual layout, everything goes in "other" so nothing is lost.
    """
    text = (text or "").replace("\\", "").replace("\r", "").replace("\t", "    ")
    out = {"inclusion": [], "exclusion": [], "other": []}
    current = "other"
    for raw in text.split("\n"):
        if not raw.strip():
            continue
        h = _HEADING.match(raw)
        if h:
            current = h.group(1).lower()
            continue
        b = _BULLET.match(raw)
        if b:
            level = min(len(b.group(1)) // 2, 3)
            out[current].append({"text": re.sub(r"\s+", " ", b.group(2)).strip(), "level": level})
        elif out[current]:
            out[current][-1]["text"] += " " + raw.strip()        # a wrapped line
        else:
            out[current].append({"text": raw.strip(), "level": 0})
    return out


def _intervention_key(text):
    """'Drug: Pembrolizumab' -> 'pembrolizumab'"""
    return re.sub(r"^[A-Za-z ]+:\s*", "", text or "").strip().lower()


# ------------------------------------------------------------------ the study record
def parse_details(study):
    ps = study.get("protocolSection", {})
    ident = ps.get("identificationModule", {})
    status = ps.get("statusModule", {})
    sponsor = ps.get("sponsorCollaboratorsModule", {})
    desc = ps.get("descriptionModule", {})
    design = ps.get("designModule", {})
    info = design.get("designInfo", {}) or {}
    arms_mod = ps.get("armsInterventionsModule", {})
    outcomes = ps.get("outcomesModule", {})
    elig = ps.get("eligibilityModule", {})
    contacts = ps.get("contactsLocationsModule", {})
    refs = ps.get("referencesModule", {})
    nct = ident.get("nctId")

    phases = [PHASES.get(p) for p in design.get("phases") or [] if PHASES.get(p)]
    phase_name = "/".join(phases) if phases else None
    study_type = (design.get("studyType") or "").upper()

    # arms: which group gets what
    arms = []
    for a in arms_mod.get("armGroups") or []:
        arms.append({
            "label": a.get("label") or "",
            "type": a.get("type"),
            "type_label": ARM_TYPES.get(a.get("type"), "") if a.get("type") else "",
            "description": _clean(a.get("description"), 500),
            "interventions": [re.sub(r"^[A-Za-z ]+:\s*", "", n) for n in a.get("interventionNames") or []],
        })
    placebo_arm = any(a["type"] in ("PLACEBO_COMPARATOR", "SHAM_COMPARATOR") for a in arms)

    interventions = []
    for i in arms_mod.get("interventions") or []:
        name = (i.get("name") or "").strip()
        interventions.append({
            "name": name,
            "type": (i.get("type") or "").replace("_", " ").capitalize(),
            "raw_type": i.get("type"),
            "description": _clean(i.get("description"), 600),
            "other_names": [n.strip() for n in i.get("otherNames") or [] if n and n.strip()][:8],
            "arms": i.get("armGroupLabels") or [],
            "is_placebo": bool(re.search(r"placebo|sham", name, re.I)),
        })

    # design in one or two plain sentences
    alloc = info.get("allocation")
    masking = (info.get("maskingInfo") or {}).get("masking")
    design_bits = []
    if study_type == "OBSERVATIONAL":
        design_bits.append("An observational study: researchers follow people and record what happens, "
                           "without assigning a treatment.")
    else:
        if alloc == "RANDOMIZED":
            design_bits.append(f"Patients are assigned to {'one of the groups' if len(arms) != 2 else 'one of two groups'} "
                               "at random, so the groups can be compared fairly.")
        elif alloc == "NON_RANDOMIZED":
            design_bits.append("Patients are placed in groups, but not at random.")
        elif len(arms) <= 1:
            design_bits.append("Everyone in the study gets the same treatment; there's no comparison group.")
        if placebo_arm:
            design_bits.append("One group gets a placebo (an inactive look-alike) for comparison.")
        if masking in MASKING:
            design_bits.append(MASKING[masking])
    purpose = PURPOSE.get(info.get("primaryPurpose"))

    # who can join
    criteria = parse_criteria(elig.get("eligibilityCriteria"))
    eligibility = {
        "ages": age_text(elig.get("minimumAge"), elig.get("maximumAge")),
        "sex": sex_text(elig.get("sex")),
        "healthy_volunteers": bool(elig.get("healthyVolunteers")),
        "inclusion": criteria["inclusion"][:60],
        "exclusion": criteria["exclusion"][:60],
        "other": criteria["other"][:60],
        "population": _clean(elig.get("studyPopulation"), 600),
    }

    # where: US sites grouped by state, everything else by country
    places, total, open_sites = {}, 0, 0
    for loc in contacts.get("locations") or []:
        total += 1
        site_open = loc.get("status") in sources.OPEN_SITE_STATUSES
        open_sites += site_open
        us = loc.get("country") == "United States"
        key = ("US", loc.get("state") or "State not given") if us else ("World", loc.get("country") or "Country not given")
        place = places.setdefault(key, {"group": key[0], "name": key[1], "sites": [], "open": 0, "count": 0})
        place["count"] += 1
        place["open"] += site_open
        if len(place["sites"]) < MAX_SITES_PER_PLACE:
            c = (loc.get("contacts") or [{}])[0]
            place["sites"].append({
                "facility": loc.get("facility") or "Site name not given",
                "city": loc.get("city"), "zip": loc.get("zip"),
                "status": STATUS_LABELS.get(loc.get("status"), "") if loc.get("status") else "",
                "open": site_open,
                "contact": {k: c.get(k) for k in ("name", "phone", "email") if c.get(k)} or None,
            })
    place_list = sorted(places.values(), key=lambda p: (p["group"] != "US", -p["open"], p["name"]))
    for p in place_list:
        p["sites"].sort(key=lambda s: (not s["open"], s["city"] or "", s["facility"]))

    central = [{k: c.get(k) for k in ("name", "phone", "email") if c.get(k)}
               for c in contacts.get("centralContacts") or []]
    officials = [{"name": o.get("name"), "affiliation": o.get("affiliation"),
                  "role": (o.get("role") or "").replace("_", " ").capitalize()}
                 for o in contacts.get("overallOfficials") or [] if o.get("name")]

    references = []
    for r in refs.get("references") or []:
        if not r.get("citation"):
            continue
        references.append({
            "pmid": r.get("pmid"), "type": r.get("type"),
            "citation": _clean(r["citation"], 400),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/" if r.get("pmid") else None,
            "is_result": r.get("type") == "RESULT",
        })
    references.sort(key=lambda r: not r["is_result"])

    def outcome_list(items, limit):
        return [{"measure": _clean(o.get("measure"), 300), "time_frame": _clean(o.get("timeFrame"), 300),
                 "description": _clean(o.get("description"), 500)} for o in (items or [])[:limit]]

    results = None
    if study.get("resultsSection"):
        results = explain.results(study["resultsSection"])
        results["posted"] = (_date(status.get("resultsFirstPostDateStruct")) or {}).get("date")

    status_code = status.get("overallStatus") or "UNKNOWN"
    lead = sponsor.get("leadSponsor") or {}
    return {
        "nct_id": nct,
        "title": ident.get("briefTitle") or nct,
        "official_title": ident.get("officialTitle"),
        "acronym": ident.get("acronym"),
        "status": status_code,
        "status_label": STATUS_LABELS.get(status_code, status_code.replace("_", " ").capitalize()),
        "recruiting": status_code == "RECRUITING",
        "why_stopped": _clean(status.get("whyStopped"), 400),
        "study_type": study_type,
        "phase_name": phase_name,
        "phase_meaning": PHASE_MEANING.get(phase_name),
        "sponsor": lead.get("name"),
        "sponsor_class": lead.get("class"),
        "collaborators": [c.get("name") for c in sponsor.get("collaborators") or [] if c.get("name")][:6],
        "dates": {
            "start": _date(status.get("startDateStruct")),
            "primary_completion": _date(status.get("primaryCompletionDateStruct")),
            "completion": _date(status.get("completionDateStruct")),
            "first_posted": _date(status.get("studyFirstPostDateStruct")),
            "last_update": _date(status.get("lastUpdatePostDateStruct")),
        },
        "summary": _clean(desc.get("briefSummary"), 2500),
        "description": _clean(desc.get("detailedDescription"), 4000),
        "conditions": (ps.get("conditionsModule", {}).get("conditions") or [])[:12],
        "keywords": (ps.get("conditionsModule", {}).get("keywords") or [])[:12],
        "enrollment": (design.get("enrollmentInfo") or {}).get("count"),
        "enrollment_estimated": (design.get("enrollmentInfo") or {}).get("type") == "ESTIMATED",
        "design": {"sentences": design_bits, "purpose": purpose,
                   "randomized": alloc == "RANDOMIZED", "placebo": placebo_arm, "masking": masking},
        "arms": arms,
        "interventions": interventions,
        "primary_outcomes": outcome_list(outcomes.get("primaryOutcomes"), 6),
        "secondary_outcomes": outcome_list(outcomes.get("secondaryOutcomes"), 10),
        "eligibility": eligibility,
        "places": place_list,
        "site_count": total,
        "open_site_count": open_sites,
        "us_states": sorted({p["name"] for p in place_list if p["group"] == "US" and p["open"]}),
        "contacts": [c for c in central if c],
        "officials": officials[:4],
        "references": references[:8],
        "has_results": bool(study.get("hasResults")),
        "results": results,
        "link": f"https://clinicaltrials.gov/study/{nct}",
    }


# ------------------------------------------------------------------ FDA drug labels
_CODE_NAME = re.compile(r"^[A-Z]{1,6}[- ]?\d{2,}", re.I)     # MK-3475, RLY-2608, ABBV 123: development codes
_NOT_A_DRUG = re.compile(r"placebo|sham|standard of care|usual care|saline|vehicle|best supportive", re.I)


def label_names(intervention):
    """Names worth looking up on openFDA for one intervention, best first: its own name and any
    brand or generic names the sponsor listed. Development codes never match a label, so skip them."""
    if intervention.get("raw_type") not in ("DRUG", "BIOLOGICAL", "COMBINATION_PRODUCT"):
        return []
    if intervention.get("is_placebo") or _NOT_A_DRUG.search(intervention.get("name") or ""):
        return []
    out = []
    for n in [intervention.get("name")] + intervention.get("other_names", []):
        n = re.sub(r"[®™©]", "", n or "")
        n = re.sub(r"\s*\(.*?\)\s*", " ", n)
        n = re.sub(r"\b(injection|tablets?|capsules?|iv solution|solution|oral|infusion|\d+(\.\d+)?\s*(mg|mcg|g|ml|%)\b.*)$",
                   "", n, flags=re.I).strip(" ,.-")
        if len(n) >= 3 and not _CODE_NAME.match(n) and n.lower() not in (o.lower() for o in out):
            out.append(n)
    return out[:3]


def parse_label(payload):
    """openFDA /drug/label.json answer -> the parts a reader needs, or None."""
    results = (payload or {}).get("results") or []
    if not results:
        return None
    r = results[0]
    ofda = r.get("openfda") or {}

    def section(key, limit):
        text = " ".join(r.get(key) or [])
        text = re.sub(r"^\s*[\d.]*\s*(mechanism of action|indications and usage)\s*", "", text, flags=re.I)
        return _clean(text, limit)

    def classes(key):
        return [re.sub(r"\s*\[\w+\]$", "", c) for c in ofda.get(key) or []]

    set_id = r.get("set_id")
    return {
        "brand_names": sorted(set(ofda.get("brand_name") or []))[:4],
        "generic_name": (ofda.get("generic_name") or [None])[0],
        "drug_class": classes("pharm_class_epc"),
        "mechanism_classes": classes("pharm_class_moa"),
        "mechanism": section("mechanism_of_action", 900),
        "approved_for": section("indications_and_usage", 500),
        "route": [x.capitalize() for x in ofda.get("route") or []][:3],
        "label_url": f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_id}" if set_id else None,
    }


def fetch_label(name):
    """FDA label for a medicine name, from the saved copy if it's recent. None = no label found."""
    key = name.lower()
    row = db.one("""SELECT data, fetched_at > now() - make_interval(days => %s) AS fresh
                    FROM drug_labels WHERE name = %s""", (LABEL_MAX_AGE_DAYS, key))
    if row and row["fresh"]:
        return row["data"]
    params = {"search": f'openfda.generic_name:"{name}" openfda.brand_name:"{name}"', "limit": 1}
    if config.OPENFDA_API_KEY:
        params["api_key"] = config.OPENFDA_API_KEY
    try:
        payload = sources.get_json(f"{config.OPENFDA_BASE}/drug/label.json", params, retries=2,
                                   not_found_ok=True, pause=0, timeout=15)
    except sources.ApiError as exc:
        log.warning("openFDA label lookup for %s failed: %s", name, exc)
        return row["data"] if row else None
    data = parse_label(payload)
    db.execute("""INSERT INTO drug_labels (name, data) VALUES (%s, %s)
                  ON CONFLICT (name) DO UPDATE SET data = EXCLUDED.data, fetched_at = now()""",
               (key, db.Json(data) if data else None))
    return data


def add_labels(details, max_drugs=5):
    """Attach the FDA label (if any) to each medicine in the trial."""
    looked = 0
    for i in details["interventions"]:
        i["label"] = None
        names = label_names(i)
        if not names or looked >= max_drugs:
            continue
        looked += 1
        for n in names:
            label = fetch_label(n)
            if label:
                i["label"] = dict(label, matched_name=n)
                break
    return details


# ------------------------------------------------------------------ fetch with a saved copy
class _Throttle:
    """Keep fresh ClinicalTrials.gov requests from this app to a polite pace, whatever the traffic."""

    def __init__(self, per_minute):
        self.per_minute, self.times, self.lock = per_minute, [], threading.Lock()

    def ok(self):
        with self.lock:
            now = time.monotonic()
            self.times = [t for t in self.times if now - t < 60]
            if len(self.times) >= self.per_minute:
                return False
            self.times.append(now)
            return True


_throttle = _Throttle(per_minute=40)


class Busy(RuntimeError):
    """Too many fresh lookups this minute; the caller should ask the visitor to try again shortly."""


def get(nct_id):
    """Full details for one trial: the saved copy when it's current, otherwise a fresh download."""
    trial = db.one("SELECT last_update FROM trials WHERE nct_id = %s", (nct_id,))
    row = db.one("""SELECT data, fetched_at, last_update,
                           fetched_at > now() - make_interval(days => %s) AS recent
                    FROM trial_details WHERE nct_id = %s""", (DETAIL_MAX_AGE_DAYS, nct_id))
    newer = trial and trial["last_update"] and row and row["last_update"] \
        and _as_date(trial["last_update"]) > _as_date(row["last_update"])
    if row and row["recent"] and not newer:
        return dict(row["data"], fetched_at=row["fetched_at"], cached=True)

    if not _throttle.ok():
        if row:
            return dict(row["data"], fetched_at=row["fetched_at"], cached=True, stale=True)
        raise Busy("lots of people are opening trials right now")
    try:
        study = sources.get_json(f"{config.CTGOV_BASE}/studies/{nct_id}", {"format": "json"},
                                 retries=2, not_found_ok=True, pause=0, timeout=20)
    except sources.ApiError:
        if row:                         # ClinicalTrials.gov is down: the saved copy is better than nothing
            return dict(row["data"], fetched_at=row["fetched_at"], cached=True, stale=True)
        raise
    if not study:
        return None
    details = add_labels(parse_details(study))
    last = (details["dates"]["last_update"] or {}).get("date")
    saved = db.one("""INSERT INTO trial_details (nct_id, last_update, data) VALUES (%s, %s, %s)
                      ON CONFLICT (nct_id) DO UPDATE SET data = EXCLUDED.data, last_update = EXCLUDED.last_update,
                                                         fetched_at = now()
                      RETURNING fetched_at""", (nct_id, last, db.Json(details)))
    return dict(details, fetched_at=saved["fetched_at"], cached=False)


def _as_date(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
