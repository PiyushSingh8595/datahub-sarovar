import clickhouse_connect
from api.connections import CLICKHOUSE_READ
c = clickhouse_connect.get_client(host=CLICKHOUSE_READ["host"], port=CLICKHOUSE_READ["port"])
c.command("DROP TABLE IF EXISTS default.table_health_metrics")
print("Dropped table_health_metrics from proxy ClickHouse")

# Verify it's gone
result = c.query("SHOW TABLES FROM default LIKE 'table_health%'")
print(f"Remaining matching tables: {result.result_rows}")
