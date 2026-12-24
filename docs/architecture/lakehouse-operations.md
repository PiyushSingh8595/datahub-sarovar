---
title: Lakehouse Operations
---

# Lakehouse Operations

Lakehouse Operations adds eleven operational views to DataHub and an Operations tab to eligible dataset profiles. It was developed on DataHub `1.10.0rc1-SNAPSHOT` at commit `c8e743ad59e6501a89cfc93cf62b19f30ab8c817`. The local GMS configuration reported release tag `v1.10.0rc1` at that commit.

## Architecture

| Layer                           | Responsibility                                                                                                                                          |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| DataHub React                   | Operations navigation, live Iceberg catalog, metric and evidence rendering, filters, server pagination, policy editor and analysis panel                |
| DataHub frontend (Play)         | Signed-in session, fixed gateway routes, request validation, caller token delegation, bounded operations requests                                       |
| DataHub GMS                     | Dataset identity, schema, ownership, domains, tags, glossary, structured properties, lineage, data contracts, assertions and incidents                  |
| Operations adapter              | Validate the caller through authenticated GMS, authorize each operation, resolve physical table identity and translate records from actual Sarovar APIs |
| Sarovar and collection services | Airflow orchestration, Spark collection, ClickHouse telemetry, MySQL configuration, Iceberg observations and maintenance history, GLM explanations      |

The DataHub catalog requests use the existing GraphQL client against GMS. Operations requests use the same origin and existing DataHub session. Play sends the session's GMS token to the configured private HTTPS adapter. The adapter validates the token, matches the authenticated actor to the requested scope and filters data and aggregates by authorized datasets before returning results. React displays the verdict, unified status, score, and evidence supplied by the adapter.

The dataset tab opens on native Iceberg URNs or on Trino datasets with a fully enumerated, unique Iceberg sibling in the same environment. Register the relationship in DataHub only after verifying the physical table mapping. For connected operation, the adapter must resolve the catalog-qualified name and table UUID from the canonical Iceberg URN, account for environment and catalog identity, and reject ambiguous or stale mappings. Names alone are insufficient. Native Quality, Lineage and Incidents remain available on the profile.

## Feature completion

| Feature                                             | State                            | Dependency or result                                                                                                                                                                                                                          |
| --------------------------------------------------- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Global navigation, dataset tab and Iceberg catalog  | Implemented                      | Catalog search and pagination use DataHub GraphQL. Eligibility uses the dataset platform and explicit sibling metadata.                                                                                                                       |
| Global health dashboard and detailed dataset views  | Partially implemented            | The adapter translates Sarovar's latest health run and seven-day history. Sarovar does not report score weights, table UUIDs or criticality.                                                                                                  |
| Partition, snapshot, manifest and storage analytics | Partially implemented            | Views support returned metric groups and partition coverage. Orphan counts display as estimates.                                                                                                                                              |
| Query and user analytics                            | Implemented                      | Sarovar reports them for one table at a time, so the organization pages need filters that select one table. User analytics needs the privilege to manage users.                                                                               |
| Policies and configuration                          | Partially implemented            | Sarovar's thresholds, rules and change history are shown read-only. Sarovar accepts changes only from its own signed-in users.                                                                                                                |
| Custom assertions                                   | Partially implemented            | The collector hook maps all four outcomes and uses verified DataHub GraphQL mutations. Operational check selection and scheduling require the collector integration.                                                                          |
| Native incidents                                    | Partially implemented            | Dataset context links to native incidents and renders links from associated insights. Incident creation, deduplication and resolution require the operational publisher.                                                                      |
| GLM analysis                                        | Implemented                      | Sarovar builds the prompt and calls the model for health, query and user topics. The adapter states facts and next steps from the evaluated rules, and answers the other topics from them alone.                                              |
| Compaction and maintenance                          | Partially implemented            | Compaction configuration and recommendations are shown. Sarovar does not record maintenance jobs. Maintenance requests, approvals, execution and compaction configuration writes require verified backend workflows and distinct permissions. |
| CSV exports and future policy scopes                | Pending source-code verification | Require documented authorization and API semantics, including row filtering for exports.                                                                                                                                                      |

## Operations API

This is the DataHub-facing adapter interface. Endpoint names and response types below are defined in this change. `packages/datahub-lakehouse-adapter` implements it on top of Sarovar's `/api/tables/*`, `/api/query-metrics`, `/api/user-metrics`, `/api/settings/*` and `/api/glm/*`.

### Browser and adapter requests

