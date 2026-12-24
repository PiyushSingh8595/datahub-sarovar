"""
Data access layer for the Sarovar API.
No Streamlit dependencies. Uses a simple TTL cache.
"""

import json
import re
import time
import urllib.request
import urllib.error
import pandas as pd
from collections import OrderedDict
from trino.dbapi import connect
import clickhouse_connect

from api.connections import (
    TRINO, TRINO_HEALTH_TABLE,
    CLICKHOUSE_READ, CLICKHOUSE_HEALTH_TABLE,
    CH_QUERY_DETAIL_HIST, CH_QUERY_DETAIL_MEM,
    GLM_BASE_URL, GLM_MODEL,
)
from api.helpers import parse_rules_from_issues, format_partition, SEVERITY_INFO, compute_unified_status


# ===========================================================================
# SIMPLE TTL CACHE
# ===========================================================================

class TTLCache:
    """A simple thread-safe TTL cache."""
    def __init__(self):
        self._store = OrderedDict()
        self._lock = __import__("threading").Lock()

    def get(self, key, ttl):
        with self._lock:
            if key in self._store:
                val, ts = self._store[key]
                if time.time() - ts < ttl:
                    return val
                del self._store[key]
        return None

    def set(self, key, val):
        with self._lock:
            self._store[key] = (val, time.time())

    def clear(self):
        with self._lock:
            self._store.clear()

_cache = TTLCache()

def cached(ttl, key_fn=None):
    """Decorator: cache function result for `ttl` seconds."""
    def decorator(func):
        def wrapper(*args, **kwargs):
            key = key_fn(*args, **kwargs) if key_fn else f"{func.__name__}:{args}:{kwargs}"
            val = _cache.get(key, ttl)
            if val is not None:
                return val
            result = func(*args, **kwargs)
            _cache.set(key, result)
            return result
        wrapper.__name__ = func.__name__
        return wrapper
    return decorator

def clear_cache():
    _cache.clear()


# ===========================================================================
# INPUT VALIDATION — table identifiers
# ===========================================================================

_TABLE_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")


def _valid_table_name(name):
    """Validate a table identifier (catalog.schema.table).
    Allows only word characters, dots and dashes — blocks every SQL
    metacharacter (quotes, spaces, semicolons, parentheses, ...)."""
    return (
        isinstance(name, str)
        and 0 < len(name) <= 256
        and bool(_TABLE_NAME_RE.match(name))
    )


# ===========================================================================
# TRINO CONNECTIONS
# ===========================================================================

def get_trino_conn():
    return connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])

def get_trino_metrics_conn():
    return connect(host=TRINO["host"], port=TRINO["port"], user=TRINO["user"])

def get_clickhouse_client():
    """Get a ClickHouse client for reading (proxy)."""
    return clickhouse_connect.get_client(
        host=CLICKHOUSE_READ["host"],
        port=CLICKHOUSE_READ["port"],
        username=CLICKHOUSE_READ["username"] or None,
        password=CLICKHOUSE_READ["password"] or None,
    )


# ===========================================================================
# DATAFRAME → JSON HELPER
# ===========================================================================

def df_to_records(df):
    """Convert a DataFrame to a list of dicts (JSON-serializable)."""
    if df is None or df.empty:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso"))

def safe_val(v):
    """Make a value JSON-safe (handle NaN, Timestamps, etc.)."""
    if v is None:
        return None
    if isinstance(v, float) and v != v:  # NaN
        return None
    if isinstance(v, pd.Timestamp):
        return v.isoformat()
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


# ===========================================================================
# HEALTH METRICS
# ===========================================================================

def _ch_query(sql):
    """Run a ClickHouse query. Returns (rows, cols, error)."""
    try:
        client = get_clickhouse_client()
        result = client.query(sql)
        return result.result_rows, result.column_names, None
    except Exception as e:
        return None, None, str(e)


@cached(ttl=300)
def load_latest():
    """Load latest day's snapshot from ClickHouse. Returns (records, run_time) or (None, error)."""
    rows, cols, err = _ch_query(f"""
        SELECT *
        FROM {CLICKHOUSE_HEALTH_TABLE} FINAL
        WHERE check_date = (
            SELECT max(check_date) FROM {CLICKHOUSE_HEALTH_TABLE}
        )
        ORDER BY full_table_name
    """)
    if err:
        return None, f"error: {err}"
    if not rows:
        return None, "waiting"

    try:
        df = pd.DataFrame(rows, columns=cols)
        run_time = str(df["checked_at"].max()) if "checked_at" in df.columns else ""

        df["issues_list"] = df["issues"].fillna("").apply(
            lambda x: [i.strip() for i in x.split(" | ")] if x else ["No issues recorded"]
        )

        # ── Batch-load 7-day history for all tables (single query) ──
        history_map = _load_7day_history_batch()

        # ── Compute unified status for each record ──
        records = df_to_records(df)
        for r in records:
            full_name = r.get("full_table_name", "")
            hist = history_map.get(full_name, [])
            # If status already set by DAG, keep it; otherwise compute
            if not r.get("status"):
                r["status"] = compute_unified_status(r, hist)

        return records, run_time
    except Exception as e:
        return None, f"error: {e}"


