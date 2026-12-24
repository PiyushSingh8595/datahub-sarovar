"""Test ClickHouse connection and create the table."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import clickhouse_connect
from api.connections import CLICKHOUSE_READ
from clickhouse_create_table import CREATE_TABLE_SQL

# Connect to proxy (local dev)
print(f"Connecting to ClickHouse proxy: {CLICKHOUSE_READ['host']}:{CLICKHOUSE_READ['port']} ...")
client = clickhouse_connect.get_client(host=CLICKHOUSE_READ["host"], port=CLICKHOUSE_READ["port"])

# Test connection
result = client.query("SELECT 1")
print(f"Connection OK: SELECT 1 = {result.result_rows[0][0]}")

# List existing tables
result = client.query("SHOW TABLES FROM default")
tables = [r[0] for r in result.result_rows]
print(f"\nExisting tables in default: {len(tables)}")
for t in sorted(tables):
    print(f"  - {t}")

# Check if table_health_metrics already exists
if "table_health_metrics" in tables:
    print("\n⚠️  table_health_metrics already exists!")
    result = client.query("SELECT count() FROM default.table_health_metrics")
    print(f"   Row count: {result.result_rows[0][0]}")
else:
    print("\nCreating table_health_metrics ...")
    client.command(CREATE_TABLE_SQL)
    print("✅ Table created!")

    # Verify
    result = client.query("SELECT count() FROM default.table_health_metrics")
    print(f"   Row count: {result.result_rows[0][0]}")

# Show create table
result = client.query("SHOW CREATE TABLE default.table_health_metrics")
print(f"\nCreate table statement:")
print(result.result_rows[0][0][:500])
