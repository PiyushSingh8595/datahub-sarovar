# datahub-lakehouse-adapter

Connects Sarovar to DataHub's Lakehouse Operations pages. DataHub's gateway sends each page request
here. The adapter checks the caller with DataHub, reads Sarovar's HTTP API and returns the page's data.

To run it together with DataHub on one computer, use `scripts/lakehouse/stack.py`. See
[Lakehouse Operations](../../docs/architecture/lakehouse-operations.md) for both setups.

## Run it next to an existing DataHub

It needs Python 3.11 or later.

```bash
pip install ./packages/datahub-lakehouse-adapter
export SAROVAR_URL=https://sarovar.example.com
export DATAHUB_GMS_URL=http://localhost:8080
export DATAHUB_SYSTEM_CLIENT_SECRET=...  # the same value as in GMS
python -m datahub_lakehouse_adapter
```

The first start creates a certificate for `localhost` in the `tls` folder. Then configure the DataHub
frontend:

1. Set `LAKEHOUSE_ADAPTER_URL=https://localhost:9443/`.
2. Add `tls/adapter.crt` to the Java trust store that the frontend uses.

If the frontend runs on another computer, put your own `adapter.crt` and `adapter.key` in the `tls`
folder, and set `LAKEHOUSE_ADAPTER_HOST`.

`GET /health` reports whether the adapter can reach Sarovar.

## Settings

| Environment variable           | Default                 | Meaning                                                                                         |
| ------------------------------ | ----------------------- | ----------------------------------------------------------------------------------------------- |
| `SAROVAR_URL`                  | required                | Sarovar's address                                                                               |
| `SAROVAR_CA_FILE`              |                         | Full path of a PEM file with the certificate authority of `SAROVAR_URL`, if it is a private one |
| `SAROVAR_TIMEZONE`             | this computer's         | Time zone of Sarovar and its collector, for example `Europe/Paris`                              |
| `SAROVAR_STREAMING_CATALOGS`   |                         | Catalogs that hold streaming tables, separated by commas                                        |
| `DATAHUB_GMS_URL`              | `http://localhost:8080` | Address of DataHub's GMS                                                                        |
| `DATAHUB_SYSTEM_CLIENT_ID`     | `__datahub_system`      | Must match GMS                                                                                  |
| `DATAHUB_SYSTEM_CLIENT_SECRET` | required                | Must match GMS. Not needed if `LAKEHOUSE_REGISTER_TABLES` is `false`                            |
| `LAKEHOUSE_REGISTER_TABLES`    | `true`                  | Add Sarovar's tables to DataHub as Iceberg datasets when they are missing                       |
| `LAKEHOUSE_DATASET_ENV`        | `PROD`                  | Environment (fabric) of the Iceberg datasets                                                    |
| `LAKEHOUSE_ADAPTER_HOST`       | `127.0.0.1`             | Address to listen on                                                                            |
| `LAKEHOUSE_ADAPTER_PORT`       | `9443`                  | Port to listen on                                                                               |
| `LAKEHOUSE_ADAPTER_TLS_DIR`    | `tls`                   | Folder with `adapter.crt` and `adapter.key`                                                     |

## What it does and does not do

- A page shows only the datasets that the caller may see in DataHub. If Sarovar reports tables that are
  not there, the page says how many it leaves out. In the list of tables that are used together, tables that
  DataHub doesn't know keep their names.
- The Users page needs the privilege to manage users, because it shows what each person runs. So does
  Sarovar's AI answer about queries, which can name people.
- Sarovar finds queries by the table's short name. Queries on tables with similar names can be included.
- It shows "Unavailable" for what Sarovar's collector doesn't measure, although Sarovar stores a 0 for it.
- DataHub tokens never go to Sarovar, and Sarovar's error messages never go to the browser.
- Policies are read-only. Sarovar accepts changes only from its own signed-in users, so change them in
  Sarovar.
- It registers names and containers, not columns. Run an Iceberg ingestion to add columns. It never changes
  what DataHub already has.

## Develop

```bash
./gradlew :packages:datahub-lakehouse-adapter:lint :packages:datahub-lakehouse-adapter:testQuick
```

The tests use small stand-ins for Sarovar and DataHub, so they need neither.
