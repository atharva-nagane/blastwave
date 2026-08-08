import assert from "node:assert/strict";
import { test } from "node:test";

import { loadConfig } from "../src/config.js";

test("throws when operator token missing", () => {
  assert.throws(() => loadConfig({ BLASTWAVE_INTERNAL_TOKEN: "x" }), /BLASTWAVE_OPERATOR_TOKEN/);
});

test("throws when internal token missing", () => {
  assert.throws(() => loadConfig({ BLASTWAVE_OPERATOR_TOKEN: "x" }), /BLASTWAVE_INTERNAL_TOKEN/);
});

test("applies defaults for port and engineUrl", () => {
  const cfg = loadConfig({ BLASTWAVE_OPERATOR_TOKEN: "a", BLASTWAVE_INTERNAL_TOKEN: "b" });
  assert.equal(cfg.port, 8080);
  assert.equal(cfg.engineUrl, "http://127.0.0.1:9091");
});

test("respects overrides", () => {
  const cfg = loadConfig({
    BLASTWAVE_OPERATOR_TOKEN: "a",
    BLASTWAVE_INTERNAL_TOKEN: "b",
    PORT: "9999",
    BLASTWAVE_ENGINE_URL: "http://engine:1234",
  });
  assert.equal(cfg.port, 9999);
  assert.equal(cfg.engineUrl, "http://engine:1234");
});
