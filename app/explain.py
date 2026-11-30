"""Turn a trial's posted results into tables and plain-English sentences.

Everything here comes from the numbers the sponsor reported to ClinicalTrials.gov: no guessing and
no AI. The sentences follow fixed rules (what was measured, what each group got, whether the
difference passed the trial's own statistical test) and say so when the record doesn't support a
conclusion. Pure functions, so tests can run them on saved samples.
"""
import re

MAX_OUTCOMES = 6          # primary outcomes first, then secondary
MAX_EXPLAINED = 3         # outcomes that get sentences; the rest are tables only
MAX_AE_GROUPS = 4
TOP_SIDE_EFFECTS = 5


# ------------------------------------------------------------------ numbers
def num(v):
    """'62.1' -> 62.1; 'NA', '' or None -> None."""
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def fmt(x, digits=1):
    """62.1 -> '62.1', 50.0 -> '50', 1234.0 -> '1,234'"""
    if x is None:
        return "–"
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    return f"{x:,.{digits}f}"


def pct(a, b):
    return None if not b else 100.0 * a / b


def parse_p(text):
    """'<0.001' -> (0.001, '<'); '=0.2422' -> (0.2422, '='); 'NS' -> (None, None)."""
    m = re.match(r"\s*([<>≤≥=]*)\s*([0-9]*\.?[0-9]+(?:[eE]-?\d+)?)", str(text or ""))
    if not m:
        return None, None
    return float(m.group(2)), (m.group(1) or "=").replace("≤", "<").replace("≥", ">")


def p_words(text):
    value, op = parse_p(text)
    if value is None:
        return None
    if op == "<":
        return f"p < {fmt_p(value)}"
    if op == ">":
        return f"p > {fmt_p(value)}"
    return f"p = {fmt_p(value)}"


def fmt_p(v):
    return f"{v:.4f}".rstrip("0").rstrip(".") if v >= 0.0001 else f"{v:.0e}"


def significant(text):
    """True if the reported p-value is below 0.05, False if above, None if it can't be read."""
    value, op = parse_p(text)
    if value is None:
        return None
    if op == "<":
        return value <= 0.05
    if op == ">":
        return False if value >= 0.05 else None
    return value < 0.05


# ------------------------------------------------------------------ one outcome
def _is_percent(unit):
    return bool(re.search(r"percent|%", unit or "", re.I))


def outcome_table(o):
    """Groups with their value, ready to show, for the first category of the first class.

    Results broken down into several categories (for example by severity) are kept as rows."""
    groups = {g["id"]: {"id": g["id"], "title": g.get("title") or g["id"]} for g in o.get("groups") or []}
    for d in (o.get("denoms") or [])[:1]:
        for c in d.get("counts") or []:
            if c.get("groupId") in groups:
                groups[c["groupId"]]["n"] = num(c.get("value"))
    unit = o.get("unitOfMeasure") or ""
    param = (o.get("paramType") or "").upper()
    rows = []
    for cls in o.get("classes") or []:
        for cat in cls.get("categories") or []:
            label = " ".join(x for x in (cls.get("title"), cat.get("title")) if x)
            cells = {}
            for m in cat.get("measurements") or []:
                g = groups.get(m.get("groupId"))
                if not g:
                    continue
                v = num(m.get("value"))
                cell = {"value": v, "raw": m.get("value"), "spread": num(m.get("spread")),
                        "low": num(m.get("lowerLimit")), "high": num(m.get("upperLimit"))}
                if param == "COUNT_OF_PARTICIPANTS" and v is not None and g.get("n"):
                    cell["pct"] = pct(v, g["n"])
                cell["display"] = display(cell, unit, param, g.get("n"))
                cells[g["id"]] = cell
            rows.append({"label": label, "cells": cells})
    return list(groups.values()), rows


def display(cell, unit, param, n=None):
    v = cell["value"]
    if v is None:
        return cell.get("raw") or "Not reported"
    if param == "COUNT_OF_PARTICIPANTS":
        return f"{fmt(v)} of {fmt(n)} ({fmt(cell['pct'], 0)}%)" if cell.get("pct") is not None else f"{fmt(v)} people"
    if _is_percent(unit):
        return f"{fmt(v)}%"
    short = re.sub(r"(?i)^(score on a scale|units on a scale)$", "points", unit or "").strip()
    return f"{fmt(v)} {short}".strip()


PARAM_WORDS = {
    "MEAN": "On average", "LEAST_SQUARES_MEAN": "On average (adjusted)", "GEOMETRIC_MEAN": "On average",
    "GEOMETRIC_LEAST_SQUARES_MEAN": "On average (adjusted)", "MEDIAN": "Typically (median)",
    "LOG_MEAN": "On average", "COUNT_OF_PARTICIPANTS": "", "COUNT_OF_UNITS": "", "NUMBER": "",
}
EVENT_WORDS = re.compile(r"surviv|progress|death|mortality|event|relapse|recurren|time to|hospitali", re.I)