def _load_7day_history_batch():
    """Load 7-day history for ALL tables from ClickHouse. Returns dict {full_table_name: [health, ...]}."""
    try:
        client = get_clickhouse_client()
        result = client.query(f"""
            SELECT full_table_name, check_date, health
            FROM {CLICKHOUSE_HEALTH_TABLE} FINAL
            WHERE check_date >= today() - INTERVAL 7 DAY
            ORDER BY full_table_name, check_date DESC
        """)
        rows = result.result_rows

        history_map = {}
        for r in rows:
            full_name = r[0]
            health = r[2]
            if full_name not in history_map:
                history_map[full_name] = []
            history_map[full_name].append(health)
        return history_map
    except Exception:
        return {}


@cached(ttl=300, key_fn=lambda t: f"history:{t}")
def load_7day_history(full_table_name):
    """Fetch last 7 days of (check_date, health) for a table from ClickHouse."""
    if not _valid_table_name(full_table_name):
        return []
    try:
        client = get_clickhouse_client()
        safe_name = full_table_name.replace("'", "''")
        result = client.query(f"""
            SELECT check_date, health
            FROM {CLICKHOUSE_HEALTH_TABLE} FINAL
            WHERE full_table_name = '{safe_name}'
            ORDER BY check_date DESC
            LIMIT 7
        """)
        rows = result.result_rows
        return [{"date": str(r[0]), "health": r[1]} for r in rows]
    except Exception:
        return []


@cached(ttl=300, key_fn=lambda t: f"schema:{t}")
def load_table_info(full_table_name):
    """Run SHOW COLUMNS FROM and SHOW CREATE TABLE via Trino."""
    if not _valid_table_name(full_table_name):
        return {
            "columns": [],
            "col_names": [],
            "ddl": "",
            "error": f"Invalid table name: {full_table_name!r}",
        }
    columns = []
    col_names = []
    ddl = ""
    error = None

    try:
        conn = get_trino_conn()
        cur = conn.cursor()

        try:
            cur.execute(f"SHOW COLUMNS FROM {full_table_name}")
            columns = cur.fetchall()
            col_names = (
                [d[0] for d in cur.description]
                if cur.description
                else ["Column", "Type", "Extra", "Comment"]
            )
        except Exception as e:
            error = str(e)

        try:
            cur.execute(f"SHOW CREATE TABLE {full_table_name}")
            ddl_rows = cur.fetchall()
            if ddl_rows:
                ddl = str(ddl_rows[0][0])
        except Exception as e:
            msg = str(e)
            error = f"{error} | {msg}" if error else msg

        conn.close()
    except Exception as e:
        error = str(e)

    # Convert column tuples to lists for JSON
    col_records = []
    for row in columns:
        col_records.append([safe_val(v) for v in row])

    return {
        "columns": col_records,
        "col_names": col_names,
        "ddl": ddl,
        "error": error,
    }


def parse_last_10_partitions(json_str):
    if not json_str or (isinstance(json_str, float) and json_str != json_str):
        return []
    try:
        data = json.loads(str(json_str))
        return data if isinstance(data, list) else []
    except Exception:
        return []


# ===========================================================================
# QUERY METRICS
# ===========================================================================

# Table names from connections.py: CH_QUERY_DETAIL_HIST, CH_QUERY_DETAIL_MEM


def _table_short(full_table_name):
    """Get the short table name (last part after final dot)."""
    return full_table_name.split(".")[-1].replace("'", "''")


def _detail_table_cond(full_table_name):
    """Build WHERE condition for detail_hist table.
    Uses has() on the pre-parsed tables Array(String) column — much faster
    than positionCaseInsensitive on the full query text.
    The tables array stores FULL lowercased names (e.g. 'catalog.schema.table'),
    so we try short, schema.table, and full forms. Falls back to text search.
    """
    parts = full_table_name.split(".")
    short = parts[-1].replace("'", "''")
    forms = [f"'{short}'"]
    if len(parts) >= 2:
        schema_table = ".".join(parts[-2:]).replace("'", "''")
        forms.append(f"'{schema_table}'")
    if len(parts) >= 3:
        full = full_table_name.replace("'", "''")
        forms.append(f"'{full}'")
    has_checks = " OR ".join(f"has(tables, {f})" for f in forms)
    return f"({has_checks} OR positionCaseInsensitive(query, '{short}') > 0)"


