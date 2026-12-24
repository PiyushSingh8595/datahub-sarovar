"""
Centralized configuration for all external services.

Single source of truth for connection details — change here, everything picks up.

CONFIG SOURCES (highest priority first):
  1. Environment variables  (SAROVAR_* / CLICKHOUSE_*)
  2. External config file   (config/config.yaml — a Kubernetes Secret mount in
                             staging/prod; config.local.yaml for local dev)
  3. Built-in defaults      (NON-SECRET values only: hosts, ports, users)

Secrets (passwords, client secrets) are NEVER hardcoded in source code —
they must come from the environment or the config file. See config.example.yaml
for the file format.

CONFIG FILE LOCATIONS (first existing file wins):
  1. $SAROVAR_CONFIG_FILE   (explicit override)
  2. config/config.yaml     (Kubernetes Secret mount point)
  3. config.local.yaml      (local development — git-ignored)
  4. config.yaml

CONNECTIONS:
  - MySQL:              config tables (thresholds, rules, compaction_tables)
  - ClickHouse WRITE:   DAG inserts health metrics
  - ClickHouse READ:    backend reads health + query metrics (proxy)
  - Trino:              audit log + RBAC users + SHOW COLUMNS/CREATE TABLE
  - SSO:                WSO2 OIDC
  - GLM:                AI analysis
"""

import os

try:
    import yaml
except ImportError:
    yaml = None


# ===========================================================================
# CONFIG FILE LOADER
# ===========================================================================

def _load_config_file():
    """Load the external YAML config file. Returns dict ({} if none found)."""
    if yaml is None:
        return {}
    candidates = []
    explicit = os.environ.get("SAROVAR_CONFIG_FILE")
    if explicit:
        candidates.append(explicit)
    home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates += [os.path.join(home, *name) for name in
                   (("config", "config.yaml"), ("config.local.yaml",), ("config.yaml",))]
    for path in candidates:
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                if isinstance(data, dict):
                    print(f"[CONFIG] Loaded config file: {os.path.abspath(path)}")
                    return data
                print(f"[CONFIG] WARNING: {path} is not a YAML mapping — ignored")
        except Exception as e:
            print(f"[CONFIG] WARNING: failed to parse {path}: {e}")
    return {}


_FILE_CONFIG = _load_config_file()


def get_file_config():
    """Return the raw config-file dict (empty if no file was loaded)."""
    return _FILE_CONFIG


def _cfg(section, key, env_var=None, default=None):
    """Resolve a config value: environment variable > config file > default."""
    if env_var:
        env_val = os.environ.get(env_var)
        if env_val not in (None, ""):
            return env_val
    sec = _FILE_CONFIG.get(section)
    if isinstance(sec, dict):
        file_val = sec.get(key)
        if file_val is not None:
            return file_val
    return default


def _secret(section, key, env_var):
    """Resolve a SECRET value (password / client secret).
    No hardcoded default — environment variable or config file only.
    Returns "" when not configured (callers fail with a clear auth error)."""
    val = _cfg(section, key, env_var, None)
    return str(val) if val not in (None, "") else ""


def _int(val, fallback):
    """Coerce a config value to int (env vars give strings, YAML may give int)."""
    try:
        return int(val)
    except (TypeError, ValueError):
        return fallback


# ===========================================================================
# MYSQL — config tables (thresholds, rules, compaction_tables)
# ===========================================================================
MYSQL = {
    "host": _cfg("mysql", "host", "SAROVAR_MYSQL_HOST", "localhost"),
    "port": _int(_cfg("mysql", "port", "SAROVAR_MYSQL_PORT"), 3306),
    "user": _cfg("mysql", "user", "SAROVAR_MYSQL_USER", "sarovar"),
    "password": _secret("mysql", "password", "SAROVAR_MYSQL_PASSWORD"),
    "database": _cfg("mysql", "database", "SAROVAR_MYSQL_DB", "sarovar"),
}

MYSQL_THRESHOLDS_TABLE = "sarovar_thresholds"
MYSQL_RULES_TABLE = "sarovar_rules"
MYSQL_COMPACTION_TABLE = "sarovar_compaction_tables"


