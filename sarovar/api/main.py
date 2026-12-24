"""
Sarovar API — FastAPI backend.
Serves the API and the static frontend.
"""

import csv
import io
import json
import mimetypes
from datetime import datetime
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

# Fix MIME types for ES6 modules on Windows
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/png", ".png")

from api.config import (
    TARGET_MB, SMALL_FILE_PCT, HEALTHY_AVG_PCT,
    AVG_FILE_WARN_MB, AVG_FILE_CRIT_MB, SMALL_RATIO_WARN, SMALL_RATIO_CRIT,
    FILES_PER_PART_WARN, FILES_PER_PART_CRIT, PARTITION_SKEW_WARN, PARTITION_SKEW_CRIT,
    SNAPSHOT_WARN_BATCH, SNAPSHOT_WARN_STREAM, SNAPSHOT_CRIT_BATCH, SNAPSHOT_CRIT_STREAM,
    MANIFEST_WARN, MANIFEST_CRIT, DELETE_RATIO_WARN, DELETE_RATIO_CRIT,
    METADATA_WARN_MB, METADATA_CRIT_MB, ORPHAN_PCT_WARN, ORPHAN_PCT_CRIT,
    FRESHNESS_WARN_RATIO, FRESHNESS_CRIT_RATIO, COMPACTION_TABLES, has_compaction,
)
from api.helpers import parse_rules_from_issues, SEVERITY_INFO, UNIFIED_STATUS_INFO
from api import data as db
from api import sso as sso_module
from api.sso import verify_sso_token, has_role