def _ch_safe_query(client, sql):
    """Run a ClickHouse query safely. Returns list of rows or empty list.
    Logs errors to console instead of silently swallowing them."""
    try:
        result = client.query(sql)
        return result.result_rows
    except Exception as e:
        print(f"[CH] Query failed: {e}")
        print(f"[CH] SQL: {sql[:300]}")
        return []


@cached(ttl=600, key_fn=lambda t, d=7: f"query_metrics:{t}:{d}")
def load_query_metrics(full_table_name, days=7):
    """Comprehensive query metrics from ClickHouse detail tables.
    
    Uses trino_query_detail_hist (has pre-parsed tables Array column for fast matching)
    and trino_query_detail_mem (has per-query resource/latency data).
    
    Note: This uses the detail tables, not the aggregated ones. has(tables,...)
    makes them fast enough.
    """
    try:
        if not _valid_table_name(full_table_name):
            return _empty_query_result(f"Invalid table name: {full_table_name!r}")
        client = get_clickhouse_client()
        short = _table_short(full_table_name)
        cond = _detail_table_cond(full_table_name)
        d = int(days)
        result = {}

        # ── Meta check: any queries in range? ──
        meta = _ch_safe_query(client, f"""
            SELECT count(*), min(created), max(created)
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond}
              AND created >= now() - INTERVAL {d} DAY
        """)
        total_in_range = meta[0][0] if meta else 0

        if total_in_range == 0:
            avail = _ch_safe_query(client, f"""
                SELECT min(created), max(created), count(*)
                FROM {CH_QUERY_DETAIL_HIST}
                WHERE {cond}
            """)
            oldest = str(avail[0][0]) if avail and avail[0][0] else None
            newest = str(avail[0][1]) if avail and avail[0][1] else None
            total_avail = avail[0][2] if avail else 0
            return _empty_query_result(
                f"No queries found for this table in the last {d} days. "
                f"History available: {oldest} to {newest} ({total_avail} total)."
            )

        # ── Summary (total + failed) ──
        s = _ch_safe_query(client, f"""
            SELECT count(*), sum(CASE WHEN state = 'FAILED' THEN 1 ELSE 0 END)
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
        """)
        result["total"] = s[0][0] if s else 0
        result["failed"] = s[0][1] if s else 0
        result["failure_rate"] = round(result["failed"] * 100.0 / result["total"], 1) if result["total"] else 0

        # ── Volume trend (day, state) ──
        rows = _ch_safe_query(client, f"""
            SELECT toDate(created) AS day, state, count(*) AS queries
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
            GROUP BY toDate(created), state ORDER BY day, state
        """)
        result["trend"] = [{"day": str(r[0]), "state": r[1], "queries": r[2]} for r in rows]

        # ── By host ──
        rows = _ch_safe_query(client, f"""
            SELECT host, count(*) AS queries
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
              AND host IS NOT NULL AND host != ''
            GROUP BY host ORDER BY queries DESC
        """)
        result["by_host"] = [{"host": r[0], "queries": r[1]} for r in rows]

        # ── By source ──
        rows = _ch_safe_query(client, f"""
            SELECT source, count(*) AS queries
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
              AND source IS NOT NULL AND source != ''
            GROUP BY source ORDER BY queries DESC
        """)
        result["by_source"] = [{"source": r[0], "queries": r[1]} for r in rows]

        # ── Hourly traffic ──
        rows = _ch_safe_query(client, f"""
            SELECT toHour(created) AS hr, count(*) AS queries
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
            GROUP BY toHour(created) ORDER BY hr
        """)
        result["hourly"] = [{"hour": r[0], "queries": r[1]} for r in rows]

        # ── Failure trend ──
        rows = _ch_safe_query(client, f"""
            SELECT toDate(created) AS day, count(*) AS total,
                   sum(CASE WHEN state = 'FAILED' THEN 1 ELSE 0 END) AS failed
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
            GROUP BY toDate(created) ORDER BY day
        """)
        ft = []
        for r in rows:
            rate = round(r[2] * 100.0 / r[1], 1) if r[1] else 0
            ft.append({"day": str(r[0]), "total": r[1], "failed": r[2], "rate": rate})
        result["failure_trend"] = ft

        # ── Failure reasons (error_type, error_code) ──
        rows = _ch_safe_query(client, f"""
            SELECT error_type, error_code, count(*) AS cnt
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
              AND state = 'FAILED'
            GROUP BY error_type, error_code ORDER BY cnt DESC LIMIT 10
        """)
        result["failure_reasons"] = [{"error_type": r[0], "error_code": r[1], "count": r[2]} for r in rows]

        # ── Phase timing (queued/analysis/planning — from detail_hist) ──
        phase = {"queued": 0, "analysis": 0, "planning": 0, "execution": 0}
        rows = _ch_safe_query(client, f"""
            SELECT sum(queued_ms), sum(analysis_ms), sum(planning_ms), sum(wall_ms)
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
              AND state = 'FINISHED' AND end_time IS NOT NULL
        """)
        if rows:
            phase["queued"] = rows[0][0] or 0
            phase["analysis"] = rows[0][1] or 0
            phase["planning"] = rows[0][2] or 0
            wall_total = rows[0][3] or 0
            phase["execution"] = max(0, wall_total - phase["queued"] - phase["analysis"] - phase["planning"])
        result["phase"] = phase
        result["total_compute_ms"] = (rows[0][3] if rows and rows[0][3] else 0)

        qwait = _ch_safe_query(client, f"""
            SELECT avg(queued_ms)
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
              AND state = 'FINISHED'
        """)
        result["avg_queue_wait_ms"] = int(qwait[0][0]) if qwait and qwait[0][0] else 0

        # ── Subquery for mem table (query_ids matching this table) ──
        subquery = f"""
            SELECT query_id FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
        """

        # ── Resources (from detail_mem — has all columns we need) ──
        res = _ch_safe_query(client, f"""
            SELECT
                max(m.peak_user_memory_bytes),
                avg(m.peak_user_memory_bytes),
                sum(m.cpu_time_ms),
                avg(m.cpu_time_ms),
                sum(m.input_bytes),
                sum(m.input_rows),
                sum(m.output_bytes),
                sum(m.output_rows),
                sum(m.scheduled_time_ms)
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
        """)
        r = res[0] if res else [0] * 9
        result["resources"] = {
            "peak_mem_max": r[0] or 0, "peak_mem_avg": int(r[1]) if r[1] else 0,
            "cpu_total": r[2] or 0, "cpu_avg": int(r[3]) if r[3] else 0,
            "input_bytes": r[4] or 0, "input_rows": r[5] or 0,
            "output_bytes": r[6] or 0, "output_rows": r[7] or 0,
            "scheduled_time_ms": r[8] or 0,
        }

        # ── Latency percentiles (from detail_mem) ──
        lat = _ch_safe_query(client, f"""
            SELECT
                quantile(0.5)(m.elapsed_ms),
                quantile(0.9)(m.elapsed_ms),
                quantile(0.99)(m.elapsed_ms),
                avg(m.elapsed_ms)
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
              AND m.state = 'FINISHED'
        """)
        result["latency"] = {
            "p50": int(lat[0][0]) if lat and lat[0][0] else 0,
            "p90": int(lat[0][1]) if lat and lat[0][1] else 0,
            "p99": int(lat[0][2]) if lat and lat[0][2] else 0,
            "avg": int(lat[0][3]) if lat and lat[0][3] else 0,
        }

        # ── Latency distribution (per-query bucketing) ──
        ld = _ch_safe_query(client, f"""
            SELECT
                sum(CASE WHEN m.elapsed_ms < 100 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 100 AND m.elapsed_ms < 500 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 500 AND m.elapsed_ms < 1000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 1000 AND m.elapsed_ms < 5000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 5000 AND m.elapsed_ms < 10000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 10000 AND m.elapsed_ms < 30000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 30000 AND m.elapsed_ms < 60000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 60000 AND m.elapsed_ms < 300000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 300000 AND m.elapsed_ms < 600000 THEN 1 ELSE 0 END),
                sum(CASE WHEN m.elapsed_ms >= 600000 THEN 1 ELSE 0 END)
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
              AND m.state = 'FINISHED'
        """)
        buckets = ['<100ms', '100-500ms', '500ms-1s', '1-5s', '5-10s', '10-30s', '30-60s', '1-5min', '5-10min', '10min+']
        if ld and ld[0]:
            result["latency_dist"] = [{"bucket": b, "count": c or 0} for b, c in zip(buckets, ld[0])]
        else:
            result["latency_dist"] = [{"bucket": b, "count": 0} for b in buckets]

        # ── Latency trend (p50/p99 per day) ──
        lt = _ch_safe_query(client, f"""
            SELECT toDate(m.created) AS day,
                   quantile(0.5)(m.elapsed_ms) AS p50,
                   quantile(0.99)(m.elapsed_ms) AS p99
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
              AND m.state = 'FINISHED'
            GROUP BY toDate(m.created) ORDER BY day
        """)
        result["latency_trend"] = [{"day": str(r[0]), "p50": int(r[1]) if r[1] else 0, "p99": int(r[2]) if r[2] else 0} for r in lt]

        # ── Slowest queries (per-query, from detail_mem) ──
        slow = _ch_safe_query(client, f"""
            SELECT m.query_id, m.user_name, m.elapsed_ms, m.created,
                   substring(m.query_text, 1, 200) AS query_preview
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
              AND m.state = 'FINISHED'
            ORDER BY m.elapsed_ms DESC LIMIT 10
        """)
        result["slowest"] = [{"query_id": r[0], "user": r[1], "elapsed_ms": r[2],
                              "created": str(r[3]), "query_preview": r[4]} for r in slow]

        # ── Top memory queries (per-query, from detail_mem) ──
        memq = _ch_safe_query(client, f"""
            SELECT m.query_id, m.user_name, m.peak_user_memory_bytes, m.cpu_time_ms, m.created
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
            ORDER BY m.peak_user_memory_bytes DESC LIMIT 10
        """)
        result["top_mem_queries"] = [{"query_id": r[0], "user": r[1], "peak_mem": r[2],
                                       "cpu_ms": r[3], "created": str(r[4])} for r in memq]

        # ── Concurrency (queries per hour, from detail_hist) ──
        conc = _ch_safe_query(client, f"""
            SELECT toStartOfHour(created) AS hr, count(*) AS cnt
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
            GROUP BY toStartOfHour(created) ORDER BY hr
        """)
        result["concurrency_hourly"] = [{"hour": str(r[0]), "count": r[1]} for r in conc]
        result["max_concurrent"] = max([r[1] for r in conc], default=0)

        # ── Join partners (from pre-parsed tables array in detail_hist) ──
        short_lower = short.lower()
        jp = _ch_safe_query(client, f"""
            SELECT tbl AS table_name, count() AS cnt
            FROM (
                SELECT arrayJoin(tables) AS tbl
                FROM {CH_QUERY_DETAIL_HIST}
                WHERE {cond} AND created >= now() - INTERVAL {d} DAY
                  AND NOT empty(tables)
            )
            WHERE NOT positionCaseInsensitive(tbl, '{short_lower}') > 0
            GROUP BY tbl ORDER BY cnt DESC LIMIT 10
        """)
        result["join_partners"] = [{"table_name": r[0], "count": r[1]} for r in jp]

        # ── Recent queries (per-query, from detail_hist) ──
        recent = _ch_safe_query(client, f"""
            SELECT query_id, user_name, state, created,
                   wall_ms AS duration_ms,
                   error_type, substring(query, 1, 200) AS query_preview
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {cond} AND created >= now() - INTERVAL {d} DAY
            ORDER BY created DESC LIMIT 10
        """)
        result["recent"] = [{"query_id": r[0], "user": r[1], "state": r[2], "created": str(r[3]),
                              "duration_ms": r[4], "error": r[5], "query_preview": r[6]} for r in recent]

        result["notice"] = None
        return result
    except Exception as e:
        return {"error": str(e)}