# ===========================================================================
# CLICKHOUSE — two connections:
#   WRITE: DAG inserts health metrics
#   READ:  Backend reads all data (proxy)
# ===========================================================================
CLICKHOUSE_WRITE = {
    "host": _cfg("clickhouse_write", "host", "CLICKHOUSE_WRITE_HOST", "localhost"),
    "port": _int(_cfg("clickhouse_write", "port", "CLICKHOUSE_WRITE_PORT"), 8123),
    "username": _cfg("clickhouse_write", "username", "CLICKHOUSE_WRITE_USER", "default"),
    "password": _secret("clickhouse_write", "password", "CLICKHOUSE_WRITE_PASSWORD"),
}

CLICKHOUSE_READ = {
    "host": _cfg("clickhouse_read", "host", "CLICKHOUSE_READ_HOST", "localhost"),
    "port": _int(_cfg("clickhouse_read", "port", "CLICKHOUSE_READ_PORT"), 8124),
    "username": _cfg("clickhouse_read", "username", "CLICKHOUSE_READ_USER", ""),
    "password": _cfg("clickhouse_read", "password", "CLICKHOUSE_READ_PASSWORD", ""),
}

CLICKHOUSE_HEALTH_TABLE = "default.table_health_metrics"

# ClickHouse query history tables (already exist)
CH_QUERY_DETAIL_HIST = "default.trino_query_detail_hist"
CH_QUERY_DETAIL_MEM = "default.trino_query_detail_mem"

# ClickHouse aggregated tables (pre-computed, fast)
CH_AGG_TABLES_HOURLY = "default.trino_agg_tables_hourly"
CH_AGG_TABLES_DAILY = "default.trino_agg_tables_daily"
CH_AGG_JOIN_PAIRS_DAILY = "default.trino_agg_join_pairs_daily"
CH_AGG_LATENCY_HOURLY = "default.trino_agg_latency_hourly"
CH_AGG_HOURLY_HIST = "default.trino_agg_hourly_hist"
CH_AGG_HOURLY_MEM = "default.trino_agg_hourly_mem"
CH_AGG_COLUMNS_DAILY = "default.trino_agg_columns_daily"


# ===========================================================================
# TRINO — audit log (Iceberg) + SHOW COLUMNS/CREATE TABLE + RBAC users
# ===========================================================================
TRINO = {
    "host": _cfg("trino", "host", "SAROVAR_TRINO_HOST", "localhost"),
    "port": _int(_cfg("trino", "port", "SAROVAR_TRINO_PORT"), 8080),
    "user": _cfg("trino", "user", "SAROVAR_TRINO_USER", "sarovar"),
}

# Full names of the Iceberg tables that Sarovar uses itself
TRINO_HEALTH_TABLE = _cfg("tables", "health", "SAROVAR_HEALTH_TABLE", "iceberg.sarovar.table_health_metrics")
AUDIT_TABLE = _cfg("tables", "audit", "SAROVAR_AUDIT_TABLE", "iceberg.sarovar.sarovar_audit_log")
ICEBERG_USERS_TABLE = _cfg("tables", "users", "SAROVAR_USERS_TABLE", "iceberg.sarovar.sarovar_users")


# ===========================================================================
# WSO2 SSO
# ===========================================================================
SSO = {
    "authority": _cfg("sso", "authority", "SAROVAR_SSO_AUTHORITY", ""),
    "client_id": _cfg("sso", "client_id", "SAROVAR_SSO_CLIENT_ID", ""),
    "client_secret": _secret("sso", "client_secret", "SAROVAR_SSO_CLIENT_SECRET"),
    "redirect_uri": _cfg("sso", "redirect_uri", "SAROVAR_SSO_REDIRECT", "http://localhost:3000/callback"),
    "post_logout_uri": _cfg("sso", "post_logout_uri", "SAROVAR_SSO_LOGOUT", "http://localhost:3000/login"),
    "dev_mode": str(_cfg("sso", "dev_mode", "SAROVAR_SSO_DEV_MODE", "false")).lower() == "true",
}


# ===========================================================================
# GLM (AI Analysis)
# ===========================================================================
GLM_BASE_URL = _cfg("glm", "base_url", "SAROVAR_GLM_BASE_URL", "http://localhost:8000/v1")
GLM_MODEL = _cfg("glm", "model", "SAROVAR_GLM_MODEL", "glm-5.2-fp8")


