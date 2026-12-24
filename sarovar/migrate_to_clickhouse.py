"""
Migration script: Pull all data from Iceberg (Trino) table_health_metrics
and insert into ClickHouse default.table_health_metrics.

Usage:
    python migrate_to_clickhouse.py

This reads ALL rows from Trino and batch-inserts them into ClickHouse.
Safe to run multiple times — ClickHouse ReplacingMergeTree deduplicates by
(full_table_name, check_date) on merge.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from trino.dbapi import connect as trino_connect
import clickhouse_connect

from api.connections import TRINO, TRINO_HEALTH_TABLE, CLICKHOUSE, CLICKHOUSE_HEALTH_TABLE


# ── Column order (must match ClickHouse table definition) ──
COLUMNS = [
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


def fetch_all_from_trino():
    """Fetch all rows from Iceberg table_health_metrics."""
    print(f"[1/3] Connecting to Trino: {TRINO['host']}:{TRINO['port']} (user={TRINO['user']})")
    conn = trino_connect(
        host=TRINO["host"],
        port=TRINO["port"],
        user=TRINO["user"],
    )
    cur = conn.cursor()

    col_list = ", ".join(COLUMNS)
    sql = f"SELECT {col_list} FROM {TRINO_HEALTH_TABLE} ORDER BY full_table_name, check_date"
    print(f"[2/3] Fetching data from {TRINO_HEALTH_TABLE}...")
    print(f"      Query: {sql[:120]}...")

    cur.execute(sql)
    rows = cur.fetchall()
    col_names = [d[0] for d in cur.description]
    conn.close()

    print(f"      Fetched {len(rows)} rows, {len(col_names)} columns")
    return rows, col_names


def insert_into_clickhouse(rows, col_names):
    """Batch insert rows into ClickHouse."""
    print(f"[3/3] Connecting to ClickHouse: {CLICKHOUSE['host']}:{CLICKHOUSE['port']}")
    client = clickhouse_connect.get_client(
        host=CLICKHOUSE["host"],
        port=CLICKHOUSE["port"],
        username=CLICKHOUSE["username"] or None,
        password=CLICKHOUSE["password"] or None,
    )

    # Verify table exists
    result = client.query("SELECT count() FROM default.table_health_metrics")
    existing_count = result.result_rows[0][0]
    print(f"      Existing rows in ClickHouse: {existing_count}")

    # Map Trino columns to ClickHouse columns (same order)
    # Trino returns column names; we need to ensure order matches COLUMNS
    col_index_map = {name: idx for idx, name in enumerate(col_names)}

    # Transform rows: handle None values, convert to list in COLUMNS order
    batch_size = 500
    total_inserted = 0

    for i in range(0, len(rows), batch_size):
        batch = rows[i:i + batch_size]
        transformed = []
        for row in batch:
            new_row = []
            for col in COLUMNS:
                idx = col_index_map.get(col)
                val = row[idx] if idx is not None and idx < len(row) else None
                # Convert None to appropriate defaults
                if val is None:
                    new_row.append(None)
                elif isinstance(val, (int, float, str, bool)):
                    new_row.append(val)
                else:
                    # datetime, date, etc. — convert to string
                    new_row.append(str(val))
            transformed.append(new_row)

        client.insert(
            CLICKHOUSE_HEALTH_TABLE,
            transformed,
            column_names=COLUMNS,
        )
        total_inserted += len(batch)
        print(f"      Inserted batch {i // batch_size + 1}: {len(batch)} rows (total: {total_inserted}/{len(rows)})")

    # Final count
    result = client.query("SELECT count() FROM default.table_health_metrics")
    final_count = result.result_rows[0][0]
    print(f"\n✅ Migration complete!")
    print(f"   Trino rows:     {len(rows)}")
    print(f"   ClickHouse rows: {final_count} (before merge dedup)")

    # Count distinct tables
    result = client.query(f"SELECT uniqExact(full_table_name) FROM {CLICKHOUSE_HEALTH_TABLE}")
    table_count = result.result_rows[0][0]
    print(f"   Distinct tables: {table_count}")

    # Date range
    result = client.query(f"SELECT min(check_date), max(check_date) FROM {CLICKHOUSE_HEALTH_TABLE}")
    min_date, max_date = result.result_rows[0]
    print(f"   Date range: {min_date} to {max_date}")


def main():
    print("=" * 70)
    print("Sarovar — Iceberg → ClickHouse Migration")
    print("=" * 70)

    # Step 1-2: Fetch from Trino
    rows, col_names = fetch_all_from_trino()

    if not rows:
        print("No data found in Iceberg table. Nothing to migrate.")
        return

    # Step 3: Insert into ClickHouse
    insert_into_clickhouse(rows, col_names)


if __name__ == "__main__":
    main()