def _empty_query_result(notice):
    buckets = ['<100ms', '100-500ms', '500ms-1s', '1-5s', '5-10s', '10-30s', '30-60s', '1-5min', '5-10min', '10min+']
    return {
        "total": 0, "failed": 0, "failure_rate": 0,
        "trend": [], "by_host": [], "by_source": [], "hourly": [],
        "failure_trend": [], "failure_reasons": [],
        "phase": {"queued": 0, "analysis": 0, "planning": 0, "execution": 0},
        "total_compute_ms": 0, "avg_queue_wait_ms": 0,
        "latency": {"p50": 0, "p90": 0, "p99": 0, "avg": 0},
        "latency_dist": [{"bucket": b, "count": 0} for b in buckets],
        "latency_trend": [], "slowest": [],
        "resources": {"peak_mem_max": 0, "peak_mem_avg": 0, "cpu_total": 0, "cpu_avg": 0,
                       "input_bytes": 0, "input_rows": 0, "output_bytes": 0, "output_rows": 0,
                       "scheduled_time_ms": 0},
        "top_mem_queries": [], "concurrency_hourly": [], "max_concurrent": 0,
        "join_partners": [], "recent": [], "notice": notice,
    }


# ===========================================================================
# USER METRICS — uses detail tables with has(tables, ...) for fast array lookup
# ===========================================================================

