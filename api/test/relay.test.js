import assert from "node:assert/strict";
import { test } from "node:test";

import { relay } from "../src/relay.js";

function fakeRes() {
  const calls = { status: null, json: null, sent: null, headers: {}, ended: false };
  const res = {
    calls,
    status(code) {
      calls.status = code;
      return res;
    },
    json(body) {
      calls.json = body;
    },
    send(body) {
      calls.sent = body;
    },
    setHeader(name, value) {
      calls.headers[name] = value;
    },
    type(t) {
      calls.headers["content-type"] = t;
      return res;
    },
    end() {
      calls.ended = true;
    },
  };
  return res;
}

test("relay forwards JSON body and status", async () => {
  const engineRes = new Response(JSON.stringify({ hello: "world" }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
  const res = fakeRes();
  await relay(engineRes, res);
  assert.equal(res.calls.status, 200);
  assert.deepEqual(res.calls.json, { hello: "world" });
});

test("relay forwards 204 with an empty body", async () => {
  const engineRes = new Response(null, { status: 204 });
  const res = fakeRes();
  await relay(engineRes, res);
  assert.equal(res.calls.status, 204);
  assert.equal(res.calls.ended, true);
});

test("relay forwards CSV with Content-Disposition", async () => {
  const engineRes = new Response("id,title\n1,a\n", {
    status: 200,
    headers: { "content-type": "text/csv", "content-disposition": 'attachment; filename="incidents.csv"' },
  });
  const res = fakeRes();
  await relay(engineRes, res);
  assert.equal(res.calls.status, 200);
  assert.equal(res.calls.headers["Content-Disposition"], 'attachment; filename="incidents.csv"');
  assert.equal(res.calls.sent, "id,title\n1,a\n");
});

test("relay forwards non-2xx status and JSON error body unchanged", async () => {
  const engineRes = new Response(JSON.stringify({ detail: "incident abc not found" }), {
    status: 404,
    headers: { "content-type": "application/json" },
  });
  const res = fakeRes();
  await relay(engineRes, res);
  assert.equal(res.calls.status, 404);
  assert.deepEqual(res.calls.json, { detail: "incident abc not found" });
});
