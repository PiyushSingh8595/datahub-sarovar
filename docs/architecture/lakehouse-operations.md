---
title: Lakehouse Operations
---

# Lakehouse Operations

Lakehouse Operations adds eleven operational views to DataHub and an Operations tab to eligible dataset profiles. It was developed on DataHub `1.10.0rc1-SNAPSHOT` at commit `c8e743ad59e6501a89cfc93cf62b19f30ab8c817`. The local GMS configuration reported release tag `v1.10.0rc1` at that commit.

## Architecture

| Layer | Responsibility |
| --- | --- |
| DataHub React | Operations navigation, live Iceberg catalog, metric and evidence rendering, filters, server pagination, policy editor and analysis panel |
| DataHub frontend (Play) | Signed-in session, fixed gateway routes, request validation, caller token delegation, bounded operations requests |
| DataHub GMS | Dataset identity, schema, ownership, domains, tags, glossary, structured properties, lineage, data contracts, assertions and incidents |
| Operations adapter | Validate the caller through authenticated GMS, authorize each operation, resolve physical table identity and translate records from actual Sarovar APIs |
| Sarovar and collection services | Airflow orchestration, Spark collection, ClickHouse telemetry, MySQL configuration, Iceberg observations and maintenance history, GLM explanations |

The DataHub catalog requests use the existing GraphQL client against GMS. Operations requests use the same origin and existing DataHub session. Play sends the session's GMS token to the configured private HTTPS adapter. The adapter validates the token, matches the authenticated actor to the requested scope and filters data and aggregates by authorized datasets before returning results. React displays the verdict, unified status, score, and evidence supplied by the adapter.

The dataset tab opens on native Iceberg URNs or on Trino datasets with a fully enumerated, unique Iceberg sibling in the same environment. Register the relationship in DataHub only after verifying the physical table mapping. For connected operation, the adapter must resolve the catalog-qualified name and table UUID from the canonical Iceberg URN, account for environment and catalog identity, and reject ambiguous or stale mappings. Names alone are insufficient. Native Quality, Lineage and Incidents remain available on the profile.

## Feature completion

| Feature | State | Dependency or result |
| --- | --- | --- |
| Global navigation, dataset tab and Iceberg catalog | Implemented | Catalog search and pagination use DataHub GraphQL. Eligibility uses the dataset platform and explicit sibling metadata. |
| Global health dashboard and detailed dataset views | Partially implemented | Cards, charts, pagination, rule evidence and score breakdown render normalized responses. The adapter and historical observation schemas are pending verification. |
| Partition, snapshot, manifest and storage analytics | Partially implemented | Views support returned metric groups and partition coverage. Orphan counts display as estimates. |
| Query and user analytics | Integration-blocked | Views distinguish peak hourly volume and query-level resource scope. Connecting to the history and memory telemetry requires the Sarovar authorization and API contracts. |
| Policies and configuration | Partially implemented | Documented defaults, versioned editing and change history UI are available. Effective thresholds, the six policy definitions and change auditing require the adapter. |
| Custom assertions | Partially implemented | The collector hook maps all four outcomes and uses verified DataHub GraphQL mutations. Operational check selection and scheduling require the collector integration. |
| Native incidents | Partially implemented | Dataset context links to native incidents and renders links from associated insights. Incident creation, deduplication and resolution require the operational publisher. |
| GLM analysis | Integration-blocked | Evidence-only request, independent loading and error handling, sanitized Markdown and separate fact/cause/recommendation sections are implemented. Prompt assembly and the model call require the adapter. |
| Compaction and maintenance | Partially implemented | History, eligibility and recommendations render when supplied. Maintenance requests, approvals, execution and compaction configuration writes require verified backend workflows and distinct permissions. |
| CSV exports and future policy scopes | Pending source-code verification | Require documented authorization and API semantics, including row filtering for exports. |

## Operations API

This is the DataHub-facing adapter interface. Endpoint names and response types below are defined in this change. The Sarovar request and response schemas remain pending source verification. The documented `/api/tables/*`, `/api/query-metrics`, `/api/user-metrics`, `/api/settings/*` and `/api/glm/*` paths are discovery inputs for the translation layer.

### Browser and adapter requests

The browser sends JSON to `POST /api/lakehouse/:action` with the current DataHub session and `X-DataHub-Lakehouse: 1`. Play calls `POST {LAKEHOUSE_ADAPTER_URL}v1/authorize` with the caller's GMS bearer token, then `POST {LAKEHOUSE_ADAPTER_URL}v1/:action` with that same token and the validated input. No cookie or browser authorization header is forwarded. Redirects are rejected.

`authorize` accepts `{action, permission, actor, urn}`. Organization requests use an empty string for `urn`. Return HTTP 200 and the exact same scope only after authorizing the caller. Return 401 for an invalid token and 403 for denied access. Use authenticated GMS to resolve the token's actor and dataset permissions. Validate the token and authorization again where the adapter reads or changes data so a direct request or revoked grant cannot bypass access checks. The gate protects reads, including analysis, as well as writes. Preserve the caller identity in the audit trail.

| Action | Scope | Permission |
| --- | --- | --- |
| `overview`, `tables`, `insights` | Organization | `viewMetrics.organization` |
| `health`, `files` | Dataset | `viewMetrics.dataset` |
| `partitions`, `snapshots`, `manifests`, `storage` | Both | `viewMetrics` with scope suffix |
| `queries`, `users`, `maintenance` | Both | `viewQueries`, `viewUsers`, `viewMaintenance` with scope suffix |
| `policies` | Organization | `viewPolicies.organization` |
| `save-policy` | Organization | `editPolicies` |
| `analysis` | Dataset | `analyze.<topic>` plus access to the evidence used |