@cached(ttl=600, key_fn=lambda t, d=7: f"user_metrics:{t}:{d}")
def load_user_metrics(full_table_name, days=7):
    """User-centric metrics from ClickHouse detail tables.
    Uses has(tables, ...) on the pre-parsed Array(String) column for fast matching."""
    try:
        if not _valid_table_name(full_table_name):
            return {"error": f"Invalid table name: {full_table_name!r}"}
        client = get_clickhouse_client()
        detail_cond = _detail_table_cond(full_table_name)
        d = int(days)
        result = {}

        subquery = f"""
            SELECT query_id FROM {CH_QUERY_DETAIL_HIST}
            WHERE {detail_cond} AND created >= now() - INTERVAL {d} DAY
        """

        # Top users by query count
        rows = _ch_safe_query(client, f"""
            SELECT user_name, count(*) AS queries,
                   sum(CASE WHEN state = 'FAILED' THEN 1 ELSE 0 END) AS failed
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {detail_cond} AND created >= now() - INTERVAL {d} DAY
              AND user_name IS NOT NULL AND user_name != ''
            GROUP BY user_name ORDER BY queries DESC LIMIT 10
        """)
        result["top_users"] = [{"user": r[0], "queries": r[1], "failed": r[2]} for r in rows]

        # Top users by CPU
        rows = _ch_safe_query(client, f"""
            SELECT m.user_name, count(*) AS queries,
                   sum(m.cpu_time_ms) AS cpu_total,
                   avg(m.cpu_time_ms) AS cpu_avg
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
              AND m.user_name IS NOT NULL AND m.user_name != ''
            GROUP BY m.user_name ORDER BY cpu_total DESC LIMIT 10
        """)
        result["top_users_cpu"] = [{"user": r[0], "queries": r[1], "cpu_total": r[2],
                                     "cpu_avg": int(r[3]) if r[3] else 0} for r in rows]

        # Top users by memory
        rows = _ch_safe_query(client, f"""
            SELECT m.user_name, count(*) AS queries,
                   max(m.peak_user_memory_bytes) AS peak_mem_max,
                   avg(m.peak_user_memory_bytes) AS peak_mem_avg
            FROM {CH_QUERY_DETAIL_MEM} m
            WHERE m.query_id IN ({subquery})
              AND m.created >= now() - INTERVAL {d} DAY
              AND m.user_name IS NOT NULL AND m.user_name != ''
            GROUP BY m.user_name ORDER BY peak_mem_max DESC LIMIT 10
        """)
        result["top_users_mem"] = [{"user": r[0], "queries": r[1], "peak_mem_max": r[2],
                                     "peak_mem_avg": int(r[3]) if r[3] else 0} for r in rows]

        # Sources
        rows = _ch_safe_query(client, f"""
            SELECT source, count(*) AS queries
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {detail_cond} AND created >= now() - INTERVAL {d} DAY
              AND source IS NOT NULL AND source != ''
            GROUP BY source ORDER BY queries DESC
        """)
        result["sources"] = [{"source": r[0], "queries": r[1]} for r in rows]

        # Per-user failure rate
        rows = _ch_safe_query(client, f"""
            SELECT user_name, count(*) AS total,
                   sum(CASE WHEN state = 'FAILED' THEN 1 ELSE 0 END) AS failed,
                   round(sum(CASE WHEN state = 'FAILED' THEN 1 ELSE 0 END) * 100.0 / count(*), 1) AS failure_pct
            FROM {CH_QUERY_DETAIL_HIST}
            WHERE {detail_cond} AND created >= now() - INTERVAL {d} DAY
              AND user_name IS NOT NULL AND user_name != ''
            GROUP BY user_name HAVING count(*) > 0
            ORDER BY failure_pct DESC LIMIT 10
        """)
        result["failure_rate"] = [{"user": r[0], "total": r[1], "failed": r[2],
                                    "failure_pct": r[3]} for r in rows]

        return result
    except Exception as e:
        return {"error": str(e)}


