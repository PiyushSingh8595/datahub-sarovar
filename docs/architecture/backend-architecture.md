---
title: Backend Architecture
description: How DataHub models, writes, indexes, and serves metadata, with a guide to changing the backend.
---

# DataHub Backend Architecture

DataHub catalogs metadata about datasets, dashboards, jobs, and other assets. The Generalized Metadata Service (GMS) serves metadata by URN through GraphQL and REST APIs. It also supports discovery and lineage through indexes that are updated as metadata changes.

## High-level design

```text
Clients -------> GMS API layer -------> Entity service <------ PDL and entity registry
                  |                     |    |
                  |                     |    +--> Change logs --> Index update consumer
                  |                     v                                  |
                  |              Primary aspect store                      v
                  +-------------- Search and lineage reads -------> Search and graph indexes
```

- `metadata-models` and `entity-registry` define stored records, entity keys, supported aspects, and rules for extracting searchable fields and relationships. [Entity registry](../../metadata-models/src/main/resources/entity-registry.yml), [ConfigEntityRegistry](../../entity-registry/src/main/java/com/linkedin/metadata/models/registry/ConfigEntityRegistry.java)
- `metadata-service` assembles GMS, wires shared services, configures authentication, and serves HTTP endpoints. [GMSApplication](../../metadata-service/war/src/main/java/com/linkedin/gms/GMSApplication.java), [Application configuration](../../metadata-service/configuration/src/main/resources/application.yaml)
- `datahub-graphql-core` defines the GraphQL API, wires queries and mutations, batches entity loads, and maps stored aspects to API types. [GraphQL schema](../../datahub-graphql-core/src/main/resources/entity.graphql), [GmsGraphQLEngine](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/GmsGraphQLEngine.java)
- `metadata-io` applies shared write rules, reads and persists aspects, and implements search, graph, and time-series storage operations. [EntityServiceImpl](../../metadata-io/src/main/java/com/linkedin/metadata/entity/EntityServiceImpl.java), [UpdateIndicesService](../../metadata-io/src/main/java/com/linkedin/metadata/service/UpdateIndicesService.java)
- `metadata-jobs` processes queued metadata proposals and applies change logs to indexes. GMS can host the consumers or deployments can run dedicated jobs. [Proposal consumer](../../metadata-jobs/mce-consumer/src/main/java/com/linkedin/metadata/kafka/MetadataChangeProposalConsumer.java), [Index update hook](../../metadata-jobs/mae-consumer/src/main/java/com/linkedin/metadata/kafka/hook/UpdateIndicesHook.java)

## Metadata model