app = FastAPI(title="Sarovar API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static frontend (with no-cache for JS modules) ──
WEB_DIR = Path(__file__).parent.parent / "web"

class NoCacheStaticFiles(StaticFiles):
    """StaticFiles that sends no-cache headers for JS/CSS to prevent stale module caching."""
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        ct = response.headers.get("content-type", "")
        if "javascript" in ct or "css" in ct or "html" in ct:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response

app.mount("/static", NoCacheStaticFiles(directory=str(WEB_DIR / "static")), name="static")


# ===========================================================================
# API ENDPOINTS
# ===========================================================================

@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    # No-cache for HTML and JS modules (prevent stale module caching)
    if "text/html" in response.headers.get("content-type", "") or \
       "javascript" in response.headers.get("content-type", ""):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


# ── Auth helper (SSO-based) ──
def _get_user(request: Request):
    """Extract user from SSO id_token in Authorization header. Returns dict or None."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    user, _err = verify_sso_token(auth[7:])
    return user


async def _parse_body(request: Request):
    """Parse JSON body from request, handling edge cases where body comes as string."""
    body = await request.json()
    if isinstance(body, str):
        body = json.loads(body)
    return body


def _require_role(request: Request, min_role: str):
    """Check if the request has a valid SSO token with sufficient role.
    Returns (user_dict, error_response).
    If the user is authorized, error_response is None.
    """
    user = _get_user(request)
    if not user:
        return None, JSONResponse(
            {"ok": False, "error": "Authentication required"},
            status_code=401,
        )
    if not has_role(user.get("role"), min_role):
        return None, JSONResponse(
            {"ok": False, "error": f"{min_role} role required"},
            status_code=403,
        )
    return user, None


@app.on_event("startup")
async def startup_event():
    """Log SSO mode on startup."""
    config = sso_module.get_sso_config()
    if config["dev_mode"]:
        print("[SSO] Running in DEV MODE — SSO bypassed, all users = admin")
    else:
        print(f"[SSO] SSO enabled — authority: {config['authority']}, client_id: {config['client_id']}")
        print(f"[SSO] RBAC: Iceberg users table ({ICEBERG_USERS_TABLE}) — users not in table will be denied")


@app.get("/api/health")
def health():
    return {"status": "ok", "time": datetime.now().isoformat()}


# ===========================================================================
# SSO ENDPOINTS
# ===========================================================================

@app.get("/api/sso/config")
def get_sso_config():
    """Return SSO config for the frontend (NO secrets)."""
    return sso_module.get_sso_config()


@app.post("/api/auth/callback")
async def sso_callback(request: Request):
    """Exchange authorization code for tokens (server-side).
    Body: {code, state}
    Returns: {ok, id_token, user}

    NOTE: This requires the backend to reach WSO2. If the backend can't reach
    WSO2, the frontend should use /api/auth/verify instead (frontend does the
    token exchange directly with WSO2, then sends the id_token here).
    """
    body = await _parse_body(request)
    code = body.get("code", "")
    if not code:
        return JSONResponse(
            {"ok": False, "error": "Authorization code is required"},
            status_code=400,
        )
    result, error = sso_module.handle_callback(code)
    if result:
        return result
    return JSONResponse({"ok": False, "error": error}, status_code=401)


@app.post("/api/auth/verify")
async def sso_verify(request: Request):
    """Verify an SSO id_token and return user info.
    Body: {id_token}
    Returns: {ok, user} or {ok: false, error: "access_denied", message: ...}

    This is used when the frontend does the token exchange directly with WSO2
    (SPA OIDC flow). The frontend sends the id_token here for validation +
    role mapping.
    """
    body = await _parse_body(request)
    id_token = body.get("id_token", "")
    if not id_token:
        return JSONResponse(
            {"ok": False, "error": "id_token is required"},
            status_code=400,
        )
    user, error = sso_module.verify_sso_token(id_token)
    if user:
        return {"ok": True, "id_token": id_token, "user": user}
    if error == "access_denied":
        return JSONResponse({
            "ok": False,
            "error": "access_denied",
            "message": "Your account is not authorized to use Sarovar. Please contact the administrator.",
        }, status_code=403)
    return JSONResponse({"ok": False, "error": error}, status_code=401)


@app.post("/api/auth/dev-login")
async def dev_login(request: Request):
    """Dev mode login — returns dummy token + admin user. Only when dev_mode=true."""
    if not sso_module.SSO_DEV_MODE:
        return JSONResponse(
            {"ok": False, "error": "Dev mode is not enabled"},
            status_code=403,
        )
    result, error = sso_module.dev_login()
    if result:
        return result
    return JSONResponse({"ok": False, "error": error}, status_code=400)


@app.get("/api/auth/me")
def get_current_user(request: Request):
    """Get current user from SSO token. Returns user info or 401."""
    user = _get_user(request)
    if not user:
        return JSONResponse({"ok": False, "error": "Not authenticated"}, status_code=401)
    return {
        "ok": True,
        "user": {
            "username": user.get("username"),
            "role": user.get("role"),
            "display_name": user.get("display_name"),
            "email": user.get("email"),
        },
    }


@app.get("/api/config")
def get_config():
    """Return thresholds and config for the frontend."""
    return {
        "thresholds": {
            "target_mb": TARGET_MB,
            "small_file_pct": SMALL_FILE_PCT,
            "healthy_avg_pct": HEALTHY_AVG_PCT,
            "avg_file_warn_mb": AVG_FILE_WARN_MB,
            "avg_file_crit_mb": AVG_FILE_CRIT_MB,
            "small_ratio_warn": SMALL_RATIO_WARN,
            "small_ratio_crit": SMALL_RATIO_CRIT,
            "files_per_part_warn": FILES_PER_PART_WARN,
            "files_per_part_crit": FILES_PER_PART_CRIT,
            "partition_skew_warn": PARTITION_SKEW_WARN,
            "partition_skew_crit": PARTITION_SKEW_CRIT,
            "snapshot_warn_batch": SNAPSHOT_WARN_BATCH,
            "snapshot_warn_stream": SNAPSHOT_WARN_STREAM,
            "snapshot_crit_batch": SNAPSHOT_CRIT_BATCH,
            "snapshot_crit_stream": SNAPSHOT_CRIT_STREAM,
            "manifest_warn": MANIFEST_WARN,
            "manifest_crit": MANIFEST_CRIT,
            "delete_ratio_warn": DELETE_RATIO_WARN,
            "delete_ratio_crit": DELETE_RATIO_CRIT,
            "metadata_warn_mb": METADATA_WARN_MB,
            "metadata_crit_mb": METADATA_CRIT_MB,
            "orphan_pct_warn": ORPHAN_PCT_WARN,
            "orphan_pct_crit": ORPHAN_PCT_CRIT,
            "freshness_warn_ratio": FRESHNESS_WARN_RATIO,
            "freshness_crit_ratio": FRESHNESS_CRIT_RATIO,
        },
        "severity_info": {
            k: {"score": v[0], "color": v[1], "description": v[2]}
            for k, v in SEVERITY_INFO.items()
        },
        "status_info": {
            k: {"score": v[0], "color": v[1], "description": v[2]}
            for k, v in UNIFIED_STATUS_INFO.items()
        },
        "compaction_count": len(COMPACTION_TABLES),
    }


@app.get("/api/tables/latest")
def get_latest():
    """Load latest day's snapshot."""
    records, run_time = db.load_latest()
    if records is None:
        return {"tables": [], "run_time": "", "error": run_time or "Trino unavailable"}
    # Add compaction_status to each record based on the COMPACTION_TABLES set
    for r in records:
        r["compaction_status"] = "Yes" if has_compaction(r.get("full_table_name", "")) else "No"
    return {"tables": records, "run_time": run_time, "count": len(records)}

@app.get("/api/tables/history")
def get_history(table: str = Query(...)):
    """7-day history for a table."""
    rows = db.load_7day_history(table)
    return {"history": rows}


@app.get("/api/tables/schema")
def get_schema(table: str = Query(...)):
    """Schema (SHOW COLUMNS + SHOW CREATE TABLE)."""
    return db.load_table_info(table)


@app.get("/api/tables/detail")
def get_detail(table: str = Query(...)):
    """Single table detail — row from latest + history + schema."""
    records, run_time = db.load_latest()

    if records is None:
        return {"error": "Could not load table data. Trino may be unavailable."}

    row = None
    for r in records:
        if r.get("full_table_name") == table:
            row = r
            break
    if not row:
        return {"error": f"Table '{table}' not found in latest snapshot."}

    # Add compaction_status
    row["compaction_status"] = "Yes" if has_compaction(table) else "No"

    history = db.load_7day_history(table)
    schema = db.load_table_info(table)

    # Parse rules
    issues_list = row.get("issues_list") or ["No issues recorded"]
    h_rules, u_rules = parse_rules_from_issues(issues_list)

    # Parse last 10 partitions
    last_10 = db.parse_last_10_partitions(row.get("last_10_partitions"))

    return {
        "row": row,
        "history": history,
        "schema": schema,
        "h_rules": h_rules,
        "u_rules": u_rules,
        "last_10_partitions": last_10,
        "run_time": run_time,
    }

@app.get("/api/query-metrics")
def get_query_metrics(table: str = Query(...), days: int = Query(7)):
    """Query metrics for a table."""
    return db.load_query_metrics(table, days)


@app.get("/api/user-metrics")
def get_user_metrics(table: str = Query(...), days: int = Query(7)):
    """User metrics for a table."""
    return db.load_user_metrics(table, days)


@app.post("/api/glm/analysis")
async def glm_analysis(request: Request):
    """GLM analysis for table health. Returns markdown text."""
    body = await _parse_body(request)
    prompt = body.get("prompt", "")
    ok, text = db.get_glm_analysis(prompt)
    if ok:
        return {"ok": True, "text": text}
    return {"ok": False, "error": text}


@app.post("/api/glm/query-analysis")
async def glm_query_analysis(request: Request):
    """GLM analysis for query metrics."""
    body = await _parse_body(request)
    prompt = body.get("prompt", "")
    ok, text = db.get_glm_metrics_analysis(prompt)
    if ok:
        return {"ok": True, "text": text}
    return {"ok": False, "error": text}


@app.post("/api/glm/user-analysis")
async def glm_user_analysis(request: Request):
    """GLM analysis for user metrics."""
    body = await _parse_body(request)
    prompt = body.get("prompt", "")
    ok, text = db.get_glm_metrics_analysis(prompt)
    if ok:
        return {"ok": True, "text": text}
    return {"ok": False, "error": text}


@app.post("/api/glm/detail-analysis")
async def glm_detail_analysis(request: Request):
    """Build the prompt server-side and run GLM analysis for table detail.
    Frontend sends the table name; server builds the prompt from the row data."""
    body = await _parse_body(request)
    table = body.get("table", "")

    records, _ = db.load_latest()
    if records is None:
        return {"ok": False, "error": "No data available."}

    row = None
    for r in records:
        if r.get("full_table_name") == table:
            row = r
            break
    if not row:
        return {"ok": False, "error": f"Table '{table}' not found."}

    issues_list = row.get("issues_list") or ["No issues recorded"]
    h_rules, u_rules = parse_rules_from_issues(issues_list)
    history = db.load_7day_history(table)
    hist_rows = [(h["date"], h["health"]) for h in history]

    prompt = db.build_analysis_prompt(row, issues_list, h_rules, u_rules, hist_rows=hist_rows)
    ok, text = db.get_glm_analysis(prompt)
    if ok:
        return {"ok": True, "text": text, "prompt": prompt}
    return {"ok": False, "error": text}


@app.post("/api/glm/query-metrics-analysis")
async def glm_query_metrics_analysis(request: Request):
    """Build prompt and run GLM analysis for query metrics."""
    body = await _parse_body(request)
    table = body.get("table", "")
    days = body.get("days", 7)

    result = db.load_query_metrics(table, days)
    if "error" in result:
        return {"ok": False, "error": result["error"]}

    prompt = db.build_query_metrics_prompt(result, table, days)
    ok, text = db.get_glm_metrics_analysis(prompt)
    if ok:
        return {"ok": True, "text": text}
    return {"ok": False, "error": text}


@app.post("/api/glm/user-metrics-analysis")
async def glm_user_metrics_analysis(request: Request):
    """Build prompt and run GLM analysis for user metrics."""
    body = await _parse_body(request)
    table = body.get("table", "")
    days = body.get("days", 7)

    result = db.load_user_metrics(table, days)
    if "error" in result:
        return {"ok": False, "error": result["error"]}

    prompt = db.build_user_metrics_prompt(result, table, days)
    ok, text = db.get_glm_metrics_analysis(prompt)
    if ok:
        return {"ok": True, "text": text}
    return {"ok": False, "error": text}


@app.get("/api/download/csv")
def download_csv():
    """Download full metrics table as CSV."""
    records, run_time = db.load_latest()
    if records is None:
        return JSONResponse({"error": run_time}, status_code=500)

    if not records:
        return Response(content="", media_type="text/csv")

    # Get all column names from first record
    cols = list(records[0].keys())
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for r in records:
        writer.writerow(r)

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=sarovar_health_metrics_{datetime.now().strftime('%Y%m%d')}.csv"}
    )