# ===========================================================================
# THRESHOLD METADATA (for frontend display — MySQL table doesn't have these)
# ===========================================================================
THRESHOLD_META = {
    "TARGET_MB":            {"display_name": "Target File Size",        "unit": "MB",       "category": "File Size"},
    "SMALL_FILE_PCT":       {"display_name": "Small File Threshold",    "unit": "fraction", "category": "File Size"},
    "HEALTHY_AVG_PCT":      {"display_name": "Healthy Avg Size",        "unit": "fraction", "category": "File Size"},
    "AVG_FILE_SIZE":        {"display_name": "Average File Size",       "unit": "MB",       "category": "File Size"},
    "SMALL_RATIO":          {"display_name": "Small File Ratio",        "unit": "%",        "category": "File Distribution"},
    "FILES_PER_PARTITION":  {"display_name": "Files Per Partition",     "unit": "count",    "category": "Partitions"},
    "PARTITION_SKEW":       {"display_name": "Partition Skew",          "unit": "x",        "category": "Partitions"},
    "SNAPSHOT_COUNT_BATCH": {"display_name": "Snapshots (Batch)",       "unit": "count",    "category": "Snapshots"},
    "SNAPSHOT_COUNT_STREAM":{"display_name": "Snapshots (Streaming)",   "unit": "count",    "category": "Snapshots"},
    "MANIFEST_FILES":       {"display_name": "Manifest Files",          "unit": "count",    "category": "Manifests"},
    "DELETE_RATIO":         {"display_name": "Delete Ratio",            "unit": "%",        "category": "Deletes"},
    "METADATA_SIZE_MB":     {"display_name": "Metadata Size",           "unit": "MB",       "category": "Metadata"},
    "ORPHAN_FILES_PCT":     {"display_name": "Orphan Files",            "unit": "%",        "category": "Metadata"},
    "FRESHNESS_RATIO":      {"display_name": "Freshness Ratio",         "unit": "x",        "category": "Freshness"},
}


# ===========================================================================
# STARTUP VALIDATION — warn clearly about missing secrets
# ===========================================================================

def _warn_missing_secrets():
    """Print a warning for any secret not configured (env var or config file)."""
    missing = []
    if not MYSQL["password"]:
        missing.append("mysql.password            (env SAROVAR_MYSQL_PASSWORD / config file)")
    if not CLICKHOUSE_WRITE["password"]:
        missing.append("clickhouse_write.password (env CLICKHOUSE_WRITE_PASSWORD / config file)")
    if not SSO["client_secret"]:
        missing.append("sso.client_secret         (env SAROVAR_SSO_CLIENT_SECRET / config file)")
    if missing:
        print("[CONFIG] WARNING — secrets not configured (features needing them will fail):")
        for m in missing:
            print(f"[CONFIG]   - {m}")
        print("[CONFIG] Provide them via environment variables or a config file "
              "(see config.example.yaml).")


_warn_missing_secrets()


def print_config():
    """Print current configuration (for debugging). Secrets are masked."""
    print(f"=== Sarovar Configuration ===")
    print(f"MySQL:            {MYSQL['host']}:{MYSQL['port']}/{MYSQL['database']} "
          f"(user={MYSQL['user']}, password={'set' if MYSQL['password'] else 'NOT SET'})")
    print(f"ClickHouse WRITE: {CLICKHOUSE_WRITE['host']}:{CLICKHOUSE_WRITE['port']} (DAG) "
          f"(password={'set' if CLICKHOUSE_WRITE['password'] else 'NOT SET'})")
    print(f"ClickHouse READ:  {CLICKHOUSE_READ['host']}:{CLICKHOUSE_READ['port']}")
    print(f"Trino:            {TRINO['host']}:{TRINO['port']} (user={TRINO['user']})")
    print(f"SSO:              {SSO['authority']} (dev_mode={SSO['dev_mode']}) "
          f"(client_secret={'set' if SSO['client_secret'] else 'NOT SET'})")
    print(f"GLM:              {GLM_BASE_URL} (model={GLM_MODEL})")
