"""
Configuration constants for the Sarovar API.
Copied from the Streamlit config.py — no Streamlit dependencies.
"""

from api.connections import (
    GLM_BASE_URL, GLM_MODEL,  # noqa: F401
    TRINO, TRINO_HEALTH_TABLE, get_file_config,
)

# ── Trino ──
TRINO_HOST = TRINO["host"]
TRINO_PORT = TRINO["port"]
TRINO_USER = TRINO["user"]

TRINO_METRICS_HOST = TRINO_HOST
TRINO_METRICS_PORT = TRINO_PORT
TRINO_METRICS_USER = TRINO_USER

# ── Health metrics table ──
HEALTH_TABLE = TRINO_HEALTH_TABLE

# ── Health thresholds (Sarovar spec) ──
TARGET_MB = 512
SMALL_FILE_PCT = 0.125
HEALTHY_AVG_PCT = 0.75

AVG_FILE_WARN_MB = 128
AVG_FILE_CRIT_MB = 32

SMALL_RATIO_WARN = 30
SMALL_RATIO_CRIT = 60

FILES_PER_PART_WARN = 500
FILES_PER_PART_CRIT = 2000
PARTITION_SKEW_WARN = 10
PARTITION_SKEW_CRIT = 50

SNAPSHOT_WARN_BATCH = 100
SNAPSHOT_WARN_STREAM = 500
SNAPSHOT_CRIT_BATCH = 500
SNAPSHOT_CRIT_STREAM = 2000

MANIFEST_WARN = 200
MANIFEST_CRIT = 1000

DELETE_RATIO_WARN = 10
DELETE_RATIO_CRIT = 30

METADATA_WARN_MB = 50
METADATA_CRIT_MB = 200

ORPHAN_PCT_WARN = 10
ORPHAN_PCT_CRIT = 25

FRESHNESS_WARN_RATIO = 2.0
FRESHNESS_CRIT_RATIO = 5.0

# ── Tables with compaction configured ──
# Used while the settings database has none. Listed in the config file.
COMPACTION_TABLES = set(get_file_config().get("compaction_tables") or ())


def has_compaction(full_table_name):
    """Check if a table has compaction configured.
    Uses Trino-loaded set if available, falls back to hardcoded set.
    """
    # Try Trino-loaded set first (dynamic, editable via UI)
    try:
        from api.settings import load_compaction_set
        active_set = load_compaction_set()
        if active_set:
            return str(full_table_name) in active_set
    except Exception:
        pass
    # Fallback to hardcoded set
    return str(full_table_name) in COMPACTION_TABLES
