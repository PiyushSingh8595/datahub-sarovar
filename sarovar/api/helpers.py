"""
Helper functions: health rules, severity, formatters.
No Streamlit dependencies.
"""

import re
import html as html_module
from datetime import date, datetime, timedelta

from api.config import (
    TRINO_HOST, TRINO_PORT, TRINO_USER, HEALTH_TABLE,
    SNAPSHOT_WARN_BATCH, SNAPSHOT_WARN_STREAM,
    SNAPSHOT_CRIT_BATCH, SNAPSHOT_CRIT_STREAM,
    MANIFEST_WARN, MANIFEST_CRIT,
    DELETE_RATIO_WARN, DELETE_RATIO_CRIT,
    METADATA_WARN_MB, METADATA_CRIT_MB,
)


# ── Unified Status (replaces separate health + severity badges) ──

UNIFIED_STATUS_INFO = {
    "CRITICAL":   (1, "#991b1b", "Unhealthy today or extreme counts. Act now."),
    "WARNING":    (2, "#eab308", "One unhealthy signal or moderate issues. Monitor."),
    "RECOVERING": (3, "#3b82f6", "Healthy today but had issues this week. Watching."),
    "HEALTHY":    (4, "#22c55e", "Healthy today, no elevated counts."),
    "STABLE":     (5, "#15803d", "Healthy all 7 days. No concerns."),
}

STATUS_ORDER_UI = {
    "CRITICAL": 0, "WARNING": 1, "RECOVERING": 2, "HEALTHY": 3, "STABLE": 4,
    "SKIPPED": 5, "ERROR": 6, "UNKNOWN": 7,
}


# ── Legacy severity (kept for backward compat, not shown as primary badge) ──

SEVERITY_INFO = {
    "CRITICAL": (1, "#991b1b", "Today is unhealthy, or extreme snapshot/manifest counts. Immediate action needed."),
    "HIGH":     (2, "#d97706", "Excessive manifests, snapshots, old snapshots, or health is flapping."),
    "WARNING":  (3, "#eab308", "One unhealthy signal detected, or moderate issues."),
    "LOW":      (4, "#3b82f6", "Healthy but has minor issues (old snapshots, a few small files)."),
    "HEALTHY":  (5, "#22c55e", "Healthy today, but had issues earlier this week."),
    "STABLE":   (6, "#15803d", "Healthy for all 7 days. No concerns."),
}

SEVERITY_ORDER_UI = {
    "CRITICAL": 0, "HIGH": 1, "WARNING": 2, "LOW": 3, "HEALTHY": 4, "STABLE": 5,
}


def _safe_int(v):
    if v is None:
        return 0
    try:
        return int(v)
    except (ValueError, TypeError):
        return 0


def _safe_float(v):
    if v is None:
        return 0.0
    try:
        return float(v)
    except (ValueError, TypeError):
        return 0.0


def compute_unified_status(row, history_list):
    """
    Merge health verdict + extreme counts + 7-day history
    into a single unified status.

    Priority (first match wins):
      1. CRITICAL   — unhealthy today OR any extreme count
      2. WARNING    — WARNING health today OR any moderate count
      3. RECOVERING — healthy today but had UNHEALTHY/WARNING earlier this week
      4. STABLE     — healthy all 7 days, no issues
      5. HEALTHY    — healthy today, no elevated counts

    row: dict with health, snapshot_count, manifest_count, delete_ratio,
         metadata_log_size_mb, full_table_name
    history_list: list of health strings, newest first (including today)
    """
    today_health = str(row.get("health", "UNKNOWN") or "UNKNOWN")
    full_name = str(row.get("full_table_name", "") or "")
    is_streaming = full_name.startswith("flink_stream.")

    # Skip/Error tables keep their status
    if today_health in ("SKIPPED", "ERROR", "UNKNOWN"):
        return today_health

    snap_count = _safe_int(row.get("snapshot_count"))
    manifest_count = _safe_int(row.get("manifest_count"))
    del_ratio = _safe_float(row.get("delete_ratio"))
    meta_size = _safe_float(row.get("metadata_log_size_mb"))

    snap_crit = SNAPSHOT_CRIT_STREAM if is_streaming else SNAPSHOT_CRIT_BATCH
    snap_warn = SNAPSHOT_WARN_STREAM if is_streaming else SNAPSHOT_WARN_BATCH

    # 1. Unhealthy today → CRITICAL
    if today_health == "UNHEALTHY":
        return "CRITICAL"

    # 2. Extreme counts → CRITICAL (even if healthy today)
    if snap_count >= snap_crit:
        return "CRITICAL"
    if manifest_count >= MANIFEST_CRIT:
        return "CRITICAL"
    if del_ratio >= DELETE_RATIO_CRIT:
        return "CRITICAL"
    if meta_size >= METADATA_CRIT_MB:
        return "CRITICAL"

    # 3. WARNING health today (one U-rule fired) → WARNING
    if today_health == "WARNING":
        return "WARNING"

    # 4. Moderate counts → WARNING
    if snap_count >= snap_warn:
        return "WARNING"
    if manifest_count >= MANIFEST_WARN:
        return "WARNING"
    if del_ratio >= DELETE_RATIO_WARN:
        return "WARNING"
    if meta_size >= METADATA_WARN_MB:
        return "WARNING"

    # 5. Was unhealthy/warning this week → RECOVERING
    # history_list[0] is today, [1:] is previous days
    past_issues = [h for h in (history_list[1:] if len(history_list) > 1 else [])
                   if str(h) in ("UNHEALTHY", "WARNING")]
    if past_issues:
        return "RECOVERING"

    # 6. Healthy all 7 days → STABLE
    if len(history_list) >= 7 and all(str(h) == "HEALTHY" for h in history_list):
        return "STABLE"

    # 7. Default → HEALTHY
    return "HEALTHY"

