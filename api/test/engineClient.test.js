import assert from "node:assert/strict";
import { test } from "node:test";

import { createEngineClient } from "../src/engineClient.js";

const config = { engineUrl: "http://127.0.0.1:9090", internalToken: "internal-secret" };

function stubFetch(recorder, response) {
  return async (url, init) => {
    recorder.push({ url: url.toString(), init });
    return response ?? new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
  };
}

test("get attaches Authorization header and hits the right URL", async () => {
  const calls = [];
  const client = createEngineClient(config, stubFetch(calls));
  await client.get("/incidents");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://127.0.0.1:9090/incidents");
  assert.equal(calls[0].init.headers.Authorization, "Bearer internal-secret");
});

test("post sends a JSON body with Content-Type", async () => {
  const calls = [];
  const client = createEngineClient(config, stubFetch(calls));
  await client.post("/incidents", { title: "t" });
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.headers["Content-Type"], "application/json");
  assert.equal(calls[0].init.body, JSON.stringify({ title: "t" }));
});

test("get with searchParams builds a query string, skipping undefined values", async () => {
  const calls = [];
  const client = createEngineClient(config, stubFetch(calls));
  await client.get("/analytics/export", { searchParams: { dataset: "incidents", format: undefined } });
  assert.equal(calls[0].url, "http://127.0.0.1:9090/analytics/export?dataset=incidents");
});
