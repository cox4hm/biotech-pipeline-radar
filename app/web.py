"""Flask web app: dashboard, JSON API and a small admin page."""
import hmac
import json
import re
from datetime import date, datetime
from decimal import Decimal

from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for
from flask.json.provider import DefaultJSONProvider

from . import config, db, details, sources
from .sources import MODALITIES

# What the explorer can rank by: URL value -> column in condition_stats
METRICS = {
    "active": "active", "late": "late", "new": "new_12m", "industry": "industry", "patients": "patients",
}
SCOPES = ("pipeline", "treatments", "all")
STAT_COLS = """s.mesh_id, s.term, s.active, s.late, s.new_12m, s.industry, s.patients, s.completed_3y,
               s.stopped_3y, s.p_early1, s.p1, s.p1_2, s.p2, s.p2_3, s.p3, s.p4, s.p_na, s.p_obs,
               coalesce(cat.category, 'Other') AS category"""


class JSONProvider(DefaultJSONProvider):
    def default(self, o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        return super().default(o)


def _scope_arg():
    sc = request.args.get("scope", "pipeline")
    return sc if sc in SCOPES else "pipeline"


def _modality_arg():
    m = request.args.get("modality", "All")
    return m if m in MODALITIES else "All"


def explorer(metric, modality, category, scope):
    col = METRICS.get(metric, "active")
    params = {"modality": modality, "category": category, "scope": scope}
    cat_filter = "AND coalesce(cat.category, 'Other') = %(category)s" if category else ""
    rows = db.query(f"""
        SELECT {STAT_COLS}
        FROM condition_stats s LEFT JOIN condition_category cat USING (mesh_id)
        WHERE s.scope = %(scope)s AND s.modality = %(modality)s AND s.active > 0 AND s.{col} > 0
          AND NOT (s.term = ANY(excluded_terms())) {cat_filter}
        ORDER BY s.{col} DESC, s.active DESC, s.term
        LIMIT 50""", params)
    pinned = db.query(f"""
        SELECT {STAT_COLS}
        FROM condition_stats s LEFT JOIN condition_category cat USING (mesh_id)
        WHERE s.scope = %(scope)s AND s.modality = %(modality)s
          AND s.term IN (SELECT term FROM pinned_conditions)
        ORDER BY s.{col} DESC""", params)
    for p in pinned:      # where each pinned disease ranks overall, for its rank label
        p["rank"] = db.one(f"""
            SELECT count(*) + 1 AS r FROM condition_stats s
            WHERE s.scope = %(scope)s AND s.modality = %(modality)s AND s.active > 0
              AND NOT (s.term = ANY(excluded_terms())) AND s.{col} > %(v)s""",
            dict(params, v=p[col]))["r"]
    categories = db.query("""
        SELECT coalesce(cat.category, 'Other') AS category, count(*) AS diseases, sum(s.active) AS trials
        FROM condition_stats s LEFT JOIN condition_category cat USING (mesh_id)
        WHERE s.scope = %(scope)s AND s.modality = 'All' AND s.active >= 10
          AND NOT (s.term = ANY(excluded_terms()))
        GROUP BY 1 ORDER BY 3 DESC""", params)
    modalities = db.query("""
        SELECT modality, count(*) AS trials,
               count(*) FILTER (WHERE phase_rank BETWEEN 2.5 AND 3 AND study_type = 'INTERVENTIONAL') AS late
        FROM trials WHERE is_active(status) AND in_scope(%(scope)s, study_type, phase_rank)
        GROUP BY 1 ORDER BY 2 DESC""", params)
    return {"metric": metric if metric in METRICS else "active", "modality": modality, "scope": scope,
            "category": category, "rows": rows, "pinned": pinned, "categories": categories,
            "modalities": modalities}


def overview():
    return {
        "headline": db.one("SELECT * FROM headline()") or {},
        "events": db.query("""
            SELECT e.*, t.phase_rank,
                   (SELECT c.term FROM trial_conditions c WHERE c.nct_id = e.nct_id
                     AND NOT (c.term = ANY(excluded_terms())) ORDER BY c.term LIMIT 1) AS disease
            FROM events e LEFT JOIN trials t USING (nct_id)
            ORDER BY e.created_at DESC, e.id DESC LIMIT 16"""),
        "shortage_categories": db.query("""SELECT * FROM v_shortage_categories
                                           ORDER BY drugs DESC, category LIMIT 10"""),
        "shortages": db.query("""SELECT * FROM v_shortage_drugs
                                 ORDER BY first_posted DESC NULLS LAST LIMIT 12"""),
        "shortage_reasons": db.query("""
            SELECT coalesce(reason, 'Not stated') AS reason, count(*) AS drugs
            FROM v_shortage_drugs GROUP BY 1 ORDER BY 2 DESC LIMIT 6"""),
        "recalls_monthly": db.query("SELECT * FROM v_recalls_monthly ORDER BY month"),
        "recent_class1": db.query("""
            SELECT recall_number, product_description, reason, firm, report_date, status
            FROM recalls WHERE classification = 'Class I'
            ORDER BY report_date DESC NULLS LAST LIMIT 8"""),
        "last_run": db.one("""SELECT id, source, started_at, finished_at, status, rows_written, message
                              FROM fetch_runs ORDER BY id DESC LIMIT 1"""),
        "modality_list": MODALITIES,
    }


def condition(mesh_id, modality, scope):
    stat = f"""SELECT {STAT_COLS}
               FROM condition_stats s LEFT JOIN condition_category cat USING (mesh_id)
               WHERE s.mesh_id = %s AND s.scope = %s AND s.modality = %s"""
    head = db.one(stat, (mesh_id, scope, modality))
    if not head:                       # nothing in this view: fall back to every study, all types
        scope, modality = "all", "All"
        head = db.one(stat, (mesh_id, scope, modality))
        if not head:
            return None
    mod = "" if modality == "All" else "AND modality = %(modality)s"
    sc = "AND in_scope(%(scope)s, study_type, phase_rank)"
    p = {"mesh": mesh_id, "modality": modality, "scope": scope}
    head["modality_filter"], head["scope"] = modality, scope
    head["pinned"] = bool(db.one("SELECT 1 AS x FROM pinned_conditions WHERE term = %s", (head["term"],)))
    head["modalities"] = db.query("""
        SELECT modality, active FROM condition_stats
        WHERE mesh_id = %(mesh)s AND scope = %(scope)s AND modality <> 'All' AND active > 0
        ORDER BY active DESC""", p)
    head["sponsors"] = db.query(f"""
        SELECT sponsor, max(sponsor_class) AS sponsor_class, count(*) AS trials,
               count(*) FILTER (WHERE phase_rank BETWEEN 2.5 AND 3) AS late
        FROM v_condition_trials
        WHERE mesh_id = %(mesh)s AND active AND sponsor IS NOT NULL {mod} {sc}
        GROUP BY sponsor ORDER BY 3 DESC, 4 DESC, 1 LIMIT 8""", p)
    head["finish_line"] = db.query(f"""
        SELECT nct_id, title, acronym, status, phase_name, sponsor, sponsor_class, interventions,
               modality, enrollment, primary_completion_date, link
        FROM v_condition_trials
        WHERE mesh_id = %(mesh)s AND active AND phase_rank BETWEEN 2.5 AND 3
          AND study_type = 'INTERVENTIONAL' {mod}
        -- upcoming results first (soonest first), then dates that have passed (most recent first)
        ORDER BY (primary_completion_date < current_date) NULLS LAST,
                 CASE WHEN primary_completion_date >= current_date THEN primary_completion_date END,
                 primary_completion_date DESC
        LIMIT 10""", p)
    head["newest"] = db.query(f"""
        SELECT nct_id, title, acronym, phase_name, study_type, sponsor, first_posted, modality, link
        FROM v_condition_trials WHERE mesh_id = %(mesh)s {mod} {sc}
        ORDER BY first_posted DESC NULLS LAST LIMIT 6""", p)
    head["outcomes"] = db.query(f"""
        SELECT status_label(status) AS outcome, count(*) AS trials
        FROM v_condition_trials
        WHERE mesh_id = %(mesh)s AND status IN ('COMPLETED', 'TERMINATED', 'WITHDRAWN', 'SUSPENDED')
          AND coalesce(completion_date, last_update) >= current_date - 1095 {mod} {sc}
        GROUP BY status ORDER BY 2 DESC""", p)
    head["related"] = db.query("""
        SELECT c2.mesh_id, max(c2.term) AS term, count(*) AS shared
        FROM trial_conditions c1
        JOIN trial_conditions c2 ON c2.nct_id = c1.nct_id AND c2.mesh_id <> c1.mesh_id
        JOIN trials t ON t.nct_id = c1.nct_id
        WHERE c1.mesh_id = %(mesh)s AND is_active(t.status) AND in_scope(%(scope)s, t.study_type, t.phase_rank)
          AND NOT (c2.term = ANY(excluded_terms()))
        GROUP BY c2.mesh_id ORDER BY 3 DESC LIMIT 8""", p)
    head["events"] = db.query("""
        SELECT e.* FROM events e JOIN trial_conditions c USING (nct_id)
        WHERE c.mesh_id = %(mesh)s ORDER BY e.created_at DESC, e.id DESC LIMIT 8""", p)
    return head


# ------------------------------------------------------------------ trial lists
TRIAL_STATUS = {          # which trials to list: URL value -> SQL condition
    "recruiting": "t.status = 'RECRUITING'",
    "active": "is_active(t.status)",
    "results": "t.has_results",
    "all": "true",
}
TRIAL_PHASE = {
    "any": "true",
    "late": "t.phase_rank BETWEEN 2.5 AND 3",
    "mid": "t.phase_rank BETWEEN 1.5 AND 2",
    "early": "t.phase_rank <= 1",
    "approved": "t.phase_rank = 4",
}
PER_PAGE = 20
NCT = re.compile(r"^NCT\d{8}$")


def trial_list(mesh_id, q, status, phase, us_state, page):
    """One page of trials for a disease and/or a search word (drug, sponsor, title or NCT number),
    plus how many match in each US state, for the "near me" menu."""
    where = [TRIAL_STATUS.get(status, TRIAL_STATUS["active"]), TRIAL_PHASE.get(phase, "true")]
    p = {"mesh": mesh_id, "q": f"%{q}%" if q else None, "qid": (q or "").upper(), "state": us_state,
         "limit": PER_PAGE, "offset": (page - 1) * PER_PAGE}
    if mesh_id:
        where.append("EXISTS (SELECT 1 FROM trial_conditions c WHERE c.nct_id = t.nct_id AND c.mesh_id = %(mesh)s)")
    if q:
        where.append("""(t.nct_id = %(qid)s OR t.title ILIKE %(q)s OR t.acronym ILIKE %(q)s
                         OR t.sponsor ILIKE %(q)s OR array_to_string(t.interventions, ' | ') ILIKE %(q)s)""")
    base = " AND ".join(where)
    in_state = " AND %(state)s = ANY(t.us_states)" if us_state else ""
    rows = db.query(f"""
        SELECT t.nct_id, t.title, t.acronym, t.status, status_label(t.status) AS status_label,
               CASE WHEN t.study_type = 'INTERVENTIONAL' THEN phase_label(t.phase_rank)
                    WHEN t.study_type = 'EXPANDED_ACCESS' THEN 'Expanded access'
                    ELSE 'Observational' END AS phase_name,
               t.study_type, t.sponsor, t.sponsor_class, t.interventions, t.modality, t.enrollment,
               t.primary_completion_date, t.has_results, t.last_update, cardinality(t.us_states) AS n_states,
               count(*) OVER () AS total
        FROM trials t
        WHERE {base}{in_state}
        ORDER BY (t.status = 'RECRUITING') DESC, t.has_results DESC,
                 CASE WHEN t.phase_rank = 4 THEN 2.2 ELSE t.phase_rank END DESC NULLS LAST,
                 t.last_update DESC NULLS LAST, t.nct_id
        LIMIT %(limit)s OFFSET %(offset)s""", p)
    states = db.query(f"""
        SELECT s AS state, count(*) AS trials FROM trials t, unnest(t.us_states) s
        WHERE {base} GROUP BY s ORDER BY s""", p)
    total = rows[0]["total"] if rows else 0
    for r in rows:
        r.pop("total", None)
    return {"total": total, "page": page, "per_page": PER_PAGE, "trials": rows, "states": states,
            "filters": {"mesh": mesh_id, "q": q, "status": status, "phase": phase, "state": us_state}}


def _admin_ok():
    return bool(config.ADMIN_TOKEN) and session.get("admin") is True


def create_app():
    app = Flask(__name__)
    app.json = JSONProvider(app)
    app.secret_key = (config.ADMIN_TOKEN or "dev-only-not-secret") + "-session"

    @app.get("/")
    def index():
        return render_template("index.html", portfolio_url=config.PORTFOLIO_URL, source_url=config.SOURCE_URL)

    @app.get("/api/overview")
    def api_overview():
        return jsonify(overview())

    @app.get("/api/explorer")
    def api_explorer():
        return jsonify(explorer(request.args.get("metric", "active"), _modality_arg(),
                                request.args.get("category") or None, _scope_arg()))

    @app.get("/api/condition/<path:mesh_id>")
    def api_condition(mesh_id):
        data = condition(mesh_id, _modality_arg(), _scope_arg())
        if not data:
            abort(404)
        return jsonify(data)

    @app.get("/api/search")
    def api_search():
        q = (request.args.get("q") or "").strip()
        if len(q) < 2:
            return jsonify([])
        return jsonify(db.query("""
            SELECT s.mesh_id, s.term, s.active FROM condition_stats s
            WHERE s.scope = %s AND s.modality = 'All' AND s.active > 0 AND s.term ILIKE %s
            ORDER BY s.active DESC LIMIT 10""", (_scope_arg(), f"%{q}%")))

    @app.get("/api/trials")
    def api_trials():
        mesh = (request.args.get("mesh") or "").strip()[:20] or None
        q = (request.args.get("q") or "").strip()[:80] or None
        if not mesh and not (q and len(q) >= 2):
            abort(400)
        status = request.args.get("status", "active")
        phase = request.args.get("phase", "any")
        us_state = (request.args.get("state") or "").strip()[:40] or None
        try:
            page = max(1, min(500, int(request.args.get("page", 1))))
        except ValueError:
            page = 1
        return jsonify(trial_list(mesh, q, status if status in TRIAL_STATUS else "active",
                                  phase if phase in TRIAL_PHASE else "any", us_state, page))

    @app.get("/api/trial/<nct_id>")
    def api_trial(nct_id):
        nct_id = nct_id.upper()
        if not NCT.match(nct_id):
            abort(404)
        try:
            data = details.get(nct_id)
        except details.Busy:
            return jsonify({"error": "Lots of people are opening trials right now. Try again in a minute."}), 503
        except sources.ApiError:
            return jsonify({"error": "ClinicalTrials.gov didn't answer just now. Try again in a minute."}), 502
        if not data:
            abort(404)
        return jsonify(data)

    @app.get("/health")
    def health():
        return jsonify({"ok": True, "last_run": db.one(
            "SELECT status, finished_at FROM fetch_runs ORDER BY id DESC LIMIT 1")})

    # ------------------------------------------------------------------ admin
    @app.route("/admin", methods=["GET", "POST"])
    def admin():
        if request.method == "POST" and "token" in request.form:
            if config.ADMIN_TOKEN and hmac.compare_digest(request.form["token"], config.ADMIN_TOKEN):
                session["admin"] = True
            return redirect(url_for("admin"))
        if not _admin_ok():
            return render_template("admin_login.html", configured=bool(config.ADMIN_TOKEN))
        return render_template(
            "admin.html",
            pinned=db.query("""SELECT p.term, s.active FROM pinned_conditions p
                               LEFT JOIN condition_stats s ON s.term = p.term AND s.modality = 'All'
                                                              AND s.scope = 'all'
                               ORDER BY p.term"""),
            settings=db.query("SELECT * FROM settings ORDER BY key"),
            runs=db.query("SELECT * FROM fetch_runs ORDER BY id DESC LIMIT 15"),
        )

    def _require_admin():
        if not _admin_ok():
            abort(403)

    @app.post("/admin/pin")
    def admin_pin():
        _require_admin()
        term = (request.form.get("term") or "").strip()
        if term:
            db.execute("INSERT INTO pinned_conditions (term) VALUES (%s) ON CONFLICT DO NOTHING", (term,))
        return redirect(url_for("admin"))

    @app.post("/admin/unpin")
    def admin_unpin():
        _require_admin()
        db.execute("DELETE FROM pinned_conditions WHERE term = %s", (request.form.get("term"),))
        return redirect(url_for("admin"))

    @app.post("/admin/settings")
    def admin_settings():
        _require_admin()
        for key, value in request.form.items():
            if not key.startswith("setting:"):
                continue
            key, value = key[8:], value.strip()
            if key == "excluded_terms":
                try:
                    parsed = json.loads(value)
                    assert isinstance(parsed, list) and all(isinstance(x, str) for x in parsed)
                except Exception:
                    abort(400, "excluded_terms must be a JSON list of strings")
            db.execute("UPDATE settings SET value = %s WHERE key = %s", (value, key))
        return redirect(url_for("admin"))

    @app.post("/admin/logout")
    def admin_logout():
        session.clear()
        return redirect(url_for("index"))

    return app
