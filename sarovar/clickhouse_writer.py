"""
ClickHouse writer for the table health DAG.
Inserts health metrics into ClickHouse alongside Iceberg.

Uses ReplacingMergeTree — inserts are idempotent (deduplicated by
full_table_name + check_date on OPTIMIZE/merge).
"""

import sys
import os

# When running in Airflow, this file is alongside the DAG
# When running locally, it's in the Sarovar project
try:
    from api.connections import CLICKHOUSE_READ as CLICKHOUSE, CLICKHOUSE_HEALTH_TABLE
except ImportError:
    # Fallback for DAG environment (no api package): set CLICKHOUSE_HOST there
    CLICKHOUSE = {
        "host": os.environ.get("CLICKHOUSE_HOST", "localhost"),
        "port": int(os.environ.get("CLICKHOUSE_PORT", "8124")),
        "username": os.environ.get("CLICKHOUSE_USER", ""),
        "password": os.environ.get("CLICKHOUSE_PASSWORD", ""),
    }
    CLICKHOUSE_HEALTH_TABLE = "default.table_health_metrics"


# Column order — must match ClickHouse table definition exactly
CLICKHOUSE_COLUMNS = [
    "run_id", "checked_at", "check_date",
    "catalog_name", "schema_name", "table_name", "full_table_name",
    "health", "data_health", "delete_health", "snapshot_health",
    "status", "severity", "severity_score", "health_score", "health_message",
    "previous_health", "status_changed_at",
    "latest_partition", "latest_n_files", "latest_avg_mb", "latest_min_mb",
    "latest_max_mb", "latest_small_files", "latest_pct_small",
    "data_files", "data_total_gb", "data_avg_mb",
    "eq_delete_files", "pos_delete_files", "delete_files", "delete_total_mb", "delete_ratio",
    "snapshots_24h", "commits_per_hour", "snapshot_count", "oldest_snapshot_age_days", "total_snapshots",
    "manifest_count", "manifest_total_size_mb", "manifest_entry_count", "manifest_avg_entries",
    "last_10_partitions", "partition_count", "unpartitioned_file_count", "partition_skew", "files_per_partition_max",
    "orphan_files_estimated", "statistics_files", "metadata_log_size_mb",
    "target_mb", "table_format", "table_type",
    "issues", "insight_ids", "freshness_hours",
]


def insert_health_to_clickhouse(stats_list):
    """
    Insert a batch of health metrics rows into ClickHouse.

    Args:
        stats_list: list of dicts (same dicts that upsert_health receives)

    Returns:
        (success_count, error_message)
    """
    try:
        import clickhouse_connect
    except ImportError:
        return 0, "clickhouse_connect not installed"

    if not stats_list:
        return 0, None

    # Transform stats dicts into rows matching CLICKHOUSE_COLUMNS order
    rows = []
    for stats in stats_list:
        row = []
        for col in CLICKHOUSE_COLUMNS:
            val = stats.get(col)
            # ClickHouse handles None as NULL for nullable columns
            # For numeric columns, None becomes 0
            if val is None or val == "" or val == "NULL":
                row.append(None)
            else:
                # Try to convert numeric strings to numbers
                if col in ("severity_score", "health_score", "latest_avg_mb", "latest_min_mb",
                           "latest_max_mb", "latest_pct_small", "data_total_gb", "data_avg_mb",
                           "delete_total_mb", "delete_ratio", "commits_per_hour",
                           "oldest_snapshot_age_days", "manifest_total_size_mb", "manifest_avg_entries",
                           "partition_skew", "metadata_log_size_mb", "freshness_hours"):
                    try:
                        row.append(float(val) if val is not None else None)
                    except (ValueError, TypeError):
                        row.append(None)
                elif col in ("latest_n_files", "latest_small_files", "data_files",
                             "eq_delete_files", "pos_delete_files", "delete_files",
                             "snapshots_24h", "snapshot_count", "total_snapshots",
                             "manifest_count", "manifest_entry_count",
                             "partition_count", "unpartitioned_file_count",
                             "files_per_partition_max", "orphan_files_estimated",
                             "statistics_files", "target_mb"):
                    try:
                        row.append(int(float(val)) if val is not None else None)
                    except (ValueError, TypeError):
                        row.append(None)
                else:
                    row.append(str(val) if val is not None else None)
        rows.append(row)

    try:
        client = clickhouse_connect.get_client(
            host=CLICKHOUSE["host"],
            port=CLICKHOUSE["port"],
            username=CLICKHOUSE["username"] or None,
            password=CLICKHOUSE["password"] or None,
        )

        client.insert(
            CLICKHOUSE_HEALTH_TABLE,
            rows,
            column_names=CLICKHOUSE_COLUMNS,
        )

        return len(rows), None

    except Exception as e:
        return 0, str(e)


def insert_single_health_to_clickhouse(stats):
    """Insert a single health metrics row into ClickHouse.

    Returns (success, error).
    """
    count, err = insert_health_to_clickhouse([stats])
    if err:
        return False, err
    return count > 0, None
