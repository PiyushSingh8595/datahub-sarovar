import assert from "node:assert/strict";
import test from "node:test";

import { publishCheck } from "./publishCheck.mjs";

const selection = new Map([
  ["layout", { description: "File layout", platformUrn: "urn:li:dataPlatform:iceberg" }],
]);
const observation = {
  datasetUrn: "urn:li:dataset:(urn:li:dataPlatform:iceberg,catalog.db.events,PROD)",
  checkId: "layout",
  outcome: "passed",
  timestampMillis: 1700000000000,
};

test("publishes each outcome against one stable assertion and the original evaluation time", async () => {
  const ids = new Set();
  const results = [];
  const execute = async (query, variables) => {
    ids.add(variables.urn);
    if (query.includes("upsertCustomAssertion")) {
      assert.equal(variables.input.entityUrn, observation.datasetUrn);
      return { data: { upsertCustomAssertion: { urn: variables.urn } } };
    }
    assert.equal(variables.result.timestampMillis, observation.timestampMillis);
    results.push(variables.result.type);
    return { data: { reportAssertionResult: true } };
  };
  for (const outcome of ["passed", "breach", "collectionFailure", "pending"]) {
    await publishCheck(execute, selection, { ...observation, outcome });
  }
  assert.equal(ids.size, 1);
  assert.deepEqual(results, ["SUCCESS", "FAILURE", "ERROR", "INIT"]);
});

test("skips unselected checks and stops after denied registration", async () => {
  let calls = 0;
  const denied = async () => {
    calls += 1;
    return { errors: [{ message: "forbidden" }] };
  };
  await publishCheck(denied, new Map(), observation);
  assert.equal(calls, 0);
  await assert.rejects(publishCheck(denied, selection, observation));
  assert.equal(calls, 1);
});