The browser sends JSON to `POST /api/lakehouse/:action` with the current DataHub session and `X-DataHub-Lakehouse: 1`. Play calls `POST {LAKEHOUSE_ADAPTER_URL}v1/authorize` with the caller's GMS bearer token, then `POST {LAKEHOUSE_ADAPTER_URL}v1/:action` with that same token and the validated input. No cookie or browser authorization header is forwarded. Redirects are rejected.

`authorize` accepts `{action, permission, actor, urn}`. Organization requests use an empty string for `urn`. Return HTTP 200 and the exact same scope only after authorizing the caller. Return 401 for an invalid token and 403 for denied access. Use authenticated GMS to resolve the token's actor and dataset permissions. Validate the token and authorization again where the adapter reads or changes data so a direct request or revoked grant cannot bypass access checks. The gate protects reads, including analysis, as well as writes. Preserve the caller identity in the audit trail.

| Action                                            | Scope        | Permission                                                      |
| ------------------------------------------------- | ------------ | --------------------------------------------------------------- |
| `overview`, `tables`, `insights`                  | Organization | `viewMetrics.organization`                                      |
| `health`, `files`                                 | Dataset      | `viewMetrics.dataset`                                           |
| `partitions`, `snapshots`, `manifests`, `storage` | Both         | `viewMetrics` with scope suffix                                 |
| `queries`, `users`, `maintenance`                 | Both         | `viewQueries`, `viewUsers`, `viewMaintenance` with scope suffix |
| `policies`                                        | Organization | `viewPolicies.organization`                                     |
| `save-policy`                                     | Organization | `editPolicies`                                                  |
| `analysis`                                        | Dataset      | `analyze.<topic>` plus access to the evidence used              |

Read requests contain `offset`, `limit: 20`, and `filters`, with optional canonical `urn`, `sort`, `descending` and partition `scope` (`latest` or `lastTen`). Filters are strings and include search, catalog, schema, domain, owner, environment, workload, status, score bounds and date bounds. Apply filters and authorization before computing totals, then sort deterministically before pagination. Validate field values and use parameterized backend queries.

Return HTTP 200 with the exact dataset `urn` for dataset responses or omit it for organization responses. Reports include `rows` and `total` and can include `summary`, `coverage`, `collected`, `charts`, `evidence` and `policies`. Supported metric, chart and evidence keys are in `metrics.ts`. Use ISO 8601 timestamps, byte counts, milliseconds and percent points. Use null or omit unavailable measurements. Keep metric groups bounded. A chart row uses `label` or `observed` for its axis label and can carry a canonical `urn` for drill-down. Include evaluated rules and suppression signals verbatim from the evaluator.

`save-policy` accepts `{kind, id, version, active, values}`. Return `{saved:true}` after a successful authorized and audited update. Validate the entire write against the effective version, parameters, units and thresholds. Return 409 for version conflicts and 422 for invalid values. Policy definitions include `id`, `kind`, `version`, `active`, `editable`, `parameters` and optional `updated`, `updatedBy` and `description`. The UI only enables edits when `editable` is true. It sends finite numbers keyed by backend-issued parameter identifiers.

`analysis` accepts only `{urn, topic}`. Construct prompts in the adapter from authorized evidence, redact sensitive SQL literals and credentials and return `{urn, facts, causes, recommendations}` as separate Markdown strings. A model result never triggers an operation. Query/user telemetry also requires purpose-specific authorization. The frontend accepts known measurement keys and does not render raw SQL. The gateway caps response bodies at 2 MB and uses separate bounds for authorization, operations reads and AI requests.

## Run DataHub with Sarovar on one computer

`scripts/lakehouse/stack.py` builds DataHub from this source code and starts it together with the adapter and the
Sarovar in `sarovar/`. It needs no Docker, database or message broker of its own. It suits a trial or a small team's own
computer, not a production deployment: it keeps DataHub's data in local files, and accepts connections from the same
computer only.

### Requirements

- JDK 25, with `JAVA_HOME` set to its folder
- Python 3.11 or 3.12, which Sarovar's packages need. On Debian and Ubuntu, also install `python3-venv`. On Linux, the
  command is usually `python3`
- Git, and a Git clone of this repository
- 16 GB of memory
- A connection to Sarovar's ClickHouse, MySQL and Trino servers, and to its AI server for the analysis. Enter their
  addresses as described below. On Windows, `Test-NetConnection <host> -Port <port>` checks one
- For the first build, access to the download sites below

The build downloads from these sites, some of which redirect to others:

