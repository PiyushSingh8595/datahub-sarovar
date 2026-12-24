import { createHash } from "node:crypto";

const results = new Map([
  ["passed", "SUCCESS"],
  ["breach", "FAILURE"],
  ["collectionFailure", "ERROR"],
  ["pending", "INIT"],
]);

const upsert = `mutation RegisterLakehouseCheck($urn: String!, $input: UpsertCustomAssertionInput!) {
  upsertCustomAssertion(urn: $urn, input: $input) { urn }
}`;
const report = `mutation RecordLakehouseCheck($urn: String!, $result: AssertionResultInput!) {
  reportAssertionResult(urn: $urn, result: $result)
}`;

/**
 * Server-side collector hook. Pass an authenticated DataHub GraphQL executor and
 * the explicit selection of operational checks approved for publication.
 * The executor returns the GraphQL response envelope and owns transport timeouts.
 */
export async function publishCheck(graphql, selection, observation) {
  const { datasetUrn, checkId, outcome, timestampMillis } = observation;
  const definition = selection.get(checkId);
  if (!definition) return;
  const type = results.get(outcome);
  if (
    typeof datasetUrn !== "string" ||
    !/^urn:li:dataset:\(urn:li:dataPlatform:iceberg,.+,[^,()]+\)$/.test(datasetUrn) ||
    !type ||
    !Number.isSafeInteger(timestampMillis) ||
    timestampMillis <= 0
  ) {
    throw new Error("Invalid operational observation");
  }
  const id = createHash("sha256")
    .update(JSON.stringify([datasetUrn, checkId]))
    .digest("hex");
  const urn = `urn:li:assertion:lakehouse-${id}`;
  const registered = await graphql(upsert, {
    urn,
    input: {
      entityUrn: datasetUrn,
      type: checkId,
      description: definition.description,
      platform: { urn: definition.platformUrn },
    },
  });
  if (registered.errors?.length || registered.data?.upsertCustomAssertion?.urn !== urn) {
    throw new Error("DataHub rejected the assertion registration");
  }
  const recorded = await graphql(report, { urn, result: { timestampMillis, type } });
  if (recorded.errors?.length || recorded.data?.reportAssertionResult !== true) {
    throw new Error("DataHub did not confirm the assertion result");
  }
  return urn;
}