def compare_sentence(o, groups, row):
    """'62.1% with Pembrolizumab compared with 50.3% with SOC Chemotherapy.'"""
    shown = [(g, row["cells"].get(g["id"])) for g in groups if row["cells"].get(g["id"])]
    if not shown:
        return None
    lead = PARAM_WORDS.get((o.get("paramType") or "").upper(), "")
    parts = [f"{c['display']} with {g['title']}" for g, c in shown[:4]]
    if len(parts) == 1:
        body = parts[0]
    elif len(parts) == 2:
        body = f"{parts[0]}, compared with {parts[1]}"
    else:
        body = ", ".join(parts[:-1]) + f" and {parts[-1]}"
    return f"{lead}: {body}." if lead else f"{body[0].upper()}{body[1:]}."


def analysis_sentences(o, a, groups):
    """What the trial's own statistical test says about the difference."""
    names = {g["id"]: g["title"] for g in groups}
    ids = a.get("groupIds") or []
    pair = [names.get(i, i) for i in ids[:2]]
    out = []
    ptxt = p_words(a.get("pValue"))
    sig = significant(a.get("pValue"))
    one_sided = "one-sided" in (a.get("pValueComment") or "").lower()
    ptxt_full = f"{ptxt}{', one-sided test' if one_sided and ptxt else ''}" if ptxt else None
    noninf = "NON_INFERIORITY" in (a.get("nonInferiorityType") or "").upper()
    if sig is True:
        if noninf:
            out.append(f"The trial's statistical test found {pair[0] if pair else 'the treatment'} was not worse than "
                       f"{pair[1] if len(pair) > 1 else 'the comparison'} by more than the margin the trial set "
                       f"({ptxt_full}).")
        else:
            out.append(f"That difference is statistically significant ({ptxt_full}), meaning it's unlikely to be "
                       "due to chance alone.")
    elif sig is False:
        out.append(f"That difference is not statistically significant ({ptxt_full}), so it could be due to chance. "
                   "On this measure, the trial didn't show a clear difference between the groups.")

    ptype = (a.get("paramType") or "").lower()
    value = num(a.get("paramValue"))
    lo, hi = num(a.get("ciLowerLimit")), num(a.get("ciUpperLimit"))
    if value is not None and "hazard" in ptype and len(pair) == 2:
        change = round(abs(1 - value) * 100)
        what = "have the event this measure tracks (such as the disease getting worse, or death)" \
            if EVENT_WORDS.search(o.get("title") or "") else "have the event this measure tracks"
        if value < 1:
            out.append(f"The hazard ratio of {fmt(value, 2)} means that at any point during the study, people on "
                       f"{pair[0]} were about {change}% less likely to {what} than people on {pair[1]}.")
        elif value > 1:
            out.append(f"The hazard ratio of {fmt(value, 2)} means that at any point during the study, people on "
                       f"{pair[0]} were about {change}% more likely to {what} than people on {pair[1]}.")
    elif value is not None and "difference" in ptype and len(pair) == 2:
        unit = re.sub(r"(?i)^(score on a scale|units on a scale)$", "points", o.get("unitOfMeasure") or "")
        unit = "percentage points" if _is_percent(unit) else unit
        out.append(f"The difference between {pair[0]} and {pair[1]} was {fmt(value, 2)} {unit}".rstrip() + ".")
    elif value is not None and ("odds ratio" in ptype or "risk ratio" in ptype or "relative risk" in ptype) and len(pair) == 2:
        kind = "odds" if "odds" in ptype else "chance"
        out.append(f"The {kind} of this outcome with {pair[0]} were {fmt(value, 2)} times those with {pair[1]}.")
    if lo is not None and hi is not None and a.get("ciPctValue"):
        out.append(f"The trial's {fmt(num(a.get('ciPctValue')), 0)}% confidence interval runs from {fmt(lo, 2)} to "
                   f"{fmt(hi, 2)}: the range the true value most likely falls in.")
    return out