HEALTH_DOT_CLASS = {
    "UNHEALTHY": "badge-unhealthy",
    "WARNING":   "badge-warning",
    "HEALTHY":   "badge-healthy",
    "SKIPPED":   "badge-skipped",
    "ERROR":     "badge-skipped",
    "UNKNOWN":   "badge-skipped",
}


# ── Rule parsing ──

def parse_rules_from_issues(issues_list):
    h_rules = []
    u_rules = []
    for issue in issues_list:
        il = issue.lower()
        if "h1:" in il or "≤3 files" in il:
            h_rules.append(("H1", "≤ 3 files in partition",
                            "Binpack compaction needs ≥ 2 small files to merge."))
        if "h2:" in il or "total<" in il or "<512mb" in il:
            h_rules.append(("H2", "Total partition < target size",
                            "Can't create a 512 MB file from less than 512 MB of data."))
        if "h3:" in il or "<2 small" in il:
            h_rules.append(("H3", "Less than 2 small files",
                            "A single small file has nothing to merge with."))
        if "h4:" in il or "avg≥" in il or "avg≥384" in il:
            h_rules.append(("H4", "Avg file size ≥ 384 MB",
                            "Already at 75% of target. Partition is compact."))
        if "u1:" in il or ">75% small" in il:
            u_rules.append(("U1", "> 75% files are small (< 256 MB)",
                            "Most files are fragmented. Compaction needed."))
        if "u2:" in il or "avg<256" in il:
            u_rules.append(("U2", "Avg file size < 256 MB",
                            "Files are too small overall. Compaction needed."))
    return h_rules, u_rules


# ── Partition formatter ──

def _months_to_date(months):
    year = 1970 + (months // 12)
    month = (months % 12) + 1
    return f"{year:04d}-{month:02d}"

def _days_to_date(days):
    return str(date(1970, 1, 1) + timedelta(days=days))

def _years_to_date(years):
    return str(1970 + years)

def _hours_to_date(hours):
    dt = datetime(1970, 1, 1) + timedelta(hours=hours)
    return dt.strftime("%Y-%m-%d %H:00")

def _convert_partition_value(val, issues=""):
    val = val.strip()
    if not val or val.lower() == "null":
        return "null"
    if re.match(r"\d{4}-\d{2}-\d{2}$", val):
        return val
    if re.match(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", val):
        return val
    if val.startswith("+"):
        return f"{val} (corrupt)"
    try:
        num = int(val)
    except ValueError:
        return val
    issues_lower = issues.lower() if issues else ""
    if "months(" in issues_lower:
        return _months_to_date(num)
    if "days(" in issues_lower:
        return _days_to_date(num)
    if "years(" in issues_lower:
        return _years_to_date(num)
    if "hours(" in issues_lower:
        return _hours_to_date(num)
    if 590 <= num <= 740:
        return _months_to_date(num)
    if 18000 <= num <= 22500:
        return _days_to_date(num)
    if 48 <= num <= 62:
        return _years_to_date(num)
    if 435000 <= num <= 540000:
        return _hours_to_date(num)
    return val

def format_partition(part_str, issues=""):
    if not part_str or str(part_str).strip().lower() in ("", "nan", "none"):
        return ""
    part_str = str(part_str).strip()
    if part_str.startswith("{") and part_str.endswith("}"):
        inner = part_str[1:-1].strip()
    else:
        inner = part_str
    if "," in inner:
        parts = [p.strip() for p in inner.split(",")]
        converted = [_convert_partition_value(p, issues) for p in parts]
        return "{" + ", ".join(converted) + "}"
    converted = _convert_partition_value(inner, issues)
    return f"{{{converted}}}"


# ── Error message helpers ──

def trino_connection_error(error_str):
    err = str(error_str).lower()
    if "connection refused" in err or ("connect" in err and "fail" in err):
        return f"Trino server is not reachable. Target: {TRINO_HOST}:{TRINO_PORT} (user: {TRINO_USER})"
    if "timeout" in err or "timed out" in err:
        return "The request to Trino timed out. The server may be under heavy load."
    if "authentication" in err or "access denied" in err or "permission" in err:
        return f"Trino rejected the connection for user '{TRINO_USER}'."
    if "not found" in err or "does not exist" in err:
        return f"The health metrics table '{HEALTH_TABLE}' does not exist yet."
    return f"Could not fetch data from Trino. {str(error_str)}"

def schema_error_message(error_str, table_name):
    err = str(error_str).lower()
    if "not found" in err or "does not exist" in err or "table_or_view" in err:
        return f"Table '{table_name}' could not be found in Trino."
    if "permission" in err or "access denied" in err or "unauthorized" in err:
        return f"Permission denied when reading schema for '{table_name}'."
    if "timeout" in err or "timed out" in err:
        return f"Reading the schema for '{table_name}' timed out."
    return f"Could not read the schema for '{table_name}'. {str(error_str)}"