# ===========================================================================
# GLM ANALYSIS
# ===========================================================================

def _call_glm(system_prompt, user_prompt, max_tokens=400):
    """Call the GLM endpoint. Returns (True, text) or (False, error)."""
    payload = json.dumps({
        "model": GLM_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "max_tokens": max_tokens,
        "temperature": 0.3,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{GLM_BASE_URL}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            _content = body.get("choices", [{}])[0].get("message", {}).get("content")
            if not _content or not isinstance(_content, str):
                return False, "empty or null response content"
            text = _content.strip()
            if not text:
                return False, "empty response content after strip"
            return True, text
    except urllib.error.HTTPError as e:
        return False, f"HTTP error {e.code}: {e.reason}"
    except urllib.error.URLError as e:
        return False, f"connection failed: {e.reason}"
    except (KeyError, IndexError, json.JSONDecodeError, TypeError) as e:
        return False, f"unexpected response: {e}"


@cached(ttl=600, key_fn=lambda p: f"glm_analysis:{hash(p)}")
def get_glm_analysis(prompt):
    system_prompt = (
        "You are an Iceberg table health analyst. "
        "Given health metrics and rule results for a single table, provide a SHORT analysis "
        "(5-8 sentences max). Explain WHY the verdict was reached by referencing the specific "
        "rules that fired. Cover: current state, which rules drove the verdict, whether "
        "compaction is needed and why, and any concerns. Be direct and technical. No fluff."
    )
    return _call_glm(system_prompt, prompt)


@cached(ttl=600, key_fn=lambda p: f"glm_metrics:{hash(p)}")
def get_glm_metrics_analysis(prompt):
    system_prompt = (
        "You are a Trino query performance analyst. "
        "Given query and resource metrics for a single Iceberg table, provide a SHORT analysis "
        "(5-8 sentences max). Identify notable patterns, anomalies, and potential issues. "
        "Cover: query volume health, failure patterns, latency characteristics, resource hotspots, "
        "and any concerning user/source patterns. Be direct and technical. No fluff."
    )
    return _call_glm(system_prompt, prompt)


def _df_to_summary(records, cols, max_rows=5):
    if not records:
        return "  (no data)"
    lines = []
    for row in records[:max_rows]:
        parts = []
        for c in cols:
            if c in row:
                v = row[c]
                if v is not None:
                    parts.append(f"{c}={v}")
        lines.append("  - " + ", ".join(parts))
    return "\n".join(lines)


def build_analysis_prompt(row, issues_list, h_rules, u_rules, n_cols=None, type_summary=None, hist_rows=None):
    lines = [
        f"Table: {row.get('full_table_name', 'unknown')}",
        f"Overall health verdict: {row.get('health', 'UNKNOWN')}",
        f"Data health: {row.get('data_health', 'UNKNOWN')}",
        f"Previous health: {row.get('previous_health', 'none')}",
        "",
        f"Latest partition: {format_partition(row.get('latest_partition', ''), '; '.join(issues_list))}",
        f"Files in latest partition: {int(row.get('latest_n_files') or 0)}",
        f"Avg file size: {row.get('latest_avg_mb') or 0} MB",
        f"Min/Max file size: {row.get('latest_min_mb') or 0} / {row.get('latest_max_mb') or 0} MB",
        f"Small files: {row.get('latest_small_files') or 0} ({row.get('latest_pct_small') or 0}%)",
        f"Target file size: {int(row.get('target_mb') or 512)} MB",
        "",
        f"Total data files: {int(row.get('data_files') or 0)}",
        f"Total data size: {row.get('data_total_gb') or 0} GB",
        f"Avg file size (entire table): {row.get('data_avg_mb') or 0} MB",
        f"Equality delete files: {row.get('eq_delete_files') or 0}",
        f"Position delete files: {row.get('pos_delete_files') or 0}",
        f"Delete file ratio: {row.get('delete_ratio') or 0}%",
        "",
        "RULES USED FOR THE VERDICT (only file-size based):",
        "",
        "H-rules (escape hatches — ANY one passing = HEALTHY):",
        "  H1: 3 or fewer files in partition",
        "  H2: Total partition size < target",
        "  H3: Fewer than 2 small files",
        "  H4: Avg file size >= 384MB (75% of target)",
        "",
        "U-rules (unhealthy signals — BOTH must fire = UNHEALTHY):",
        "  U1: > 75% of files are small (< 256MB)",
        "  U2: Avg file size < 256MB",
        "",
        "Decision flow: H passes -> HEALTHY | both U fire -> UNHEALTHY | one U fires -> WARNING | none -> HEALTHY",
        "",
    ]
    if h_rules:
        lines.append("Escape-hatch rules that PASSED for this table:")
        for rid, rname, rreason in h_rules:
            lines.append(f"  - {rid}: {rname} — {rreason}")
    else:
        lines.append("No escape-hatch rules passed for this table.")
    if u_rules:
        lines.append("Unhealthy rules that FIRED for this table:")
        for rid, rname, rreason in u_rules:
            lines.append(f"  - {rid}: {rname} — {rreason}")
    else:
        lines.append("No unhealthy rules fired for this table.")
    if n_cols is not None:
        lines.append("")
        lines.append(f"Schema: {n_cols} columns")
        if type_summary:
            lines.append(f"Type breakdown: {type_summary}")
    lines.append("")
    severity = row.get("severity")
    if severity:
        sev_desc = SEVERITY_INFO.get(severity, (None, None, ""))[2]
        lines.append(f"Severity: {severity} — {sev_desc}")
    if hist_rows:
        hist_text = ", ".join(f"{d}: {h}" for d, h in hist_rows)
        lines.append(f"7-day history (newest first): {hist_text}")
    lines.append("")
    lines.append("Explain why this table received its health verdict, referencing the rules that fired.")
    return "\n".join(lines)


def build_query_metrics_prompt(result, table_name, days):
    lat = result.get("latency", {})
    ph = result.get("phase", {})
    r = result.get("resources", {})

    lines = [
        f"Table: {table_name}",
        f"Time range: Last {days} days",
        "",
        "QUERY VOLUME:",
        f"  Total queries: {result.get('total', 0)}",
        f"  Failed: {result.get('failed', 0)} ({result.get('failure_rate', 0)}%)",
        "",
        "Volume trend (day, state, queries):",
        _df_to_summary(result.get("trend"), ["day", "state", "queries"]),
        "",
        "Queries by host:",
        _df_to_summary(result.get("by_host"), ["host", "queries"]),
        "",
        "Queries by source:",
        _df_to_summary(result.get("by_source"), ["source", "queries"]),
        "",
        "Hourly traffic (hour, queries):",
        _df_to_summary(result.get("hourly"), ["hour", "queries"]),
        "",
        "FAILURES:",
        "Failure trend:",
        _df_to_summary(result.get("failure_trend"), ["day", "total", "failed", "rate"]),
        "",
        "Top failure reasons:",
        _df_to_summary(result.get("failure_reasons"), ["error_type", "error_code", "count"]),
        "",
        "LATENCY / PERFORMANCE:",
        f"  P50: {lat.get('p50', 0)} ms, P90: {lat.get('p90', 0)} ms, P99: {lat.get('p99', 0)} ms, Avg: {lat.get('avg', 0)} ms",
        "",
        "Latency distribution:",
        _df_to_summary(result.get("latency_dist"), ["bucket", "count"]),
        "",
        "Latency trend:",
        _df_to_summary(result.get("latency_trend"), ["day", "p50", "p99"]),
        "",
        "Slowest queries:",
        _df_to_summary(result.get("slowest"), ["query_id", "user", "elapsed_ms"]),
        "",
        "TIME BREAKDOWN:",
        f"  Queued: {ph.get('queued', 0)} ms, Analysis: {ph.get('analysis', 0)} ms, Planning: {ph.get('planning', 0)} ms, Execution: {ph.get('execution', 0)} ms",
        f"  Total compute: {result.get('total_compute_ms', 0)} ms, Avg queue wait: {result.get('avg_queue_wait_ms', 0)} ms",
        "",
        "RESOURCE USAGE:",
        f"  Peak memory: max={r.get('peak_mem_max', 0)} bytes, avg={r.get('peak_mem_avg', 0)} bytes",
        f"  CPU: total={r.get('cpu_total', 0)} ms, avg={r.get('cpu_avg', 0)} ms",
        f"  Input: {r.get('input_bytes', 0)} bytes / {r.get('input_rows', 0)} rows",
        f"  Output: {r.get('output_bytes', 0)} bytes / {r.get('output_rows', 0)} rows",
        f"  Scheduled time: {r.get('scheduled_time_ms', 0)} ms",
        "",
        "Top memory-consuming queries:",
        _df_to_summary(result.get("top_mem_queries"), ["query_id", "user", "peak_mem"]),
        "",
        "CONCURRENCY:",
        f"  Peak hourly queries: {result.get('max_concurrent', 0)}",
        "",
        "JOIN PARTNERS:",
        _df_to_summary(result.get("join_partners"), ["table_name", "count"]),
        "",
        "Provide a concise analysis of this table's query patterns and health.",
    ]
    return "\n".join(lines)


def build_user_metrics_prompt(result, table_name, days):
    lines = [
        f"Table: {table_name}",
        f"Time range: Last {days} days",
        "",
        "TOP USERS BY QUERY COUNT (user, queries, failed):",
        _df_to_summary(result.get("top_users"), ["user", "queries", "failed"]),
        "",
        "TOP USERS BY COMPUTE TIME (user, queries, cpu_total, cpu_avg):",
        _df_to_summary(result.get("top_users_cpu"), ["user", "queries", "cpu_total", "cpu_avg"]),
        "",
        "TOP USERS BY MEMORY (user, queries, peak_mem_max, peak_mem_avg):",
        _df_to_summary(result.get("top_users_mem"), ["user", "queries", "peak_mem_max", "peak_mem_avg"]),
        "",
        "CLIENT TOOLS / SOURCES (source, queries):",
        _df_to_summary(result.get("sources"), ["source", "queries"]),
        "",
        "PER-USER FAILURE RATE (user, total, failed, failure_pct):",
        _df_to_summary(result.get("failure_rate"), ["user", "total", "failed", "failure_pct"]),
        "",
        "Provide a concise analysis of user behavior on this table.",
    ]
    return "\n".join(lines)