- An **entity** is a catalog object. Its **key aspect** defines its identity. A dataset URN such as `urn:li:dataset:(urn:li:dataPlatform:postgres,example.public.orders,PROD)` encodes the platform, name, and environment. [DatasetKey](../../metadata-models/src/main/pegasus/com/linkedin/metadata/key/DatasetKey.pdl)
- An **aspect** is a separately writable record. A dataset can have `datasetProperties`, `schemaMetadata`, `ownership`, and `upstreamLineage`. `@Aspect` names the record, and the registry lists the entities that support it. `@Searchable` defines indexed fields and `@Relationship` declares traversable edges. [Metadata model](../modeling/metadata-model.md), [Model annotations](../modeling/extending-the-metadata-model.md#metadata-annotations)
- **Versioned aspects** live in the primary store. The SQL implementation uses `metadata_aspect_v2`, keyed by URN, aspect, and version. Version `0` is the latest value. A **time-series aspect** such as `datasetProfile` carries a timestamp and is written to the time-series index through the change-log path. [SQL aspect storage](../../metadata-io/src/main/java/com/linkedin/metadata/entity/ebean/EbeanAspectV2.java), [DatasetProfile](../../metadata-models/src/main/pegasus/com/linkedin/dataset/DatasetProfile.pdl)

## Write and index a change

1. **Accept the request.** GraphQL at `/api/graphql`, OpenAPI under `/openapi/v3/entity`, and Rest.li under `/aspects` each establish the caller's request context. A write reaches the entity service as a **Metadata Change Proposal (MCP)** with an entity identity, a change type such as `UPSERT` or `PATCH`, and the target aspect and payload. [GraphQLController](../../metadata-service/graphql-servlet-impl/src/main/java/com/datahub/graphql/GraphQLController.java), [OpenAPI entity controller](../../metadata-service/openapi-servlet/src/main/java/io/datahubproject/openapi/v3/controller/EntityController.java), [Rest.li aspect resource](../../metadata-service/restli-servlet-impl/src/main/java/com/linkedin/metadata/resources/entity/AspectResource.java), [MCP schema](../../metadata-models/src/main/pegasus/com/linkedin/mxe/MetadataChangeProposal.pdl)
2. **Validate and persist.** For a synchronous versioned write, the entity service resolves the aspect through the registry, applies patches and hooks where applicable, and validates the proposed change before committing it. An asynchronous versioned write can return once the MCP is queued. The proposal consumer submits it for persistence. [Aspect batch implementation](../../metadata-io/metadata-io-api/src/main/java/com/linkedin/metadata/entity/ebean/batch/AspectsBatchImpl.java), [EntityServiceImpl](../../metadata-io/src/main/java/com/linkedin/metadata/entity/EntityServiceImpl.java)
3. **Apply projections.** A committed change typically produces a **Metadata Change Log (MCL)**. It can carry the previous aspect value so indexing can remove fields or edges that disappeared. The index update hook applies the change to search and graph projections. A versioned write can be visible by URN before the projections reflect it. Kafka is the default event transport. [MCL schema](../../metadata-models/src/main/pegasus/com/linkedin/mxe/MetadataChangeLog.pdl), [Serving architecture](metadata-serving.md)

## Read metadata

- **Read by URN.** For `dataset(urn: ...)`, the GraphQL DataLoader batches URNs. `DatasetType` requests the aspects needed by the selected fields via `JavaEntityClient`, and `DatasetMapper` assembles the GraphQL response. [DatasetType](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/types/dataset/DatasetType.java), [DatasetMapper](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/types/dataset/mappers/DatasetMapper.java)
- **Search.** `searchAcrossEntities` queries the search index. GraphQL can then load entity details for matching URNs. [Search resolver](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/resolvers/search/SearchAcrossEntitiesResolver.java)
- **Lineage.** The lineage service traverses indexed relationships in the requested direction and depth. For a dataset, the stored `upstreamLineage` aspect supplies upstream edges. [LineageService](../../metadata-service/services/src/main/java/com/linkedin/metadata/service/LineageService.java), [UpstreamLineage](../../metadata-models/src/main/pegasus/com/linkedin/dataset/UpstreamLineage.pdl)

For example, GraphQL `updateDescription` writes `editableDatasetProperties` for a dataset. The read API exposes that description through `editableProperties.description`. A description supplied by ingestion lives separately in `datasetProperties` and is exposed through `properties.description`. [DescriptionUtils](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/resolvers/mutate/DescriptionUtils.java), [DatasetMapper](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/types/dataset/mappers/DatasetMapper.java)

## Deployment and troubleshooting

GMS can use a SQL database such as MySQL or PostgreSQL, or Cassandra, for versioned aspects. Search runs on Elasticsearch or OpenSearch. In container deployments, `datahub-upgrade` runs `SystemUpdate` to prepare dependencies and indexes before GMS starts. [Aspect DAO factory](../../metadata-service/factories/src/main/java/com/linkedin/gms/factory/entity/EntityAspectDaoFactory.java), [Container architecture](docker-containers.md)

When a change is missing, check the entity or aspect by URN first. If the primary value is present and search or lineage is stale, inspect change-log consumer lag and index update errors. If the primary value is also missing, inspect the API response or proposal consumer logs for validation, authorization, or persistence errors. [Serving architecture](metadata-serving.md), [Restore indices](../how/restore-indices.md)

## Change the backend

- **Add a stored field or aspect.** Edit PDL and register a new aspect on the owning entity in `entity-registry.yml`. Keep existing records readable when a field is absent. The model build generates Pegasus Java records, Avro schemas, and OpenAPI model artifacts. [Model extension guide](../modeling/extending-the-metadata-model.md)
- **Add a GraphQL field or operation.** Edit the relevant `.graphql` schema, then update the mapper or wire a resolver in `GmsGraphQLEngine`. Include dependencies on stored aspects in the aspect loading configuration. Register a new schema file in the runtime engine as well. Gradle generates Java types during compilation. [GraphQL endpoint guide](../api/graphql/graphql-endpoint-development.md), [AspectMappingRegistry](../../datahub-graphql-core/src/main/java/com/linkedin/datahub/graphql/AspectMappingRegistry.java)
- **Add a shared write rule.** Put payload rules in an `AspectPayloadValidator` and register it in Spring. For aspect write authorization, follow `AbstractAspectAuthorizationValidator`. Keep API privilege checks aligned with the shared rule, preserve entity visibility restrictions, and test both allowed and denied cases. [Spring plugin configuration](../../metadata-service/factories/src/main/java/com/linkedin/gms/factory/plugins/SpringStandardPluginConfiguration.java), [Aspect authorization base class](../../metadata-io/src/main/java/com/linkedin/metadata/aspect/validation/AbstractAspectAuthorizationValidator.java), [Policies](../authorization/policies.md)
- **Change search or lineage.** Update the corresponding model annotations or index logic. Verify the resulting field or edge for updated assets and check whether existing assets need a reindex. [Restore indices](../how/restore-indices.md)

## Build and test

Use JDK 25 and the Gradle wrapper from the repository root. Run the tests for the modules you changed. A resolver or mapper test covers the API shape, while a shared service or validator test covers persistence behavior and rules across APIs.

```bash
./gradlew :metadata-models:build :datahub-graphql-core:compileJava :metadata-service:war:bootJar
./gradlew :datahub-graphql-core:test --tests '*DatasetMapperTest'
./gradlew :metadata-io:test :metadata-service:restli-servlet-impl:test :metadata-service:openapi-servlet:test
./gradlew spotlessApply
./gradlew :datahub-web-react:graphqlPrettierCheck
```

On a POSIX development environment, the local wrapper can run GMS on H2, in-memory queues, and OpenSearch. After a rebuild, use `status` to find the GMS port. To exercise the HTTP smoke suite, enable the frontend for the suite's login fixture.

```bash
# Backend only
scripts/dev/datahub-dev.sh start --local --no-frontend
scripts/dev/datahub-dev.sh rebuild --wait
scripts/dev/datahub-dev.sh status

# HTTP smoke test with the frontend login fixture
scripts/dev/datahub-dev.sh start --local --frontend --job smoke-test
scripts/dev/datahub-dev.sh test tests/e2e/test_system_info.py
```

Use [datahub-dev.sh](../../scripts/dev/datahub-dev.sh) to manage the local environment.