@app.post("/api/cache/clear")
def clear_cache():
    """Clear all caches."""
    db.clear_cache()
    return {"ok": True}


# ===========================================================================
# SETTINGS ENDPOINTS (read + write config from Trino)
# ===========================================================================

from api import settings as cfg_settings
from api.connections import ICEBERG_USERS_TABLE


@app.get("/api/settings/thresholds")
def get_thresholds():
    """Get all thresholds."""
    return {"thresholds": list(cfg_settings.load_thresholds().values())}


@app.post("/api/settings/thresholds/{name}")
async def update_threshold(name: str, request: Request):
    """Update a threshold. Body: {value, warn, crit}. Requires editor role."""
    user, err = _require_role(request, "editor")
    if err:
        return err
    body = await _parse_body(request)
    value = body.get("value")
    warn = body.get("warn")
    crit = body.get("crit")
    username = user.get("username", "system")
    success, error = cfg_settings.update_threshold(name, value, warn, crit, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


@app.get("/api/settings/rules")
def get_rules():
    """Get all rules."""
    return {"rules": cfg_settings.load_rules()}


@app.post("/api/settings/rules/{rule_id}")
async def update_rule(rule_id: str, request: Request):
    """Update a rule. Body: {param1_value, param2_value, is_active}. Requires editor role."""
    user, err = _require_role(request, "editor")
    if err:
        return err
    body = await _parse_body(request)
    param1_value = body.get("param1_value")
    param2_value = body.get("param2_value")
    is_active = body.get("is_active", True)
    username = user.get("username", "system")
    success, error = cfg_settings.update_rule(rule_id, param1_value, param2_value, is_active, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


@app.get("/api/settings/compaction")
def get_compaction():
    """Get all compaction tables."""
    return {"tables": cfg_settings.load_compaction_tables()}


@app.post("/api/settings/compaction/add")
async def add_compaction(request: Request):
    """Add a compaction table. Body: {full_table_name}. Requires editor role."""
    user, err = _require_role(request, "editor")
    if err:
        return err
    body = await _parse_body(request)
    full_table_name = body.get("full_table_name", "")
    username = user.get("username", "system")
    if not full_table_name:
        return JSONResponse({"ok": False, "error": "full_table_name required"}, status_code=400)
    success, error = cfg_settings.add_compaction_table(full_table_name, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


@app.post("/api/settings/compaction/remove")
async def remove_compaction(request: Request):
    """Remove (deactivate) a compaction table. Body: {full_table_name}. Requires editor role."""
    user, err = _require_role(request, "editor")
    if err:
        return err
    body = await _parse_body(request)
    full_table_name = body.get("full_table_name", "")
    username = user.get("username", "system")
    if not full_table_name:
        return JSONResponse({"ok": False, "error": "full_table_name required"}, status_code=400)
    success, error = cfg_settings.remove_compaction_table(full_table_name, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


@app.get("/api/settings/audit")
def get_audit_log():
    """Get recent audit log entries."""
    return {"entries": cfg_settings.load_audit_log(50)}


# ===========================================================================
# USER MANAGEMENT ENDPOINTS (admin only)
# ===========================================================================

@app.get("/api/users")
def get_users(request: Request):
    """List all users. Requires admin role."""
    user, err = _require_role(request, "admin")
    if err:
        return err
    return {"users": cfg_settings.load_users()}


@app.post("/api/users")
async def add_user(request: Request):
    """Add a user. Body: {adid, display_name, role}. Requires admin role."""
    user, err = _require_role(request, "admin")
    if err:
        return err
    body = await _parse_body(request)
    adid = body.get("adid", "").strip()
    display_name = body.get("display_name", "").strip()
    role = body.get("role", "viewer").strip()
    username = user.get("username", "system")

    if not adid:
        return JSONResponse({"ok": False, "error": "adid is required"}, status_code=400)
    if role not in ("admin", "editor", "viewer"):
        return JSONResponse({"ok": False, "error": "role must be admin, editor, or viewer"}, status_code=400)

    success, error = cfg_settings.add_user(adid, display_name, role, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


@app.post("/api/users/{adid}/update")
async def update_user(adid: str, request: Request):
    """Update a user's role / active status. Body: {role, is_active}. Requires admin role."""
    user, err = _require_role(request, "admin")
    if err:
        return err
    body = await _parse_body(request)
    role = body.get("role", "viewer").strip()
    is_active = body.get("is_active", True)
    username = user.get("username", "system")

    if role not in ("admin", "editor", "viewer"):
        return JSONResponse({"ok": False, "error": "role must be admin, editor, or viewer"}, status_code=400)

    success, error = cfg_settings.update_user_role(adid, role, is_active, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


@app.post("/api/users/{adid}/delete")
async def delete_user(adid: str, request: Request):
    """Remove a user. Requires admin role."""
    user, err = _require_role(request, "admin")
    if err:
        return err
    username = user.get("username", "system")

    success, error = cfg_settings.remove_user(adid, username)
    if success:
        return {"ok": True}
    return JSONResponse({"ok": False, "error": error}, status_code=500)


# ===========================================================================
# SERVE FRONTEND (SPA — all routes return index.html)
# ===========================================================================

@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB_DIR / "index.html").read_text(encoding="utf-8")

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page():
    """Serve dashboard page (data loaded via API)."""
    return (WEB_DIR / "index.html").read_text(encoding="utf-8")

@app.get("/tables", response_class=HTMLResponse)
def tables_page():
    """Serve tables page."""
    return (WEB_DIR / "index.html").read_text(encoding="utf-8")

@app.get("/{path:path}", response_class=HTMLResponse)
def spa_fallback(path: str):
    # Don't intercept API or static routes
    if path.startswith("api/") or path.startswith("static/"):
        return JSONResponse({"error": "Not found"}, status_code=404)
    html_path = WEB_DIR / "index.html"
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    return HTMLResponse("<h1>Frontend not built</h1>", status_code=404)