Read requests contain `offset`, `limit: 20`, and `filters`, with optional canonical `urn`, `sort`, `descending` and partition `scope` (`latest` or `lastTen`). Filters are strings and include search, catalog, schema, domain, owner, environment, workload, status, score bounds and date bounds. Apply filters and authorization before computing totals, then sort deterministically before pagination. Validate field values and use parameterized backend queries.

Return HTTP 200 with the exact dataset `urn` for dataset responses or omit it for organization responses. Reports include `rows` and `total` and can include `summary`, `coverage`, `collected`, `charts`, `evidence` and `policies`. Supported metric, chart and evidence keys are in `metrics.ts`. Use ISO 8601 timestamps, byte counts, milliseconds and percent points. Use null or omit unavailable measurements. Keep metric groups bounded. A chart row uses `label` or `observed` for its axis label and can carry a canonical `urn` for drill-down. Include evaluated rules and suppression signals verbatim from the evaluator.

`save-policy` accepts `{kind, id, version, active, values}`. Return `{saved:true}` after a successful authorized and audited update. Validate the entire write against the effective version, parameters, units and thresholds. Return 409 for version conflicts and 422 for invalid values. Policy definitions include `id`, `kind`, `version`, `active`, `editable`, `parameters` and optional `updated`, `updatedBy` and `description`. The UI only enables edits when `editable` is true. It sends finite numbers keyed by backend-issued parameter identifiers.

`analysis` accepts only `{urn, topic}`. Construct prompts in the adapter from authorized evidence, redact sensitive SQL literals and credentials and return `{urn, facts, causes, recommendations}` as separate Markdown strings. A model result never triggers an operation. Query/user telemetry also requires purpose-specific authorization. The frontend accepts known measurement keys and does not render raw SQL. The gateway caps response bodies at 2 MB and uses separate bounds for authorization, operations reads and AI requests.

## Build, deploy and rollback

Build the web bundle and Play service together with JDK 25 and the repository Gradle wrapper.

```bash
./gradlew :datahub-web-react:yarnBuild :datahub-frontend:stage
```

Deploy that frontend using the existing DataHub frontend pipeline. Configure `LAKEHOUSE_ADAPTER_URL` on Play against a private trusted HTTPS URL ending in a slash. Leave it unset for a catalog-only preview. Enable GMS authentication and set up WSO2 through the existing DataHub OIDC settings. A typical deployment supplies `METADATA_SERVICE_AUTH_ENABLED=true`, `AUTH_OIDC_ENABLED=true`, `AUTH_OIDC_DISCOVERY_URI`, `AUTH_OIDC_CLIENT_ID`, `AUTH_OIDC_CLIENT_SECRET`, and `AUTH_OIDC_BASE_URL`. Manage secrets through the deployment's secret store. Disable JAAS with `AUTH_JAAS_ENABLED=false` when WSO2 is the only login method. Use real GMS session tokens in the connected deployment. The Vite-only local preview does not run the Play gateway.

To suspend integration traffic, remove `LAKEHOUSE_ADAPTER_URL` and restart Play. To remove the feature from the UI, redeploy the previous frontend build. There is no DataHub schema migration. Roll back the collector integration independently. Previously published assertions and incidents retain their normal DataHub lifecycle.

## Files and upgrades

| Location | Change |
| --- | --- |
| `datahub-web-react/src/app/lakehouse/` | New feature pages, dataset operations, typed adapter client, eligibility, metric presentation, policy editing and tests |
| `datahub-web-react/src/app/SearchRoutes.tsx` and `src/conf/Global.ts` | Lazy authenticated route registration |
| `datahub-web-react/src/app/homeV2/layout/NavLinksMenu.tsx` and `navBarRedesign/NavSidebar.tsx` | Entry points in both native navigation layouts |
| `datahub-web-react/src/app/entityV2/dataset/DatasetEntity.tsx` and `src/app/entityV2/shared/constants.ts` | Dataset tab registration with its own route |
| `datahub-frontend/app/controllers/LakehouseController.java`, `test/controllers/LakehouseControllerTest.java`, `conf/routes` and `conf/application.conf` | Session-aware gateway, authorization checks, tests and private endpoint configuration |
| `scripts/lakehouse/publishCheck.mjs` and `publishCheck.test.mjs` | Collector-side hook and tests for publishing selected checks to DataHub |
| `docs/architecture/lakehouse-operations.md` and `docs-website/sidebars.js` | Design, integration contract, deployment and documentation navigation |

During upstream upgrades, verify both navigation entry points, the dataset profile's tab registration and sibling resolution, the Play session contract and the three native GraphQL mutations `upsertCustomAssertion`, `reportAssertionResult`, and `raiseIncident`. Run tests against both a disconnected frontend and an authenticated adapter with allowed and denied dataset scopes.

## Verification

The local GMS schema exposes the assertion and incident mutations, with SUCCESS, FAILURE, ERROR and INIT assertion results. Chrome verified all eleven global pages behind the existing DataHub session. Browser-only labeled data verified drill-down from a critical finding to the dataset URL. The catalog contained no Iceberg datasets at the time of the preview. On the original DataHub revision, Vitest passed nine Lakehouse tests and the existing dataset profile regression test. The collector hook passed two tests. Live Sarovar contracts and WSO2 sign-in remain unverified in this checkout.

The Play source and tests were formatted with Spotless. Gradle compiled Play and passed all six gateway tests, including denial of a mismatched grant and rejection of a response for a different dataset. The production web bundle and Play staging build passed using the installed frontend dependencies and generated GraphQL types. An earlier repository-wide TypeScript run exhausted its bounded Node heap, and the lint retry was interrupted when Docker stopped responding.