| For             | Sites                                                           |
| --------------- | --------------------------------------------------------------- |
| Gradle          | `services.gradle.org`, `plugins.gradle.org`                     |
| Java libraries  | `repo1.maven.org`, `packages.confluent.io`, `linkedin.jfrog.io` |
| Web application | `nodejs.org`, `registry.npmjs.org`, `registry.yarnpkg.com`      |
| Python packages | `pypi.org`, `files.pythonhosted.org`                            |

Behind a proxy, configure it for Gradle, Yarn and pip. If the proxy uses its own certificate authority, add it to the JDK's
trust store, and set `NODE_EXTRA_CA_CERTS` and `PIP_CERT` to its file. Sarovar itself never uses the proxy. The `datahub.dependencies` properties in
`gradle.properties` set mirrors, except for Gradle itself and its plugins.

On Windows, also use these clone options, and keep the clone on the same drive as Gradle's cache (`GRADLE_USER_HOME`, by
default `.gradle` in your user folder):

```powershell
git clone -c core.longpaths=true -c core.autocrlf=false <repository>
```

### Start

Copy `sarovar/config.example.yaml` to `sarovar/config.local.yaml` and fill in the addresses, user names and table names
of your own servers. Git ignores that copy. Never add it to a public repository. Then run:

```shell
python scripts/lakehouse/stack.py
```

1. This builds DataHub and starts it together with the Sarovar in `sarovar/`. The first build takes a while. When it prints
   the address, open it and sign in as `datahub` with the password `Uidai@12345`. Everyone who can read this repository knows
   it, so change it in `user.props` in `.datahub/lakehouse` in your user folder if others use the computer too.
2. The first run also creates `lakehouse.env` in that folder. Add Sarovar's passwords there, not in
   the clone.
   Set `SAROVAR_URL` instead to use a Sarovar that already runs somewhere that this computer can reach.
3. Press Ctrl+C and run the command again to use the new settings.

Press Ctrl+C to stop. Later starts are faster with `--skip-build`, which you can use until the source code changes.

| Option           | Use                                                  |
| ---------------- | ---------------------------------------------------- |
| `--port 9003`    | Another port for DataHub, if 9002 is taken           |
| `--port-base`    | Another port for GMS, instead of 8090                |
| `--adapter-port` | Another port for the adapter, instead of 9443        |
| `--sarovar-port` | Another port for Sarovar, instead of 3000. See below |
| `--data-dir`     | Another folder for settings, data and logs           |
| `--skip-build`   | Start what is already built                          |
| `--fresh`        | Delete DataHub's data first. Settings stay           |

To open DataHub from your own computer when it runs on a server, forward the port, for example with
`ssh -L 9002:localhost:9002 <server>`. Start it there in `tmux` or with `nohup`, because it stops when its terminal closes.
Other people with an account on that server can read the Sarovar that this starts, and its SSO client secret, without
signing in.

Sarovar's own pages are at `http://localhost:3000`. DataHub's pages need no sign-in there.
Signing in needs `SAROVAR_SSO_CLIENT_SECRET` and the `sso` settings in `config.local.yaml`. Sarovar must also reach the SSO
server, because it refuses tokens that it can't check. With `--sarovar-port`, it also needs `SAROVAR_SSO_REDIRECT` and `SAROVAR_SSO_LOGOUT` with the new port, and the SSO
server must allow that address.

If you move the clone on Windows, start once without `--skip-build`.

### Check the first live results

The adapter was tested with sample data behind Sarovar's real API code, not with its live databases. Compare a few tables with
the pages of a Sarovar that you already use:

- **Last evaluated** should be the start of the collector's run. If it is some hours off, set `SAROVAR_TIMEZONE`.
- Data size and file counts should match.
- The last ten partitions show only what the collector stored. The page says for how many tables it stored none.

### If something does not work

- Logs are in `stack/logs` in the data folder. `gms-0-adapter.log` names the reason when Sarovar cannot be reached.
  `gms-0-sarovar.log` has Sarovar's own errors, such as a wrong password or a database that it cannot reach.
- `https://localhost:9443/health` reports the adapter's connection to Sarovar.
- "Port ... is in use": use the port options above. An earlier run that was killed can also still hold the port.

## Build, deploy and rollback

Build the web bundle and Play service together with JDK 25 and the repository Gradle wrapper.

```bash
./gradlew :datahub-web-react:yarnBuild :datahub-frontend:stage
```

