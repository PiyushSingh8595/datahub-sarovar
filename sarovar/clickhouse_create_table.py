"""
Create the table_health_metrics table in ClickHouse.
Run this in Jupyter (connected to ClickHouse) or directly.

TTL: 30 days on checked_at column (old data auto-deleted)
Engine: ReplacingMergeTree (deduplicates by full_table_name + check_date on merge)
"""

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS default.table_health_metrics
(
    -- Identity
    run_id                  String,
    checked_at              DateTime64(6),
    check_date              Date,

    -- Table reference
    catalog_name            LowCardinality(String),
    schema_name             LowCardinality(String),
    table_name              String,
    full_table_name         String,

    -- Health verdict
    health                  LowCardinality(String),
    data_health             LowCardinality(String),
    delete_health           LowCardinality(String),
    snapshot_health         LowCardinality(String),
    status                  LowCardinality(String),
    severity                LowCardinality(String),
    severity_score          Float64,
    health_score            Float64,
    health_message          String,

    -- Previous health (for change tracking)
    previous_health         LowCardinality(String),
    status_changed_at       DateTime64(6),

    -- Latest partition details
    latest_partition        String,
    latest_n_files          UInt32,
    latest_avg_mb           Float64,
    latest_min_mb           Float64,
    latest_max_mb           Float64,
    latest_small_files      UInt32,
    latest_pct_small        Float64,

    -- Data files
    data_files              UInt32,
    data_total_gb           Float64,
    data_avg_mb             Float64,

    -- Delete files
    eq_delete_files         UInt32,
    pos_delete_files        UInt32,
    delete_files            UInt32,
    delete_total_mb         Float64,
    delete_ratio            Float64,

    -- Snapshots
    snapshots_24h           UInt32,
    commits_per_hour        Float64,
    snapshot_count          UInt32,
    oldest_snapshot_age_days Float64,
    total_snapshots         UInt32,

    -- Manifests
    manifest_count          UInt32,
    manifest_total_size_mb  Float64,
    manifest_entry_count    UInt32,
    manifest_avg_entries    Float64,

    -- Partitions
    last_10_partitions      String,
    partition_count         UInt32,
    unpartitioned_file_count UInt32,
    partition_skew          Float64,
    files_per_partition_max UInt32,

    -- Orphan / metadata
    orphan_files_estimated  UInt32,
    statistics_files        UInt32,
    metadata_log_size_mb    Float64,

    -- Table metadata
    target_mb               UInt32,
    table_format            LowCardinality(String),
    table_type              LowCardinality(String),

    -- Issues & insights
    issues                  String,
    insight_ids             String,

    -- Freshness
    freshness_hours         Float64
)
ENGINE = ReplacingMergeTree(checked_at)
PARTITION BY toYYYYMM(check_date)
ORDER BY (full_table_name, check_date)
TTL checked_at + INTERVAL 30 DAY
SETTINGS index_granularity = 8192;
"""


# ── Run this in Jupyter ──
# import clickhouse_connect
# client = clickhouse_connect.get_client(host="localhost", port=8124)
# client.command(CREATE_TABLE_SQL)
# print("Table created successfully!")
#
# # Verify
# result = client.query("SHOW CREATE TABLE default.table_health_metrics")
# print(result.result_rows[0][0])
#
# # Check it exists
# result = client.query("SELECT count() FROM default.table_health_metrics")
# print(f"Row count: {result.result_rows[0][0]}")


if __name__ == "__main__":
    print("=== ClickHouse DDL for table_health_metrics ===")
    print()
    print("Run this in Jupyter (connected to ClickHouse):")
    print()
    print("import clickhouse_connect")
    print("client = clickhouse_connect.get_client(host='localhost', port=8124)")
    print("client.command('''")
    print(CREATE_TABLE_SQL.strip())
    print("''')")
    print("print('Table created!')")
