import assert from "node:assert/strict";
import { test } from "node:test";
import request from "supertest";

import { createApp } from "../src/app.js";

const config = { operatorToken: "op-secret", internalToken: "internal-secret", engineUrl: "http://x", port: 0 };

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function stubEngineClient(responses) {
  const calls = [];
  return {
    calls,
    get: async (path, opts) => {
      calls.push({ method: "GET", path, opts });
      return responses.shift() ?? jsonResponse({});
    },
    post: async (path, body, opts) => {
      calls.push({ method: "POST", path, body, opts });
      return responses.shift() ?? jsonResponse({});
    },
  };
}

test("GET /health requires no auth", async () => {
  const app = createApp(config, stubEngineClient([]));
  const res = await request(app).get("/health");
  assert.equal(res.status, 200);
  assert.equal(res.text, "ok");
});

test("missing token is 401", async () => {
  const app = createApp(config, stubEngineClient([]));
  const res = await request(app).get("/incidents");
  assert.equal(res.status, 401);
});

test("wrong token is 401", async () => {
  const app = createApp(config, stubEngineClient([]));
  const res = await request(app).get("/incidents").set("Authorization", "Bearer wrong");
  assert.equal(res.status, 401);
});

test("GET /incidents proxies to the engine and relays JSON", async () => {
  const engine = stubEngineClient([jsonResponse([{ id: "1" }])]);
  const app = createApp(config, engine);
  const res = await request(app).get("/incidents").set("Authorization", "Bearer op-secret");
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, [{ id: "1" }]);
  assert.equal(engine.calls[0].path, "/incidents");
});

test("POST /incidents/inject is not swallowed by the :id route", async () => {
  const engine = stubEngineClient([jsonResponse({ incident_id: "x" })]);
  const app = createApp(config, engine);
  const res = await request(app)
    .post("/incidents/inject")
    .set("Authorization", "Bearer op-secret")
    .send({ fault_kind: "net_latency" });
  assert.equal(res.status, 200);
  assert.equal(engine.calls[0].path, "/incidents/inject");
  assert.deepEqual(engine.calls[0].body, { fault_kind: "net_latency" });
});

test("GET /incidents/:id forwards the id", async () => {
  const engine = stubEngineClient([jsonResponse({ id: "abc" })]);
  const app = createApp(config, engine);
  const res = await request(app).get("/incidents/abc").set("Authorization", "Bearer op-secret");
  assert.equal(res.status, 200);
  assert.equal(engine.calls[0].path, "/incidents/abc");
});

test("POST /incidents/:id/resolve relays a 204", async () => {
  const engine = stubEngineClient([new Response(null, { status: 204 })]);
  const app = createApp(config, engine);
  const res = await request(app).post("/incidents/abc/resolve").set("Authorization", "Bearer op-secret");
  assert.equal(res.status, 204);
});

test("GET /analytics/export forwards dataset and format query params", async () => {
  const engine = stubEngineClient([
    new Response("id,title\n", {
      status: 200,
      headers: { "content-type": "text/csv", "content-disposition": 'attachment; filename="incidents.csv"' },
    }),
  ]);
  const app = createApp(config, engine);
  const res = await request(app)
    .get("/analytics/export?dataset=incidents&format=csv")
    .set("Authorization", "Bearer op-secret");
  assert.equal(res.status, 200);
  assert.match(res.headers["content-type"], /text\/csv/);
  assert.equal(engine.calls[0].opts.searchParams.dataset, "incidents");
  assert.equal(engine.calls[0].opts.searchParams.format, "csv");
});

test("a 422 from the engine is relayed unchanged", async () => {
  const engine = stubEngineClient([jsonResponse({ detail: "unknown fault kind 'xyz'" }, 422)]);
  const app = createApp(config, engine);
  const res = await request(app)
    .post("/drills")
    .set("Authorization", "Bearer op-secret")
    .send({ incident_id: "inc-1" });
  assert.equal(res.status, 422);
  assert.deepEqual(res.body, { detail: "unknown fault kind 'xyz'" });
});

test("engine network failure surfaces as a 502 JSON error", async () => {
  const engine = {
    get: async () => {
      throw new Error("connection refused");
    },
    post: async () => {
      throw new Error("connection refused");
    },
  };
  const app = createApp(config, engine);
  const res = await request(app).get("/incidents").set("Authorization", "Bearer op-secret");
  assert.equal(res.status, 502);
  assert.deepEqual(res.body, { error: "upstream engine request failed" });
});