Deploy that frontend using the existing DataHub frontend pipeline. Configure `LAKEHOUSE_ADAPTER_URL` on Play against a private trusted HTTPS URL ending in a slash. Leave it unset for a catalog-only preview. Enable GMS authentication and set up WSO2 through the existing DataHub OIDC settings. A typical deployment supplies `METADATA_SERVICE_AUTH_ENABLED=true`, `AUTH_OIDC_ENABLED=true`, `AUTH_OIDC_DISCOVERY_URI`, `AUTH_OIDC_CLIENT_ID`, `AUTH_OIDC_CLIENT_SECRET`, and `AUTH_OIDC_BASE_URL`. Manage secrets through the deployment's secret store. Disable JAAS with `AUTH_JAAS_ENABLED=false` when WSO2 is the only login method. Use real GMS session tokens in the connected deployment. The Vite-only local preview does not run the Play gateway.

To suspend integration traffic, remove `LAKEHOUSE_ADAPTER_URL` and restart Play. To remove the feature from the UI, redeploy the previous frontend build. There is no DataHub schema migration. Roll back the collector integration independently. Previously published assertions and incidents retain their normal DataHub lifecycle.

## Files and upgrades

| Location                                                                                                                                                | Change                                                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `sarovar/`                                                                                                                                              | Sarovar's source code: its API, its web pages and its table scripts                                                     |
| `packages/datahub-lakehouse-adapter/`                                                                                                                   | Adapter between the gateway and Sarovar, with tests and its settings                                                    |
| `scripts/lakehouse/stack.py`, `lakehouse_services.py` and `env/extensions/lakehouse/`                                                                   | Local stack with the adapter, the frontend and Sarovar                                                                  |
| `gradle/schema/windows-codegen.gradle` and `metadata-service/gms-lite/bin/_processes.py`                                                                | Build and run on Windows                                                                                                |
| `datahub-web-react/src/app/lakehouse/`                                                                                                                  | New feature pages, dataset operations, typed adapter client, eligibility, metric presentation, policy editing and tests |
| `datahub-web-react/src/app/SearchRoutes.tsx` and `src/conf/Global.ts`                                                                                   | Lazy authenticated route registration                                                                                   |
| `datahub-web-react/src/app/homeV2/layout/NavLinksMenu.tsx` and `navBarRedesign/NavSidebar.tsx`                                                          | Entry points in both native navigation layouts                                                                          |
| `datahub-web-react/src/app/entityV2/dataset/DatasetEntity.tsx` and `src/app/entityV2/shared/constants.ts`                                               | Dataset tab registration with its own route                                                                             |
| `datahub-frontend/app/controllers/LakehouseController.java`, `test/controllers/LakehouseControllerTest.java`, `conf/routes` and `conf/application.conf` | Session-aware gateway, authorization checks, tests and private endpoint configuration                                   |
| `scripts/lakehouse/publishCheck.mjs` and `publishCheck.test.mjs`                                                                                        | Collector-side hook and tests for publishing selected checks to DataHub                                                 |
| `docs/architecture/lakehouse-operations.md` and `docs-website/sidebars.js`                                                                              | Design, integration contract, deployment and documentation navigation                                                   |

This repository has no common history with DataHub's, so apply the difference between two DataHub versions to upgrade it. Leave
out `.github/workflows` and `.github/dependabot.yml`: DataHub's scheduled jobs would run here too, and fail.

During upstream upgrades, verify both navigation entry points, the dataset profile's tab registration and sibling resolution, the Play session contract and the three native GraphQL mutations `upsertCustomAssertion`, `reportAssertionResult`, and `raiseIncident`. Run tests against both a disconnected frontend and an authenticated adapter with allowed and denied dataset scopes.

## Verification

The local GMS schema exposes the assertion and incident mutations, with SUCCESS, FAILURE, ERROR and INIT assertion results. Chrome verified all eleven global pages behind the existing DataHub session. Browser-only labeled data verified drill-down from a critical finding to the dataset URL. The catalog contained no Iceberg datasets at the time of the preview. On the original DataHub revision, Vitest passed nine Lakehouse tests and the existing dataset profile regression test. The collector hook passed two tests. Live Sarovar contracts and WSO2 sign-in remain unverified in this checkout.

The adapter and `scripts/lakehouse/stack.py` were tested on Windows with a complete build from source, and with sample data behind Sarovar's real API code. All eleven pages and the dataset's Operations tab showed that data. The adapter's tests and the new tests of the local stack also pass on Linux, but the complete build was not run there.

The Play source and tests were formatted with Spotless. Gradle compiled Play and passed all six gateway tests, including denial of a mismatched grant and rejection of a response for a different dataset. The production web bundle and Play staging build passed using the installed frontend dependencies and generated GraphQL types. An earlier repository-wide TypeScript run exhausted its bounded Node heap, and the lint retry was interrupted when Docker stopped responding.