def explain_outcome(o):
    groups, rows = outcome_table(o)
    unit = o.get("unitOfMeasure") or ""
    plain = []
    title = (o.get("title") or "").strip()
    if title:
        tf = (o.get("timeFrame") or "").strip().rstrip(".")
        plain.append(f"What they measured: {title}" + (f" ({tf[0].lower() + tf[1:]})" if tf else "") + ".")
    if len(rows) == 1:
        s = compare_sentence(o, groups, rows[0])
        if s:
            plain.append(s)
    elif len(rows) > 1:
        plain.append(f"The results are split into {len(rows)} categories; see the table.")
    analyses = o.get("analyses") or []
    if len(groups) == 1:
        plain.append("Everyone in this part of the trial got the same treatment, so there's no comparison group "
                     "to measure against.")
    elif analyses:
        plain.extend(analysis_sentences(o, analyses[0], groups))
    elif len(groups) > 1:
        plain.append("The trial didn't report a statistical test for this comparison, so we can't say whether "
                     "the difference is bigger than chance would explain.")
    small = [g for g in groups if g.get("n") is not None and g["n"] < 30]
    if small and len(groups) > 1:
        plain.append("Some groups are small (under 30 people), so these numbers can swing a lot by chance.")
    return {
        "type": (o.get("type") or "").capitalize(),
        "title": title,
        "description": (o.get("description") or "").replace("\\", "")[:600],
        "time_frame": o.get("timeFrame"),
        "unit": unit,
        "param": o.get("paramType"),
        "dispersion": o.get("dispersionType"),
        "groups": groups,
        "rows": rows[:12],
        "analyses": [{"groups": a.get("groupIds") or [], "p": p_words(a.get("pValue")),
                      "significant": significant(a.get("pValue")), "method": a.get("statisticalMethod"),
                      "estimate": a.get("paramType"), "value": a.get("paramValue"),
                      "ci": [a.get("ciLowerLimit"), a.get("ciUpperLimit")] if a.get("ciLowerLimit") else None}
                     for a in analyses[:3]],
        "plain": plain,
        "status": o.get("reportingStatus"),
    }


# ------------------------------------------------------------------ side effects
def side_effects(ae):
    if not ae:
        return None
    groups = [g for g in ae.get("eventGroups") or [] if (g.get("seriousNumAtRisk") or g.get("otherNumAtRisk"))]
    groups.sort(key=lambda g: -(g.get("seriousNumAtRisk") or g.get("otherNumAtRisk") or 0))
    groups = groups[:MAX_AE_GROUPS]
    ids = [g["id"] for g in groups]

    def rate(g, kind):
        a, n = g.get(f"{kind}NumAffected"), g.get(f"{kind}NumAtRisk")
        return {"n": a, "of": n, "pct": pct(a, n) if a is not None else None}

    table = [{"id": g["id"], "title": g.get("title") or g["id"], "serious": rate(g, "serious"),
              "other": rate(g, "other"), "deaths": rate(g, "deaths")} for g in groups]

    def top(events):
        """Most frequent events in each of the main groups."""
        per = {}
        for e in events or []:
            for s in e.get("stats") or []:
                if s.get("groupId") in ids and s.get("numAtRisk"):
                    per.setdefault(s["groupId"], []).append(
                        {"term": e.get("term"), "n": s.get("numAffected") or 0, "of": s["numAtRisk"],
                         "pct": pct(s.get("numAffected") or 0, s["numAtRisk"])})
        return {gid: sorted(v, key=lambda x: -x["pct"])[:TOP_SIDE_EFFECTS] for gid, v in per.items()}

    common = top(ae.get("otherEvents"))
    serious_top = top(ae.get("seriousEvents"))
    plain = []
    with_serious = [t for t in table if t["serious"]["of"]]
    if with_serious:
        parts = [f"{t['serious']['n']} of {t['serious']['of']} ({fmt(t['serious']['pct'], 0)}%) with {t['title']}"
                 for t in with_serious]
        plain.append("Serious medical problems during the study: " + "; ".join(parts) + ".")
    for t in table[:2]:
        items = [x for x in common.get(t["id"], []) if x["n"] and x["pct"] >= 5][:3]
        if items:
            plain.append(f"Most common other side effects with {t['title']}: " +
                         ", ".join(f"{x['term'].lower()} ({fmt(x['pct'], 0)}%)" for x in items) + ".")
    plain.append("“Serious” is a regulatory term: the problem led to a hospital stay, was life-threatening, caused "
                 "lasting harm or death. Every problem is recorded whether or not the treatment caused it, so "
                 "comparing the groups matters more than any single number.")
    return {
        "time_frame": ae.get("timeFrame"),
        "threshold": ae.get("frequencyThreshold"),
        "groups": table,
        "common": common,
        "serious_top": serious_top,
        "plain": plain,
    }


# ------------------------------------------------------------------ everything
def results(section):
    oms = (section.get("outcomeMeasuresModule") or {}).get("outcomeMeasures") or []
    oms = [o for o in oms if (o.get("reportingStatus") or "POSTED") == "POSTED"]
    oms.sort(key=lambda o: {"PRIMARY": 0, "SECONDARY": 1}.get(o.get("type"), 2))
    outcomes = [explain_outcome(o) for o in oms[:MAX_OUTCOMES]]
    for i, o in enumerate(outcomes):
        o["explained"] = i < MAX_EXPLAINED
    more = section.get("moreInfoModule") or {}
    return {
        "outcomes": outcomes,
        "outcome_total": len(oms),
        "side_effects": side_effects(section.get("adverseEventsModule")),
        "limitations": ((more.get("limitationsAndCaveats") or {}).get("description") or "").replace("\\", "")[:800],
        "caveat": ("These are the trial's own reported numbers, explained in plain words. One trial rarely "
                   "settles a question on its own: doctors weigh it alongside other studies and each "
                   "patient's situation."),
    }
